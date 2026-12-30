"""描画済み matplotlib グラフから文字や要素の配置の乱れを検出するモジュール。

機械的に判定できる次の 7 項目を検査する。結論が読み取れるかといった構成面の判断は目視で行う。

    1. 文字が図の外側へはみ出している。
    2. 文字どうしが重なっている。
    3. 文字にデータの線・点・矢印・図形の輪郭・軸線が接触している、または棒の縁をまたいでいる。
    4. 点に添えた名前が、名前を持つ別の点により近い。
    5. 引き出し線の文字側の端が、別の文字により近い。
    6. 点のマーカーがグラフの縁で切れている。
    7. 左右に並ぶグラフのタイトルの高さがそろっていない。

文字に関する警告が出た場合は、まず `annotate` でずらす向きや量、対象の点を変更する。それでも収まらなければ、
図を大きくするか、載せる文字を減らす。引き出し線の端が別の文字に近い場合は、`arrowprops` に
`"patchA": None` を指定する。文字の周りの余白がなくなり、線が `relpos` で指定した位置まで届く。点が切れる場合は
`clip_on=False` を、タイトルの高さが異なる場合はすべてのグラフに同じ `pad` を指定する。
"""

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

# matplotlib で線種やマーカーを描画しないことを表す指定値の一覧。
NOT_DRAWN = ("None", "none", "", " ", None)
# 個別の点ではなく分布の散らばりを見る散布図とみなす点数のしきい値。
# この件数を超える点群はグラフの縁での切れを警告しない。
MANY_POINTS = 30


class Row(NamedTuple):
    """文字要素の 1 行分を表す構造体。複数行の文字では同一 `text` の `Row` が行数分生成される。"""

    # 元の matplotlib Text 要素。
    text: Text
    # 該当行の描画範囲 (表示座標系、単位は画素)。
    area: Bbox


def _visible_texts(figure: Figure) -> list[Text]:
    """`figure` 内で実際に描画される非空白の `Text` 要素をすべて収集して返す。"""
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
    """`text` の描画範囲を上から 1 行ずつの `Bbox` (単位は画素) で返す。

    空行は除外する。回転している文字は分割せず全体を 1 つの `Bbox` として返す。
    """
    # 引き出し線付きの Annotation で矢印領域を含めないよう、まず配置を確定させてから
    # 基底クラス Text の get_window_extent を直接呼び出して文字列本体のみの範囲を得る。
    text.get_window_extent(renderer)
    full_bbox = Text.get_window_extent(text, renderer)

    # 複数行の水平文字は全体高さを均等分割し、横位置と幅は行ごとのレイアウト結果から求める。
    layout_bbox, line_infos = text._get_layout(renderer)[:2]
    if text.get_rotation() or len(line_infos) == 1:
        row_bboxes = [full_bbox]
    else:
        line_height = full_bbox.height / len(line_infos)
        row_bboxes = []
        for row_number, (_, (line_width, *_), (line_x, _)) in enumerate(line_infos, 1):
            if line_width:
                left = full_bbox.x0 + line_x - layout_bbox.x0
                bottom = full_bbox.y1 - line_height * row_number
                row_bboxes.append(Bbox.from_bounds(left, bottom, line_width, line_height))

    # 書体が持つ上下の余白で重なりを誤検出しないよう、文字サイズの 1 割を上下から削る。
    trim_px = 0.1 * text.get_fontsize() * text.get_figure(root=True).dpi / 72
    return [
        Bbox.from_extents(bbox.x0, bbox.y0 + trim_px, bbox.x1, bbox.y1 - trim_px)
        for bbox in row_bboxes
    ]


def _name(text: Text) -> str:
    """警告文へ埋め込むため、`text` の内容を 1 行の文字列へ整形して返す。"""
    return " ".join(text.get_text().split())


def _contains(outer: Bbox, inner: Bbox) -> bool:
    """`inner` が `outer` の内側に収まっているかを返す。境界が一致する場合も True とする。"""
    return (
        outer.x0 <= inner.x0
        and inner.x1 <= outer.x1
        and outer.y0 <= inner.y0
        and inner.y1 <= outer.y1
    )


def _check_texts(rows: list[Row], figure: Figure) -> list[str]:
    """図外へのはみ出しと文字どうしの重なりを検査し、警告文のリストを返す。

    `rows` は検査対象の全文字行、`figure` は図全体の範囲参照に使用する。
    """
    # 1/72 インチ (1bp) 以内のはみ出しは許容する。
    px_per_pt = figure.dpi / 72
    page_bbox = Bbox.from_extents(
        -px_per_pt, -px_per_pt, figure.bbox.x1 + px_per_pt, figure.bbox.y1 + px_per_pt
    )
    problems = [
        f'the text "{_name(text)}" sticks out of the figure'
        for text, row_bbox in rows
        if not _contains(page_bbox, row_bbox)
    ]

    # 同一 Text オブジェクトに属する別行どうしは重なり検査の対象外とする。
    for first, second in combinations(rows, 2):
        if first.text is not second.text and first.area.overlaps(second.area):
            problems.append(f'the texts "{_name(first.text)}" and "{_name(second.text)}" overlap')
    return problems


