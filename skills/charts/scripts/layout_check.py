"""描いたグラフから、文字の配置の乱れを調べる。

機械で判断できる次の 3 つだけを調べる。伝えたいことが読み取れるかは、画像を見て判断する。

    1. 文字が、図の外へはみ出している。
    2. 文字どうしが重なっている。
    3. 文字に、データの線や点、矢印、図形の輪郭、軸の線が重なっている。棒の縁をまたいでいる。
    4. 点に添えた名前が、名前のある別の点に近い。
    5. 点の印が、グラフの縁で切れている。
    6. 左右に並ぶグラフの題の高さが違う。
"""

import re
from itertools import combinations
from typing import NamedTuple

import numpy as np
from matplotlib.artist import Artist
from matplotlib.backend_bases import RendererBase
from matplotlib.collections import PathCollection
from matplotlib.container import BarContainer
from matplotlib.figure import Figure
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrowPatch, Patch
from matplotlib.path import Path
from matplotlib.spines import Spine
from matplotlib.text import Annotation, Text
from matplotlib.transforms import Bbox

# 線や印を描かないことを表す、matplotlib の指定。
NOT_DRAWN = ("None", "none", "", " ", None)
# これより点が多ければ、1 つずつ読む点ではなく、散らばりを見る点とみなす。
MANY_POINTS = 30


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
        *_check_names(rows),
        *_check_points(figure),
        *_check_titles(figure),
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
    """グラフの中の文字と、同じグラフの線、点、矢印、図形の輪郭、軸の線、棒の縁との重なりを調べる。"""
    problems = []
    for text, area in rows:
        ax = text.axes
        if ax is None:
            continue

        bars = [bar for group in ax.containers if isinstance(group, BarContainer) for bar in group]
        shapes = [patch for patch in ax.patches if patch not in bars]
        spines = [*ax.spines.values()] if ax.axison else []
        marks = [*ax.lines, *ax.collections, *shapes, *spines]

        # 下地を敷いた文字は、線の上でも読める。ただし、文字より手前に描かれるものは下地で隠れない。
        # 矢印は、下地で端が隠れると、どこからどこへ向かうのかが読めなくなる。
        plate = text.get_bbox_patch()
        if plate:
            order = sorted(ax.get_children(), key=Artist.get_zorder)
            hidden = plate.get_window_extent(renderer)
            marks = [
                mark
                for mark in marks
                if order.index(mark) > order.index(text) or _has_end_in(mark, hidden)
            ]
        if any(_touches(mark, hidden if plate else area) for mark in marks):
            problems.append(
                f'a line, a point, an arrow or the edge of a shape touches the text "{_name(text)}"'
            )

        # 棒の中に収まっている文字は読めるので、縁をまたぐものだけを数える。
        for bar in bars:
            edge = bar.get_window_extent(renderer)
            if area.overlaps(edge) and not _contains(edge, area):
                problems.append(f'the text "{_name(text)}" crosses the edge of a bar')
    return problems


def _check_names(rows: list[Row]) -> list[str]:
    """点に添えた名前が、どの点のものかを迷わないかを調べる。引き出し線の付いた名前は除く。"""
    names: dict[Annotation, list[Bbox]] = {}
    for text, area in rows:
        if isinstance(text, Annotation) and text.xycoords == "data" and not text.arrow_patch:
            names.setdefault(text, []).append(area)
    places = {text: text.axes.transData.transform(text.xy) for text in names}

    problems = []
    for text, areas in names.items():
        # 差がわずかなものまで数えないように、4 分の 3 より近いものに限る。
        own = min(_gap(area, places[text]) for area in areas)
        for other, place in places.items():
            is_near = (
                other.axes is text.axes and min(_gap(area, place) for area in areas) < 0.75 * own
            )
            if is_near:
                problems.append(
                    f'the name "{_name(text)}" is closer to the point of "{_name(other)}"'
                )
    return problems


