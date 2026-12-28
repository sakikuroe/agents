"""PDF ページからテキストスパンとベクトル図形を PDFium (pypdfium2) で抽出するモジュール。

`layout_check.py` から使用される。座標系はページ左上を原点、右と下を正方向とし、長さの単位は
1/72 インチ (1bp) で統一する。PDF 内部の左下原点座標は、ページ高さから y 座標を引いて変換する。
"""

import ctypes
import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import NamedTuple

import pypdfium2 as pdfium
import pypdfium2.raw as fpdf


@dataclass(frozen=True)
class Point:
    """ページ上の 2 次元座標、または 2 次元ベクトル (単位は 1/72 インチ)。"""

    # ページ左端からの水平座標 (右方向が正)。
    x: float
    # ページ上端からの垂直座標 (下方向が正)。
    y: float

    def __add__(self, other: "Point") -> "Point":
        """2 つの点またはベクトルの成分和を返す。"""
        return Point(self.x + other.x, self.y + other.y)

    def __sub__(self, other: "Point") -> "Point":
        """2 つの点またはベクトルの成分差を返す。"""
        return Point(self.x - other.x, self.y - other.y)

    def __mul__(self, factor: float) -> "Point":
        """各成分を `factor` 倍した新しい `Point` を返す。"""
        return Point(self.x * factor, self.y * factor)

    def __truediv__(self, divisor: float) -> "Point":
        """各成分を `divisor` で割った新しい `Point` を返す。"""
        return Point(self.x / divisor, self.y / divisor)

    def __abs__(self) -> float:
        """原点からのユークリッド距離 (ベクトルの長さ) を返す。"""
        return math.hypot(self.x, self.y)


