"""描いたグラフから、文字の配置の乱れを調べる。

機械で判断できる次の 3 つだけを調べる。伝えたいことが読み取れるかは、画像を見て判断する。

    1. 文字が、図の外へはみ出している。
    2. 文字どうしが重なっている。
    3. 文字に、データの線や点が重なっている。棒の縁をまたいでいる。
"""

from itertools import combinations

from matplotlib.container import BarContainer
from matplotlib.text import Text
from matplotlib.transforms import Bbox


def find_layout_problems(figure) -> list[str]:
    """1 つの図の配置の乱れを、説明文のリストで返す。"""
    renderer = figure.canvas.get_renderer()
    texts = [(text, box) for text in _texts(figure) for box in _boxes(text, renderer)]
    unit = figure.dpi / 72
    problems = []

    for text, box in texts:
        if box.x0 < -unit or box.y0 < -unit or box.x1 > figure.bbox.x1 + unit or box.y1 > figure.bbox.y1 + unit:
            problems.append(f'the text "{_name(text)}" sticks out of the figure')
    for (text_a, a), (text_b, b) in combinations(texts, 2):
        if text_a is not text_b and a.overlaps(b):
            problems.append(f'the texts "{_name(text_a)}" and "{_name(text_b)}" overlap')
    for text, box in texts:
        if text.axes is None:
            continue
        covered = text.get_bbox_patch() is not None  # 下地を敷いた文字は、線の上でも読める
        if not covered and any(_touches(mark, box) for mark in (*text.axes.lines, *text.axes.collections)):
            problems.append(f'a line or a point touches the text "{_name(text)}"')
        for bar in (bar for group in text.axes.containers if isinstance(group, BarContainer) for bar in group):
            edge = bar.get_window_extent(renderer)
            if box.overlaps(edge) and not (edge.x0 <= box.x0 and box.x1 <= edge.x1 and edge.y0 <= box.y0 and box.y1 <= edge.y1):
                problems.append(f'the text "{_name(text)}" crosses the edge of a bar')
    return list(dict.fromkeys(problems))


def _texts(figure) -> list:
    """実際に描かれる文字だけを集める。"""
    found = [*figure.texts]
    for ax in figure.axes:
        if not ax.get_visible():
            continue
        found += [*ax.texts, ax.title, ax._left_title, ax._right_title]
        if ax.axison:
            for axis in filter(lambda axis: axis.get_visible(), (ax.xaxis, ax.yaxis)):
                found += [axis.label, *(part for tick in axis._update_ticks() for part in (tick.label1, tick.label2))]
        if ax.get_legend():
            found += ax.get_legend().get_texts()
    return [text for text in found if text.get_visible() and text.get_text().strip()]


def _boxes(text, renderer) -> list:
    """文字のある範囲を、1 行ずつ返す。行の上下の余白で重なりと判定しないように、上下を少し縮める。"""
    text.get_window_extent(renderer)  # 置き場所を確定させる
    whole = Text.get_window_extent(text, renderer)  # 引き出し線は含めない
    layout, lines = text._get_layout(renderer)[:2]
    if text.get_rotation() or len(lines) == 1:
        parts = [whole]
    else:
        height = whole.height / len(lines)
        parts = [Bbox.from_bounds(whole.x0 + x - layout.x0, whole.y1 - height * (row + 1), width, height)
                 for row, (_, (width, *_), (x, _)) in enumerate(lines) if width]
    trim = 0.1 * text.get_fontsize() * text.get_figure(root=True).dpi / 72
    return [Bbox.from_extents(part.x0, part.y0 + trim, part.x1, part.y1 - trim) for part in parts]


def _touches(mark, box: Bbox) -> bool:
    """データの線や点が、文字の範囲に入っているか。軸の外に隠れた部分は数えない。"""
    if not mark.get_visible() or mark.get_zorder() < 1:  # 背景に敷いた線
        return False
    if mark.get_clip_on():
        box = Bbox.intersection(box, mark.axes.bbox)
        if box is None:
            return False
    if hasattr(mark, "get_xydata"):  # plot で描いた線
        path = mark.get_transform().transform_path(mark.get_path())
        if mark.get_linestyle() not in ("None", "none", "", " ") and path.intersects_bbox(box, filled=False):
            return True
        return mark.get_marker() not in ("None", "none", "", " ", None) and any(box.contains(*point) for point in path.vertices)
    if hasattr(mark, "get_sizes") and len(mark.get_offsets()):  # scatter で描いた点
        return any(box.contains(*point) for point in mark.get_offset_transform().transform(mark.get_offsets()))
    return False


def _name(text) -> str:
    return " ".join(text.get_text().split())
