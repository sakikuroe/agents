"""PDF のページから、文字のまとまりと図形を、PDFium (pypdfium2) で読み出す。layout_check.py が使う。

座標はページの左上が原点で、右と下が正。単位は 1/72 インチ。PDF の中では左下が原点なので、ページの高さから
引いて直す。
"""

import ctypes
import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import NamedTuple

import pypdfium2 as pdfium
import pypdfium2.raw as fpdf

# 座標を移す行列 (a, b, c, d, e, f)。点 (x, y) は (a x + c y + e, b x + d y + f) に移る。
Matrix = tuple[float, float, float, float, float, float]
IDENTITY: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


@dataclass(frozen=True)
class Point:
    """ページ上の点。ベクトルとしても使う。"""

    x: float
    y: float

    def __add__(self, other: "Point") -> "Point":
        return Point(self.x + other.x, self.y + other.y)

    def __sub__(self, other: "Point") -> "Point":
        return Point(self.x - other.x, self.y - other.y)

    def __mul__(self, factor: float) -> "Point":
        return Point(self.x * factor, self.y * factor)

    def __truediv__(self, divisor: float) -> "Point":
        return Point(self.x / divisor, self.y / divisor)

    def __abs__(self) -> float:
        return math.hypot(self.x, self.y)


@dataclass(frozen=True)
class Rect:
    """辺が縦横に沿った長方形。x0, y0 が左上、x1, y1 が右下。"""

    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return max(self.x1 - self.x0, 0)

    @property
    def height(self) -> float:
        return max(self.y1 - self.y0, 0)

    @property
    def center(self) -> Point:
        return Point((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)

    def widen(self, by: float) -> "Rect":
        """四方に by だけ広げた長方形。by が負なら狭める。"""
        return Rect(self.x0 - by, self.y0 - by, self.x1 + by, self.y1 + by)

    def is_empty(self) -> bool:
        return self.x0 >= self.x1 or self.y0 >= self.y1

    def intersects(self, other: "Rect") -> bool:
        """内側どうしが重なるか。辺が触れているだけなら重ならない。"""
        return (
            not self.is_empty()
            and not other.is_empty()
            and max(self.x0, other.x0) < min(self.x1, other.x1)
            and max(self.y0, other.y0) < min(self.y1, other.y1)
        )

    def contains(self, other: "Rect | Point") -> bool:
        """other が丸ごと入っているか。点は、右と下の辺の上にあれば入らない。"""
        if isinstance(other, Point):
            return self.x0 <= other.x < self.x1 and self.y0 <= other.y < self.y1
        return (
            self.x0 <= other.x0
            and other.x1 <= self.x1
            and self.y0 <= other.y0
            and other.y1 <= self.y1
        )


class Span(NamedTuple):
    """同じ行で、同じ書体、大きさ、色が続く字のまとまり。

    origin は最初の字の基準線上の点。left と right は、字の送り幅でとった左右の端。
    """

    text: str
    font: str
    size: float
    origin: Point
    left: float
    right: float


class Drawing(NamedTuple):
    """塗りか線を描くパス 1 つ。

    kind は、塗りだけなら "f"、線だけなら "s"、両方なら "fs"。items は形をなす部品で、("l", 始点, 終点) の
    線分か、("c", 始点, 制御点, 制御点, 終点) の 3 次ベジェ曲線。閉じたパスは、始点に戻る線分で閉じてある。
    rect は、部品の点 (曲線の制御点を含む) をすべて囲む長方形。fill と color は 0 から 1 の RGB、fill_opacity は
    塗りの不透明度 (0 から 1)、width は線の太さで、塗りか線のないほうは None。
    """

    kind: str
    items: list[tuple]
    rect: Rect
    fill: tuple[float, float, float] | None
    fill_opacity: float | None
    color: tuple[float, float, float] | None
    width: float | None


# ---- 文字 ----


def read_spans(page: pdfium.PdfPage) -> list[Span]:
    """ページの文字を、まとまりに分けて、PDF に書かれた順に返す。

    書体、大きさ、色が前の字と同じで、基準線のずれと字の間が小さければ、同じまとまりに続ける。PDFium は、
    字の間が開いている所に空白を、行の変わり目に改行を補う。空白はまとまりに含め、改行ではまとまりを閉じる。
    """
    text_page = fpdf.FPDFText_LoadPage(page.raw)
    try:
        page_height = page.get_height()
        spans: list[Span] = []
        color = None  # 最後のまとまりの色。Span には載せないので、ここで覚えておく
        is_open = False  # 最後のまとまりに、字を続けられるか
        for index, char in _read_chars(text_page):
            if fpdf.FPDFText_IsGenerated(text_page, index):
                if char in "\r\n":
                    is_open = False
                elif is_open and char == " ":
                    spans[-1] = spans[-1]._replace(text=spans[-1].text + char)
                continue

            font, size, char_color, origin, left, right = _char_style(text_page, index, page_height)
            last = spans[-1] if is_open else None
            if (
                last
                and (font, char_color) == (last.font, color)
                and abs(size - last.size) < 0.01
                and abs(origin.y - last.origin.y) <= 0.1 * size
                and left - last.right <= size
            ):
                spans[-1] = last._replace(
                    text=last.text + char, left=min(last.left, left), right=max(last.right, right)
                )
            else:
                spans.append(Span(char, font, size, origin, left, right))
                color = char_color
            is_open = True
        return spans
    finally:
        fpdf.FPDFText_ClosePage(text_page)


def _read_chars(text_page: fpdf.FPDF_TEXTPAGE) -> Iterator[tuple[int, str]]:
    """字の番号と字を、順に返す。サロゲートの組で返された字は、1 字にまとめ、前の番号で返す。"""
    count = fpdf.FPDFText_CountChars(text_page)
    index = 0
    while index < count:
        code = fpdf.FPDFText_GetUnicode(text_page, index)
        low = fpdf.FPDFText_GetUnicode(text_page, index + 1) if index + 1 < count else 0
        if 0xD800 <= code < 0xDC00 and 0xDC00 <= low < 0xE000:
            yield index, chr(0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00))
            index += 2
        else:
            yield index, chr(code) if not 0xD800 <= code < 0xE000 else "\N{REPLACEMENT CHARACTER}"
            index += 1


