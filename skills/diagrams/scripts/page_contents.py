"""PDF ページからテキストスパンとベクトル図形を PDFium (pypdfium2) で抽出するモジュール。

`layout_check.py` から使用される。座標系はページ左上を原点、右と下を正方向とし、長さの単位は
1/72 インチ (1bp) で統一する。PDF 内部の左下原点座標は、ページ高さから y 座標を引いて変換する。
"""

import ctypes
import math
from collections.abc import Callable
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
    """同一行で書体と文字サイズが連続する文字列のまとまり。"""

    # スパンに含まれる文字列。
    text: str
    # PDF フォント名。
    font: str
    # 文字サイズ (変換行列の拡大率適用後、単位は 1/72 インチ)。
    size: float
    # ベースラインの y 座標。
    baseline: float
    # 左端の x 座標。
    left: float
    # 右端の x 座標。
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


def _page_matrix(page_obj: pdfium.PdfObject) -> pdfium.PdfMatrix:
    """`page_obj` の座標をページの座標へ写す変換行列を返す。

    Form XObject の内部に入れ子になっている場合は、内側から外側へ変換行列を順に掛け合わせる。
    """
    matrix = page_obj.get_matrix()
    parent_form = page_obj.container
    while parent_form:
        matrix = matrix.multiply(parent_form.get_matrix())
        parent_form = parent_form.container
    return matrix


def _scale(matrix: pdfium.PdfMatrix) -> float:
    """`matrix` による長さの拡大率を、線形部分の行列式の絶対値 |ad - bc| の平方根として返す。"""
    a, b, c, d, _, _ = matrix.get()
    return math.sqrt(abs(a * d - b * c))


# ======== 文字の抽出 ========


def read_spans(page: pdfium.PdfPage) -> list[Span]:
    """`page` 上の文字を同一書式・同一行の `Span` にまとめて PDF の描画順で返す。

    PDF では 1 つの語が複数のテキストオブジェクトに分かれることがある。直前と書体・サイズ
    (差 0.01bp 未満) が一致し、ベースラインのずれが文字サイズの 10% 以下かつ間隔が文字サイズ以下で
    あれば、同一 `Span` へ連結する。空白のみのオブジェクトは除外する。
    """
    spans: list[Span] = []
    text_page = page.get_textpage()
    for text_obj in page.get_objects(filter=[fpdf.FPDF_PAGEOBJ_TEXT], textpage=text_page):
        text = text_obj.extract()
        if not text.strip():
            continue
        matrix = _page_matrix(text_obj)
        font_name = text_obj.get_font().get_base_name()
        font_size = text_obj.get_font_size() * _scale(matrix)
        baseline = page.get_height() - matrix.f
        left, _, right, _ = text_obj.get_bounds()

        if (
            spans
            and font_name == spans[-1].font
            and abs(font_size - spans[-1].size) < 0.01
            and abs(baseline - spans[-1].baseline) <= 0.1 * font_size
            and left - spans[-1].right <= font_size
        ):
            spans[-1] = spans[-1]._replace(
                text=spans[-1].text + text,
                left=min(spans[-1].left, left),
                right=max(spans[-1].right, right),
            )
        else:
            spans.append(Span(text, font_name, font_size, baseline, left, right))
    return spans


# ======== 図形の抽出 ========


def _rgba(getter: Callable[..., int], path_obj: pdfium.PdfObject) -> tuple[int, ...]:
    """PDFium の色取得関数 `getter` で `path_obj` の色を読み取り、0〜255 の `(R, G, B, A)` を返す。

    色が取得できない場合は、PDF の既定である不透明な黒を返す。
    """
    channels = [ctypes.c_uint() for _ in range(4)]
    if not getter(path_obj, *map(ctypes.byref, channels)):
        return (0, 0, 0, 255)
    return tuple(channel.value for channel in channels)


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

    # 塗り色・線色・線幅を読み取る。
    fill_rgb = fill_opacity = stroke_rgb = stroke_width = None
    if is_filled:
        *rgb, alpha = _rgba(fpdf.FPDFPageObj_GetFillColor, path_obj)
        fill_rgb, fill_opacity = tuple(value / 255 for value in rgb), alpha / 255
    if is_stroked.value:
        *rgb, _ = _rgba(fpdf.FPDFPageObj_GetStrokeColor, path_obj)
        stroke_rgb = tuple(value / 255 for value in rgb)
        raw_width = ctypes.c_float()
        fpdf.FPDFPageObj_GetStrokeWidth(path_obj, ctypes.byref(raw_width))
        stroke_width = raw_width.value * _scale(matrix)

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


def read_drawings(page: pdfium.PdfPage) -> list[Drawing]:
    """`page` 上のパスオブジェクトのうち塗りまたは線を持つものを描画順の `Drawing` リストで返す。

    Form XObject の内部に入れ子になったパスも展開する。
    """
    drawings = []
    for path_obj in page.get_objects(filter=[fpdf.FPDF_PAGEOBJ_PATH]):
        if drawing := _read_path(path_obj, _page_matrix(path_obj), page.get_height()):
            drawings.append(drawing)
    return drawings
