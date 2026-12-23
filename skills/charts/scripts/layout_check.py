"""描いたグラフから、文字の配置の乱れを調べる。

機械で判断できる次の 3 つだけを調べる。伝えたいことが読み取れるかは、画像を見て判断する。

    1. 文字が、図の外へはみ出している。
    2. 文字どうしが重なっている。
    3. 文字に、データの線や点が重なっている。棒の縁をまたいでいる。
"""

from itertools import combinations
from typing import NamedTuple

from matplotlib.artist import Artist
from matplotlib.backend_bases import RendererBase
from matplotlib.container import BarContainer
from matplotlib.figure import Figure
from matplotlib.text import Text
from matplotlib.transforms import Bbox

# 線や印を描かないことを表す、matplotlib の指定。
NOT_DRAWN = ("None", "none", "", " ", None)


class Row(NamedTuple):
    """文字の 1 行。area はその行の範囲で、単位は画素。複数行の文字では、同じ text の Row が行の数だけできる。"""

    text: Text
    area: Bbox


def find_layout_problems(figure: Figure) -> list[str]:
    """1 つの図の配置の乱れを、英語の説明文のリストで返す。同じ文は 1 度だけ載せる。"""
    renderer = figure.canvas.get_renderer()
    rows = []
    for text in _visible_texts(figure):
        rows += [Row(text, area) for area in _row_areas(text, renderer)]
    problems = [
        *_check_edges(rows, figure),
        *_check_overlaps(rows),
        *_check_marks(rows, renderer),
    ]
    return list(dict.fromkeys(problems))


def _check_edges(rows: list[Row], figure: Figure) -> list[str]:
    """図の外へはみ出した文字を調べる。1/72 インチまでのはみ出しは許す。"""
    unit = figure.dpi / 72
    page = Bbox.from_extents(-unit, -unit, figure.bbox.x1 + unit, figure.bbox.y1 + unit)
    return [
        f'the text "{_name(text)}" sticks out of the figure'
        for text, area in rows
        if not _contains(page, area)
    ]


def _check_overlaps(rows: list[Row]) -> list[str]:
    """文字どうしの重なりを調べる。同じ文字の行どうしは比べない。"""
    return [
        f'the texts "{_name(a.text)}" and "{_name(b.text)}" overlap'
        for a, b in combinations(rows, 2)
        if a.text is not b.text and a.area.overlaps(b.area)
    ]


def _check_marks(rows: list[Row], renderer: RendererBase) -> list[str]:
    """グラフの中の文字と、同じグラフの線、点、棒の縁との重なりを調べる。"""
    problems = []
    for text, area in rows:
        ax = text.axes
        if ax is None:
            continue

        # 下地を敷いた文字は、線の上でも読める。
        marks = [] if text.get_bbox_patch() else [*ax.lines, *ax.collections]
        if any(_touches(mark, area) for mark in marks):
            problems.append(f'a line or a point touches the text "{_name(text)}"')

        # 棒の中に収まっている文字は読めるので、縁をまたぐものだけを数える。
        for group in ax.containers:
            if not isinstance(group, BarContainer):
                continue
            for bar in group:
                edge = bar.get_window_extent(renderer)
                if area.overlaps(edge) and not _contains(edge, area):
                    problems.append(f'the text "{_name(text)}" crosses the edge of a bar')
    return problems


def _visible_texts(figure: Figure) -> list[Text]:
    """実際に描かれる文字だけを集める。空白だけの文字は除く。"""
    texts = list(figure.texts)
    for ax in figure.axes:
        if not ax.get_visible():
            continue
        texts += [*ax.texts, ax.title, ax._left_title, ax._right_title]
        for axis in (ax.xaxis, ax.yaxis):
            if ax.axison and axis.get_visible():
                texts.append(axis.label)
                for tick in axis._update_ticks():
                    texts += [tick.label1, tick.label2]
        if ax.get_legend():
            texts += ax.get_legend().get_texts()
    return [text for text in texts if text.get_visible() and text.get_text().strip()]


def _row_areas(text: Text, renderer: RendererBase) -> list[Bbox]:
    """文字の範囲を、上から 1 行ずつ返す。単位は画素。空の行は除く。回転した文字は、全体を 1 つの範囲とする。"""
    # 引き出し線の付いた文字では、線を含めないように、Text の処理を直接呼ぶ。1 回目の呼び出しで置き場所が決まる。
    text.get_window_extent(renderer)
    whole = Text.get_window_extent(text, renderer)

    # 行の高さは、全体を等分して求める。横の位置と幅は、行ごとに違う。
    layout, lines = text._get_layout(renderer)[:2]
    if text.get_rotation() or len(lines) == 1:
        areas = [whole]
    else:
        height = whole.height / len(lines)
        areas = []
        for number, (_, (width, *_), (x, _)) in enumerate(lines, 1):
            if width:
                left, bottom = whole.x0 + x - layout.x0, whole.y1 - height * number
                areas.append(Bbox.from_bounds(left, bottom, width, height))

    # 行の上下の余白で重なりと判定しないように、上下を文字の大きさの 1 割ずつ縮める。
    trim = 0.1 * text.get_fontsize() * text.get_figure(root=True).dpi / 72
    return [Bbox.from_extents(area.x0, area.y0 + trim, area.x1, area.y1 - trim) for area in areas]


def _touches(mark: Artist, area: Bbox) -> bool:
    """データの線や点が、文字の範囲 area に入っているか。軸の外に隠れた部分は数えない。

    調べるのは、plot で描いた線と、scatter で描いた点だけ。ほかのものと、背景に敷いたものには、偽を返す。
    """
    if not mark.get_visible() or mark.get_zorder() < 1:
        return False
    if mark.get_clip_on():
        area = Bbox.intersection(area, mark.axes.bbox)
        if area is None:
            return False

    # plot で描いたものは、線と、点に付けた印を別々に見る。
    if hasattr(mark, "get_xydata"):
        path = mark.get_transform().transform_path(mark.get_path())
        if mark.get_linestyle() not in NOT_DRAWN and path.intersects_bbox(area, filled=False):
            return True
        has_marker = mark.get_marker() not in NOT_DRAWN
        return has_marker and any(area.contains(*point) for point in path.vertices)

    if hasattr(mark, "get_sizes") and len(mark.get_offsets()):
        points = mark.get_offset_transform().transform(mark.get_offsets())
        return any(area.contains(*point) for point in points)
    return False


def _contains(outer: Bbox, inner: Bbox) -> bool:
    """inner が outer の中に収まっているか。縁が重なるだけなら、収まっているとみなす。"""
    return (
        outer.x0 <= inner.x0
        and inner.x1 <= outer.x1
        and outer.y0 <= inner.y0
        and inner.y1 <= outer.y1
    )


def _name(text: Text) -> str:
    """文字を、説明文に載せるために 1 行にまとめたもの。"""
    return " ".join(text.get_text().split())