def _char_style(
    text_page: fpdf.FPDF_TEXTPAGE, index: int, page_height: float
) -> tuple[str, float, tuple[int, ...], Point, float, float]:
    """index 番目の字の、書体の名前、大きさ、色、基準線上の点、送り幅でとった左右の端。"""
    name = ctypes.create_string_buffer(256)
    fpdf.FPDFText_GetFontInfo(text_page, index, name, len(name), None)
    size = fpdf.FPDFText_GetFontSize(text_page, index)
    color = _rgba(fpdf.FPDFText_GetFillColor, text_page, index) or (0, 0, 0, 255)
    x, y = ctypes.c_double(), ctypes.c_double()
    fpdf.FPDFText_GetCharOrigin(text_page, index, ctypes.byref(x), ctypes.byref(y))
    box = fpdf.FS_RECTF()
    fpdf.FPDFText_GetLooseCharBox(text_page, index, ctypes.byref(box))
    origin = Point(x.value, page_height - y.value)
    return name.value.decode(errors="replace"), size, color, origin, box.left, box.right


def _rgba(get: Callable[..., int], *args: object) -> tuple[int, ...] | None:
    """PDFium の関数 get で色を読み、0 から 255 の (R, G, B, 不透明度) を返す。読めなければ None。"""
    channels = [ctypes.c_uint() for _ in range(4)]
    if not get(*args, *map(ctypes.byref, channels)):
        return None
    return tuple(channel.value for channel in channels)


# ---- 図形 ----


def read_drawings(page: pdfium.PdfPage) -> list[Drawing]:
    """ページのパスのうち、塗りか線のあるものを、描かれる順に返す。フォームの中のパスも読む。"""
    drawings: list[Drawing] = []
    page_height = page.get_height()

    def collect(page_object: fpdf.FPDF_PAGEOBJECT, outer: Matrix) -> None:
        """page_object がパスなら読み、フォームなら中のオブジェクトを順に読む。"""
        matrix = _compose(outer, _object_matrix(page_object))
        kind = fpdf.FPDFPageObj_GetType(page_object)
        if kind == fpdf.FPDF_PAGEOBJ_PATH:
            if drawing := _read_path(page_object, matrix, page_height):
                drawings.append(drawing)
        elif kind == fpdf.FPDF_PAGEOBJ_FORM:
            for index in range(fpdf.FPDFFormObj_CountObjects(page_object)):
                collect(fpdf.FPDFFormObj_GetObject(page_object, index), matrix)

    for index in range(fpdf.FPDFPage_CountObjects(page.raw)):
        collect(fpdf.FPDFPage_GetObject(page.raw, index), IDENTITY)
    return drawings