def _outline(shape: Patch) -> list[Path]:
    """`shape` の輪郭を表示座標系の折れ線 `Path` のリストで返す。

    矢印 (`FancyArrowPatch`) の場合は先頭要素が軸、残りの要素が矢尻の折れ線となる。
    """
    # 扇形の中心点など実際には描画されない制御点を除くため、多角形近似の折れ線へ変換する。
    transformed_path = shape.get_transform().transform_path(shape.get_path())
    return [Path(vertices) for vertices in transformed_path.to_polygons(closed_only=False)]


def _touches(mark: Artist, target_bbox: Bbox) -> bool:
    """`mark` (線・点・矢印・図形の輪郭・軸線) が `target_bbox` と接触するかを返す。

    クリップにより軸の外側に隠れた部分は除外する。`contour` の線や `fill_between` の面のように
    文字を重ねて使うものと、背景に敷いた淡い面には、重なっていても False を返す。
    """
    # 非表示要素や、背景に敷いた淡い面は文字の判読を妨げないため対象外とする。
    if not mark.get_visible():
        return False
    # sRGB の相対輝度係数 (0.21, 0.72, 0.07) から不透明度を加味した暗さを求め、濃い面かを判定する。
    *rgb, opacity = mark.get_facecolor() if isinstance(mark, Patch) else (1, 1, 1, 0)
    is_dark = opacity * (1 - np.dot(rgb, (0.21, 0.72, 0.07))) > 0.2
    if mark.get_zorder() < 1 and not (is_dark or isinstance(mark, Line2D)):
        return False
    # 軸線 (Spine) と注釈の矢印 (`axes` が None) は軸の外側にも描かれるため、軸範囲による切り取りを行わない。
    if mark.get_clip_on() and mark.axes and not isinstance(mark, Spine):
        target_bbox = Bbox.intersection(target_bbox, mark.axes.bbox)
        if target_bbox is None:
            return False

    # 矢印、図形、軸線は、濃い面または描画される輪郭を持つ場合に限り輪郭折れ線との交差を調べる。
    if isinstance(mark, Patch):
        has_visible_edge = is_dark or (mark.get_linewidth() > 0 and mark.get_edgecolor()[3] > 0)
        return has_visible_edge and any(
            segment.intersects_bbox(target_bbox, filled=False) for segment in _outline(mark)
        )

    # Line2D (plot など) は、線分の交差とマーカー中心点の包含を別々に判定する。
    if hasattr(mark, "get_xydata"):
        transformed_path = mark.get_transform().transform_path(mark.get_path())
        if mark.get_linestyle() not in NOT_DRAWN and transformed_path.intersects_bbox(
            target_bbox, filled=False
        ):
            return True
        return mark.get_marker() not in NOT_DRAWN and any(
            target_bbox.contains(*point) for point in transformed_path.vertices
        )

    # PathCollection (scatter など) は各点の中心が範囲内に含まれるかを判定する。
    if hasattr(mark, "get_sizes") and len(mark.get_offsets()):
        points = mark.get_offset_transform().transform(mark.get_offsets())
        return any(target_bbox.contains(*point) for point in points)
    return False