def _check_points(figure: Figure) -> list[str]:
    """グラフの縁で切れて、一部だけが見えている点を調べる。"""
    problems = []
    for ax in figure.axes:
        for mark in [*ax.lines, *ax.collections]:
            # 点は、clip box の外が切れる。figstyle は、軸の端の点が切れないように、これを枠より広げている。
            clip = mark.get_clip_box() if mark.get_clip_on() else None
            if not (clip and ax.get_visible() and mark.get_visible()):
                continue
            if isinstance(mark, Line2D) and mark.get_marker() not in NOT_DRAWN:
                points = mark.get_transform().transform(mark.get_xydata())
                sizes = [mark.get_markersize()]
            elif isinstance(mark, PathCollection) and len(mark.get_sizes()):
                points = mark.get_offset_transform().transform(mark.get_offsets())
                sizes = np.sqrt(mark.get_sizes())
            else:
                continue
            # 点の多い散布図では、範囲を絞れば縁にかかる点が出るのが普通なので、調べない。
            if len(points) > MANY_POINTS:
                continue
            unit = figure.dpi / 72
            for (x, y), size in zip(points, np.resize(sizes, len(points))):
                inset = min(x - clip.x0, clip.x1 - x, y - clip.y0, clip.y1 - y) / unit
                if 1 - size / 2 < inset < size / 2 - 1:
                    label = str(mark.get_label())
                    whose = "" if label.startswith("_") else f' of "{label}"'
                    problems.append(
                        f"a point{whose} is cut off at the edge of the graph"
                        " (widen the range, or pass clip_on=False)"
                    )
    return problems


def _check_titles(figure: Figure) -> list[str]:
    """同じ段に左右に並ぶグラフの、題の高さを比べる。"""
    heights: dict[tuple, list[float]] = {}
    for ax in figure.axes:
        spec = ax.get_subplotspec()
        for title in (ax.title, ax._left_title, ax._right_title):
            if spec and ax.get_visible() and title.get_text().strip():
                height = title.get_transform().transform(title.get_position())[1] * 72 / figure.dpi
                heights.setdefault((spec.get_gridspec(), spec.rowspan.start), []).append(height)
    return [
        "the titles of side-by-side graphs are at different heights"
        for row in heights.values()
        if max(row) - min(row) > 1
    ]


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
    """線、点、矢印、図形の輪郭が、文字の範囲 area に入っているか。軸の外に隠れた部分は数えない。

    contour の線や fill_between の面のように、文字を重ねて使うものと、背景に敷いた淡い面には、偽を返す。
    """
    if not mark.get_visible():
        return False
    # 背景に敷いた淡い面には、文字を重ねてもよい。線や濃い面は、背景にあっても文字を読みにくくする。
    *color, opacity = mark.get_facecolor() if isinstance(mark, Patch) else (1, 1, 1, 0)
    is_dark = opacity * (1 - np.dot(color, (0.21, 0.72, 0.07))) > 0.2
    if mark.get_zorder() < 1 and not (is_dark or isinstance(mark, Line2D)):
        return False
    # 軸の線は、グラフの範囲の外側に離して引くことがあるので、範囲で切り取らない。
    if mark.get_clip_on() and not isinstance(mark, Spine):
        area = Bbox.intersection(area, mark.axes.bbox)
        if area is None:
            return False

    # 矢印、楕円などの図形、軸の線。輪郭を描かず、色も淡い図形は、縁が文字を横切っても読めるので除く。
    if isinstance(mark, Patch):
        drawn = is_dark or (mark.get_linewidth() > 0 and mark.get_edgecolor()[3] > 0)
        return drawn and any(line.intersects_bbox(area, filled=False) for line in _outline(mark))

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


def _has_end_in(mark: Artist, area: Bbox) -> bool:
    """矢印の始点、終点、矢尻のどれかが、範囲 area に入っているか。矢印でなければ、偽を返す。"""
    if not isinstance(mark, FancyArrowPatch):
        return False
    shaft, *head = _outline(mark)
    points = [shaft.vertices[0], shaft.vertices[-1]]
    for line in head:
        points += [*line.vertices]
    return any(area.contains(*point) for point in points)


def _outline(shape: Patch) -> list[Path]:
    """図形の輪郭を、実際に描かれる折れ線で返す。矢印では、最初の 1 本が軸で、残りが矢尻になる。"""
    # 図形のデータには、扇形の中心のように描かれない点も入っているので、折れ線に直して除く。
    path = shape.get_transform().transform_path(shape.get_path())
    return [Path(points) for points in path.to_polygons(closed_only=False)]


def _contains(outer: Bbox, inner: Bbox) -> bool:
    """inner が outer の中に収まっているか。縁が重なるだけなら、収まっているとみなす。"""
    return (
        outer.x0 <= inner.x0
        and inner.x1 <= outer.x1
        and outer.y0 <= inner.y0
        and inner.y1 <= outer.y1
    )


def _gap(area: Bbox, point: np.ndarray) -> float:
    """範囲 area から点までの距離。点が中にあれば 0。"""
    return float(np.hypot(*np.maximum(np.maximum(area.min - point, point - area.max), 0)))


def _name(text: Text) -> str:
    """文字を、説明文に載せるために 1 行にまとめたもの。字の間を広げる命令は除く。"""
    return " ".join(re.sub(r"\\addfontfeatures\{.*?\}", "", text.get_text()).split())