def _read_path(path: fpdf.FPDF_PAGEOBJECT, matrix: Matrix, page_height: float) -> Drawing | None:
    """パス 1 つを読む。塗りも線もなければ None を返す。色が読めなければ黒とする。"""
    fill_mode, stroked = ctypes.c_int(), fpdf.FPDF_BOOL()
    fpdf.FPDFPath_GetDrawMode(path, ctypes.byref(fill_mode), ctypes.byref(stroked))
    filled = fill_mode.value != fpdf.FPDF_FILLMODE_NONE
    items = _path_items(path, matrix, page_height)
    if not (filled or stroked.value) or not items:
        return None

    fill = fill_opacity = color = width = None
    if filled:
        *rgb, alpha = _rgba(fpdf.FPDFPageObj_GetFillColor, path) or (0, 0, 0, 255)
        fill, fill_opacity = tuple(value / 255 for value in rgb), alpha / 255
    if stroked.value:
        *rgb, _ = _rgba(fpdf.FPDFPageObj_GetStrokeColor, path) or (0, 0, 0, 255)
        color = tuple(value / 255 for value in rgb)
        stroke_width = ctypes.c_float()
        fpdf.FPDFPageObj_GetStrokeWidth(path, ctypes.byref(stroke_width))
        # 行列が図形を拡大していれば、線の太さも同じ割合で太くなる。
        a, b, c, d, _, _ = matrix
        width = stroke_width.value * math.sqrt(abs(a * d - b * c))

    kind = ("f" if filled else "") + ("s" if stroked.value else "")
    points = [point for item in items for point in item[1:]]
    xs, ys = [point.x for point in points], [point.y for point in points]
    rect = Rect(min(xs), min(ys), max(xs), max(ys))
    return Drawing(kind, items, rect, fill, fill_opacity, color, width)


def _path_items(path: fpdf.FPDF_PAGEOBJECT, matrix: Matrix, page_height: float) -> list[tuple]:
    """パスを、線分と曲線の部品の並びにする。閉じる印のある所では、始点に戻る線分を足す。"""
    items: list[tuple] = []
    start = last = Point(0, 0)
    controls: list[Point] = []
    for index in range(fpdf.FPDFPath_CountSegments(path)):
        segment = fpdf.FPDFPath_GetPathSegment(path, index)
        x, y = ctypes.c_float(), ctypes.c_float()
        fpdf.FPDFPathSegment_GetPoint(segment, ctypes.byref(x), ctypes.byref(y))
        point = _transform(matrix, x.value, y.value, page_height)
        kind = fpdf.FPDFPathSegment_GetType(segment)
        if kind == fpdf.FPDF_SEGMENT_MOVETO:
            start = last = point
            continue
        if kind == fpdf.FPDF_SEGMENT_BEZIERTO:
            # 曲線は、制御点 2 つと終点の、3 つの区切りで表される。
            controls.append(point)
            if len(controls) < 3:
                continue
            items.append(("c", last, *controls))
            controls = []
        else:
            items.append(("l", last, point))
        last = point
        if fpdf.FPDFPathSegment_GetClose(segment):
            if abs(last - start) > 1e-6:
                items.append(("l", last, start))
            last = start
    return items


def _object_matrix(page_object: fpdf.FPDF_PAGEOBJECT) -> Matrix:
    """オブジェクトの行列。オブジェクトの中の座標を、それを含むページかフォームの座標に移す。"""
    matrix = fpdf.FS_MATRIX()
    fpdf.FPDFPageObj_GetMatrix(page_object, ctypes.byref(matrix))
    return matrix.a, matrix.b, matrix.c, matrix.d, matrix.e, matrix.f


def _compose(outer: Matrix, inner: Matrix) -> Matrix:
    """inner で移してから outer で移す行列。"""
    a, b, c, d, e, f = outer
    ia, ib, ic, id_, ie, if_ = inner
    return (
        a * ia + c * ib,
        b * ia + d * ib,
        a * ic + c * id_,
        b * ic + d * id_,
        a * ie + c * if_ + e,
        b * ie + d * if_ + f,
    )


def _transform(matrix: Matrix, x: float, y: float, page_height: float) -> Point:
    """PDF の座標 (x, y) を行列で移し、左上が原点の座標に直す。"""
    a, b, c, d, e, f = matrix
    return Point(a * x + c * y + e, page_height - (b * x + d * y + f))