def _check_marks(rows: list[Row], renderer: RendererBase) -> list[str]:
    """軸内の文字と線・点・矢印・図形の輪郭・軸線・棒の縁との接触を検査し、警告文のリストを返す。

    `rows` は検査対象の文字行、`renderer` は下地パッチや棒の描画範囲取得に使用する。
    軸に属さない図全体のタイトルなどは対象外とする。
    """
    problems = []
    for text, row_bbox in rows:
        ax = text.axes
        if ax is None:
            continue

        # 棒グラフの棒は「縁をまたぐか」を別基準で判定するため、一般の図形から分離する。
        bars = [bar for group in ax.containers if isinstance(group, BarContainer) for bar in group]
        other_patches = [patch for patch in ax.patches if patch not in bars]
        spines = [*ax.spines.values()] if ax.axison else []
        # `annotate` の矢印は `ax.patches` に含まれないため、注釈から取り出す。文字自身の引き出し線は除く。
        arrow_owners = {
            other.arrow_patch: other
            for other in ax.texts
            if isinstance(other, Annotation) and other.arrow_patch and other is not text
        }
        marks = [*ax.lines, *ax.collections, *other_patches, *spines, *arrow_owners]

        # 下地パッチのある文字は背面の線を隠せるため、文字より手前の要素と、矢印の端や矢尻が
        # 下地で隠れて向きが読めなくなる要素のみを接触対象とする。
        bbox_patch = text.get_bbox_patch()
        if bbox_patch:
            artists_by_zorder = sorted(ax.get_children(), key=Artist.get_zorder)
            patch_bbox = bbox_patch.get_window_extent(renderer)
            candidates, marks = marks, []
            for mark in candidates:
                arrow_endpoints = []
                if isinstance(mark, FancyArrowPatch):
                    # _outline の先頭が矢軸、残りが矢尻の折れ線であるため、始点・終点と矢尻頂点を集める。
                    shaft, *head_segments = _outline(mark)
                    arrow_endpoints = [
                        shaft.vertices[0],
                        shaft.vertices[-1],
                        *(vertex for segment in head_segments for vertex in segment.vertices),
                    ]
                # 注釈の矢印は、その注釈と同じ順番で描かれる。
                drawn_artist = arrow_owners.get(mark, mark)
                is_in_front = artists_by_zorder.index(drawn_artist) > artists_by_zorder.index(text)
                if is_in_front or any(patch_bbox.contains(*point) for point in arrow_endpoints):
                    marks.append(mark)
        if any(_touches(mark, patch_bbox if bbox_patch else row_bbox) for mark in marks):
            problems.append(
                f'a line, a point, an arrow or the edge of a shape touches the text "{_name(text)}"'
            )

        # 棒の内側に完全に収まっている文字は判読できるため、縁をまたぐ場合のみを警告する。
        for bar in bars:
            bar_bbox = bar.get_window_extent(renderer)
            if row_bbox.overlaps(bar_bbox) and not _contains(bar_bbox, row_bbox):
                problems.append(f'the text "{_name(text)}" crosses the edge of a bar')
    return problems


def _check_names(rows: list[Row]) -> list[str]:
    """点に添えた注釈が、別の注釈付きの点により近く誤認を招かないかを検査し、警告文のリストを返す。

    データ座標系で配置され、かつ引き出し線を持たない `Annotation` のみを対象とする。
    """
    # 引き出し線のないデータ座標注釈ごとに、複数行の矩形と対象点の表示座標をまとめる。
    annotation_areas: dict[Annotation, list[Bbox]] = {}
    for text, row_bbox in rows:
        if isinstance(text, Annotation) and text.xycoords == "data" and not text.arrow_patch:
            annotation_areas.setdefault(text, []).append(row_bbox)
    # 注釈の位置には日付やカテゴリ名も指定できるため、軸の数値へ直してから座標変換する。
    point_coords = {
        annotation: annotation.axes.transData.transform(
            (
                annotation.axes.convert_xunits(annotation.xy[0]),
                annotation.axes.convert_yunits(annotation.xy[1]),
            )
        )
        for annotation in annotation_areas
    }

    # 各注釈から同一軸上のすべての対象点までの最短距離を求め、本来の点より明確に近い別点を警告する。
    problems = []
    for annotation, row_bboxes in annotation_areas.items():
        distances = {}
        for other_annotation, point_xy in point_coords.items():
            if other_annotation.axes is annotation.axes:
                # 各軸方向の矩形外への張り出し量 (矩形内なら 0) から点と矩形のユークリッド距離を求める。
                offsets = [
                    np.maximum(row_bbox.min - point_xy, point_xy - row_bbox.max)
                    for row_bbox in row_bboxes
                ]
                distances[other_annotation] = min(
                    np.hypot(*np.maximum(offset, 0)) for offset in offsets
                )
        # 距離差がわずかな配置まで誤検出しないよう、本来の点までの距離の 3/4 未満の別点に限定する。
        problems += [
            f'the name "{_name(annotation)}" is closer to the point of "{_name(other_annotation)}"'
            for other_annotation, distance in distances.items()
            if distance < 0.75 * distances[annotation]
        ]
    return problems


def _check_leaders(rows: list[Row]) -> list[str]:
    """注釈の引き出し線の端が、別の文字により近く誤認を招かないかを検査し、警告文のリストを返す。"""
    problems = []
    for text in dict.fromkeys(row.text for row in rows):
        if not (isinstance(text, Annotation) and text.arrow_patch):
            continue
        # 軸の折れ線は文字側から始まるため、その始点から同一軸上の各文字までの最短距離を求める。
        leader_start = _outline(text.arrow_patch)[0].vertices[0]
        distances: dict[Text, float] = {}
        for other_text, row_bbox in rows:
            if other_text.axes is text.axes:
                offset = np.maximum(row_bbox.min - leader_start, leader_start - row_bbox.max)
                distance = np.hypot(*np.maximum(offset, 0))
                distances[other_text] = min(distance, distances.get(other_text, np.inf))
        nearest_text = min(distances, key=distances.get)
        if distances[nearest_text] < distances[text]:
            problems.append(
                f'the line from the text "{_name(text)}" ends closer to "{_name(nearest_text)}"'
                ' (pass "patchA": None in arrowprops)'
            )
    return problems