@dataclass(frozen=True)
class Rect:
    """ページ座標軸に平行な長方形 (単位は 1/72 インチ)。"""

    # 左端の x 座標。
    x0: float
    # 上端の y 座標。
    y0: float
    # 右端の x 座標。
    x1: float
    # 下端の y 座標。
    y1: float

    @property
    def width(self) -> float:
        """長方形の幅を返す。退化または反転している場合は 0 を返す。"""
        return max(self.x1 - self.x0, 0)

    @property
    def height(self) -> float:
        """長方形の高さを返す。退化または反転している場合は 0 を返す。"""
        return max(self.y1 - self.y0, 0)

    @property
    def center(self) -> Point:
        """長方形の中心座標を返す。"""
        return Point((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)

    def widen(self, by: float) -> "Rect":
        """四方の辺をそれぞれ `by` だけ外側へ広げた新しい `Rect` を返す。`by` が負なら縮小する。"""
        return Rect(self.x0 - by, self.y0 - by, self.x1 + by, self.y1 + by)

    def is_empty(self) -> bool:
        """幅または高さが 0 以下で面積を持たないかを返す。"""
        return self.x0 >= self.x1 or self.y0 >= self.y1

    def intersects(self, other: "Rect") -> bool:
        """`other` と内部領域が重なるかを返す。辺のみが接する場合は False とする。"""
        return (
            not self.is_empty()
            and not other.is_empty()
            and max(self.x0, other.x0) < min(self.x1, other.x1)
            and max(self.y0, other.y0) < min(self.y1, other.y1)
        )

    def contains(self, other: "Rect | Point") -> bool:
        """`other` がこの長方形内に完全に含まれるかを返す。

        `other` が `Point` の場合は半開区間 `[x0, x1) × [y0, y1)` で判定し、右辺・下辺上は False とする。
        `other` が `Rect` の場合は境界一致も含めて True とする。
        """
        if isinstance(other, Point):
            return self.x0 <= other.x < self.x1 and self.y0 <= other.y < self.y1
        return (
            self.x0 <= other.x0
            and other.x1 <= self.x1
            and self.y0 <= other.y0
            and other.y1 <= self.y1
        )


class Span(NamedTuple):
    """同一行で書体・文字サイズ・色が連続する文字列のまとまり。"""

    # スパンに含まれる文字列。
    text: str
    # PDF フォント名。
    font: str
    # 文字サイズ (単位は 1/72 インチ)。
    size: float
    # 先頭文字のベースライン原点座標。
    origin: Point
    # 送り幅基準の左端 x 座標。
    left: float
    # 送り幅基準の右端 x 座標。
    right: float


class Drawing(NamedTuple):
    """塗りまたは線を描画する PDF パスオブジェクト 1 件。"""

    # 描画種別。塗りのみ `"f"`、線のみ `"s"`、両方 `"fs"`。
    kind: str
    # パスを構成する要素列。線分 `("l", 始点, 終点)` または 3 次ベジェ曲線 `("c", p0, p1, p2, p3)`。
    # 閉じたパスでは始点へ戻る線分を明示的に追加している。
    items: list[tuple]
    # 全要素の端点と制御点を包含する外接長方形。
    rect: Rect
    # 塗り色 (0〜1 の RGB タプル)。塗りがない場合は None。
    fill: tuple[float, float, float] | None
    # 塗りの不透明度 (0〜1)。塗りがない場合は None。
    fill_opacity: float | None
    # 線色 (0〜1 の RGB タプル)。線がない場合は None。
    color: tuple[float, float, float] | None
    # 線幅 (変換行列の拡大率適用後、単位は 1/72 インチ)。線がない場合は None。
    width: float | None


# ======== 文字の抽出 ========


def read_spans(page: pdfium.PdfPage) -> list[Span]:
    """`page` 上の文字を同一書式・同一行の `Span` にまとめて PDF の記述順で返す。

    直前の文字と書体・色・サイズ (差 0.01bp 未満) が一致し、ベースラインのずれが文字サイズの
    10% 以下かつ文字間隔が文字サイズ以下であれば同一 `Span` へ連結する。PDFium が補完生成した
    空白は直前の `Span` へ含め、改行では現在の `Span` を閉じる。文字がないページでは空リストを返す。
    """
    text_page = fpdf.FPDFText_LoadPage(page.raw)
    try:
        page_height = page.get_height()
        spans: list[Span] = []
        # 末尾 Span の塗り色 (RGBA 0〜255)。Span 自体には保持しないため連結判定用に控えておく。
        last_color = None
        # 末尾 Span へ後続文字を連結できる状態かを示すフラグ。
        is_open = False
        for char_index, char in _read_chars(text_page):
            # PDFium が字間や行末に自動挿入した文字は、改行で区切り、空白のみ連結中スパンへ加える。
            if fpdf.FPDFText_IsGenerated(text_page, char_index):
                if char in "\r\n":
                    is_open = False
                elif is_open and char == " ":
                    spans[-1] = spans[-1]._replace(text=spans[-1].text + char)
                continue

            font_name, font_size, char_color, origin, left, right = _char_style(
                text_page, char_index, page_height
            )
            prev_span = spans[-1] if is_open else None
            # 同一書式・同一行で十分に近接した文字なら直前の Span を延長し、そうでなければ新規作成する。
            if (
                prev_span
                and (font_name, char_color) == (prev_span.font, last_color)
                and abs(font_size - prev_span.size) < 0.01
                and abs(origin.y - prev_span.origin.y) <= 0.1 * font_size
                and left - prev_span.right <= font_size
            ):
                spans[-1] = prev_span._replace(
                    text=prev_span.text + char,
                    left=min(prev_span.left, left),
                    right=max(prev_span.right, right),
                )
            else:
                spans.append(Span(char, font_name, font_size, origin, left, right))
                last_color = char_color
            is_open = True
        return spans
    finally:
        fpdf.FPDFText_ClosePage(text_page)


def _read_chars(text_page: fpdf.FPDF_TEXTPAGE) -> Iterator[tuple[int, str]]:
    """`text_page` から `(文字インデックス, 文字)` を順に生成する。

    PDFium は UTF-16 コード単位で文字を返すため、上位・下位サロゲートの組は 1 文字へ合成して
    上位サロゲートのインデックスで返し、孤立サロゲートは置換文字 (U+FFFD) へ置き換える。
    """
    char_count = fpdf.FPDFText_CountChars(text_page)
    char_index = 0
    while char_index < char_count:
        code_unit = fpdf.FPDFText_GetUnicode(text_page, char_index)
        low_surrogate = (
            fpdf.FPDFText_GetUnicode(text_page, char_index + 1)
            if char_index + 1 < char_count
            else 0
        )
        # UTF-16 の上位サロゲート (0xD800〜0xDBFF) と下位サロゲート (0xDC00〜0xDFFF) を合成する。
        if 0xD800 <= code_unit < 0xDC00 and 0xDC00 <= low_surrogate < 0xE000:
            yield (
                char_index,
                chr(0x10000 + ((code_unit - 0xD800) << 10) + (low_surrogate - 0xDC00)),
            )
            char_index += 2
        else:
            yield (
                char_index,
                chr(code_unit) if not 0xD800 <= code_unit < 0xE000 else "\N{REPLACEMENT CHARACTER}",
            )
            char_index += 1


def _char_style(
    text_page: fpdf.FPDF_TEXTPAGE, index: int, page_height: float
) -> tuple[str, float, tuple[int, ...], Point, float, float]:
    """`index` 番目の文字の `(フォント名, サイズ, RGBA, ベースライン原点, 左端 x, 右端 x)` を返す。

    色が取得できない場合は不透明な黒 `(0, 0, 0, 255)` として扱う。
    """
    font_name_buf = ctypes.create_string_buffer(256)
    fpdf.FPDFText_GetFontInfo(text_page, index, font_name_buf, len(font_name_buf), None)
    font_size = fpdf.FPDFText_GetFontSize(text_page, index)
    color = _rgba(fpdf.FPDFText_GetFillColor, text_page, index) or (0, 0, 0, 255)
    origin_x, origin_y = ctypes.c_double(), ctypes.c_double()
    fpdf.FPDFText_GetCharOrigin(text_page, index, ctypes.byref(origin_x), ctypes.byref(origin_y))
    char_box = fpdf.FS_RECTF()
    fpdf.FPDFText_GetLooseCharBox(text_page, index, ctypes.byref(char_box))
    # PDF の左下原点 y をページ高さから引き、左上原点へ変換する。
    origin = Point(origin_x.value, page_height - origin_y.value)
    return (
        font_name_buf.value.decode(errors="replace"),
        font_size,
        color,
        origin,
        char_box.left,
        char_box.right,
    )


def _rgba(getter: Callable[..., int], *args: object) -> tuple[int, ...] | None:
    """PDFium の色取得関数 `getter` を呼び出し、0〜255 の `(R, G, B, A)` タプルを返す。失敗時は None。"""
    channels = [ctypes.c_uint() for _ in range(4)]
    if not getter(*args, *map(ctypes.byref, channels)):
        return None
    return tuple(channel.value for channel in channels)


# ======== 図形の抽出 ========


def read_drawings(page: pdfium.PdfPage) -> list[Drawing]:
    """`page` 上のパスオブジェクトのうち塗りまたは線を持つものを描画順の `Drawing` リストで返す。

    Form XObject の内部に入れ子になったパスも展開し、外側の変換行列を合成してページ座標へ直す。
    """
    drawings = []
    for path_obj in page.get_objects(filter=[fpdf.FPDF_PAGEOBJ_PATH]):
        # フォーム内のパス座標をページ座標へ写すため、内側から外側へ変換行列を順に掛け合わせる。
        matrix = path_obj.get_matrix()
        parent_form = path_obj.container
        while parent_form:
            matrix = matrix.multiply(parent_form.get_matrix())
            parent_form = parent_form.container
        if drawing := _read_path(path_obj, matrix, page.get_height()):
            drawings.append(drawing)
    return drawings


def _read_path(
    path_obj: pdfium.PdfObject, matrix: pdfium.PdfMatrix, page_height: float
) -> Drawing | None:
    """パスオブジェクト 1 件を読み取って `Drawing` を返す。塗りも線もないか要素が空なら None を返す。"""
    # 描画モードとパス構成要素を取得し、可視の描画がないパスを早期除外する。
    fill_mode, is_stroked = ctypes.c_int(), fpdf.FPDF_BOOL()
    fpdf.FPDFPath_GetDrawMode(path_obj, ctypes.byref(fill_mode), ctypes.byref(is_stroked))
    is_filled = fill_mode.value != fpdf.FPDF_FILLMODE_NONE
    items = _path_items(path_obj, matrix, page_height)
    if not (is_filled or is_stroked.value) or not items:
        return None

    # 塗り色・線色・線幅を読み取る。色が取得できない場合は PDF 既定の黒を用いる。
    fill_rgb = fill_opacity = stroke_rgb = stroke_width = None
    if is_filled:
        *rgb, alpha = _rgba(fpdf.FPDFPageObj_GetFillColor, path_obj) or (0, 0, 0, 255)
        fill_rgb, fill_opacity = tuple(value / 255 for value in rgb), alpha / 255
    if is_stroked.value:
        *rgb, _ = _rgba(fpdf.FPDFPageObj_GetStrokeColor, path_obj) or (0, 0, 0, 255)
        stroke_rgb = tuple(value / 255 for value in rgb)
        raw_width = ctypes.c_float()
        fpdf.FPDFPageObj_GetStrokeWidth(path_obj, ctypes.byref(raw_width))
        # アフィン変換行列の線形部分の行列式絶対値 |ad - bc| の平方根を長さの拡大率として線幅へ掛ける。
        a, b, c, d, _, _ = matrix.get()
        stroke_width = raw_width.value * math.sqrt(abs(a * d - b * c))

    # 全頂点・制御点の外接長方形を算出して Drawing として返す。
    kind = ("f" if is_filled else "") + ("s" if is_stroked.value else "")
    vertices = [point for item in items for point in item[1:]]
    xs, ys = [point.x for point in vertices], [point.y for point in vertices]
    return Drawing(
        kind,
        items,
        Rect(min(xs), min(ys), max(xs), max(ys)),
        fill_rgb,
        fill_opacity,
        stroke_rgb,
        stroke_width,
    )


def _path_items(
    path_obj: pdfium.PdfObject, matrix: pdfium.PdfMatrix, page_height: float
) -> list[tuple]:
    """`path_obj` のセグメント列をページ座標系の線分・3 次ベジェ曲線タプルのリストへ変換して返す。

    閉じフラグが立っているセグメントでは、現在位置とサブパス始点が 1e-6bp 超離れていれば
    始点へ戻る線分を追加する。
    """
    items: list[tuple] = []
    subpath_start = current_point = Point(0, 0)
    bezier_points: list[Point] = []
    for segment_index in range(fpdf.FPDFPath_CountSegments(path_obj)):
        segment = fpdf.FPDFPath_GetPathSegment(path_obj, segment_index)
        raw_x, raw_y = ctypes.c_float(), ctypes.c_float()
        fpdf.FPDFPathSegment_GetPoint(segment, ctypes.byref(raw_x), ctypes.byref(raw_y))
        # 変換行列でページ座標へ写した後、y 軸を反転して左上原点へそろえる。
        page_x, page_y = matrix.on_point(raw_x.value, raw_y.value)
        point = Point(page_x, page_height - page_y)
        segment_type = fpdf.FPDFPathSegment_GetType(segment)
        if segment_type == fpdf.FPDF_SEGMENT_MOVETO:
            subpath_start = current_point = point
            continue
        if segment_type == fpdf.FPDF_SEGMENT_BEZIERTO:
            # PDFium では 3 次ベジェ曲線が制御点 2 個と終点 1 個の連続 3 セグメントとして格納される。
            bezier_points.append(point)
            if len(bezier_points) < 3:
                continue
            items.append(("c", current_point, *bezier_points))
            bezier_points = []
        else:
            items.append(("l", current_point, point))
        current_point = point
        if fpdf.FPDFPathSegment_GetClose(segment):
            if abs(current_point - subpath_start) > 1e-6:
                items.append(("l", current_point, subpath_start))
            current_point = subpath_start
    return items