def _check_points(figure: Figure) -> list[str]:
    """グラフのクリップ領域の縁で一部だけ切れている点を検出し、警告文のリストを返す。

    点数が `MANY_POINTS` を超える散布図や、クリップが無効な要素は検査対象外とする。
    """
    problems = []
    for ax in figure.axes:
        for mark in [*ax.lines, *ax.collections]:
            # 軸端の点が切れないようクリップを無効にした要素や、clip box を広げた要素もあるため、実効の clip box で判定する。
            clip_bbox = mark.get_clip_box() if mark.get_clip_on() else None
            if not (clip_bbox and ax.get_visible() and mark.get_visible()):
                continue

            # Line2D のマーカーと PathCollection (scatter) の点座標および直径 (pt) を取り出す。
            if isinstance(mark, Line2D) and mark.get_marker() not in NOT_DRAWN:
                points = mark.get_transform().transform(mark.get_xydata())
                # markersize はマーカーの直径 (pt)。
                marker_sizes = [mark.get_markersize()]
            elif isinstance(mark, PathCollection) and len(mark.get_sizes()):
                points = mark.get_offset_transform().transform(mark.get_offsets())
                # scatter の sizes は面積 (pt^2) のため平方根をとって直径 (pt) 相当に直す。
                marker_sizes = np.sqrt(mark.get_sizes())
            else:
                continue

            # 点数の多い散布図では表示範囲の絞り込みにより縁にかかる点が生じるのが自然なため除外する。
            if len(points) > MANY_POINTS:
                continue

            px_per_pt = figure.dpi / 72
            for (x, y), marker_size in zip(points, np.resize(marker_sizes, len(points))):
                # クリップ境界までの最短距離 (pt) が (-半径+1, +半径-1) の範囲内ならマーカーが縁で切れている。
                inset_pt = (
                    min(x - clip_bbox.x0, clip_bbox.x1 - x, y - clip_bbox.y0, clip_bbox.y1 - y)
                    / px_per_pt
                )
                if 1 - marker_size / 2 < inset_pt < marker_size / 2 - 1:
                    label_text = str(mark.get_label())
                    owner_suffix = "" if label_text.startswith("_") else f' of "{label_text}"'
                    problems.append(
                        f"a point{owner_suffix} is cut off at the edge of the graph"
                        " (widen the range, or pass clip_on=False)"
                    )
    return problems


def _check_titles(figure: Figure) -> list[str]:
    """同じグリッド行に左右に並ぶグラフのタイトル高さを比較し、ずれがあれば警告文のリストを返す。

    高さの差が 1/72 インチ (1bp) を超える行ごとに 1 件の警告を返す。
    """
    row_title_heights: dict[tuple, list[float]] = {}
    for ax in figure.axes:
        subplot_spec = ax.get_subplotspec()
        for title in (ax.title, ax._left_title, ax._right_title):
            if subplot_spec and ax.get_visible() and title.get_text().strip():
                # タイトル基準位置の y 座標を画素から 1/72 インチ単位へ変換してグリッド行ごとに集める。
                title_y_pt = (
                    title.get_transform().transform(title.get_position())[1] * 72 / figure.dpi
                )
                row_title_heights.setdefault(
                    (subplot_spec.get_gridspec(), subplot_spec.rowspan.start), []
                ).append(title_y_pt)
    return [
        "the titles of side-by-side graphs are at different heights"
        for heights in row_title_heights.values()
        if max(heights) - min(heights) > 1
    ]


def find_layout_problems(figure: Figure) -> list[str]:
    """`figure` 内の配置の乱れを検査し、英語の警告文を出現順・重複なしのリストで返す。

    問題が検出されない場合は空リストを返す。
    """
    renderer = figure.canvas.get_renderer()
    rows = [
        Row(text, row_bbox)
        for text in _visible_texts(figure)
        for row_bbox in _row_areas(text, renderer)
    ]
    problems = [
        *_check_texts(rows, figure),
        *_check_marks(rows, renderer),
        *_check_names(rows),
        *_check_leaders(rows),
        *_check_points(figure),
        *_check_titles(figure),
    ]
    return list(dict.fromkeys(problems))
