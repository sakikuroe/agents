"""組版済みの PDF ページから、図の配置の乱れを幾何学的に検出するモジュール。

元の .tex ソースではなく PDF に実際に描画された線・塗り・文字の位置を解析するため、図の記述方法に
依存せず検査できる。機械的に判定可能な次の 11 項目を対象とし、主役の目立ち方や流れの分かりやすさ
といった構成面の判断は目視で行う。

    1. 文字に線が接触している。
    2. 文字どうしが重なっている。
    3. 文字が箱や領域の縁をまたいでいる。
    4. 文字が箱や領域の縁に近すぎる。
    5. 線が箱を横切っている、または箱どうしが重なっている。
    6. 矢印が短すぎて向きを読み取りにくい。
    7. 枠線のない白い箱が白地に直接置かれ、輪郭が見えない。
    8. 矢印どうしが交差している。
    9. 番号の丸が他の矢印に近接している。
    10. 折れた矢印で、最後の角から矢尻の根元までが短すぎる。
    11. 細い線が文字を横切っている。

数式は 1 つの式内で文字や記号の近接・重なりが生じるのが自然なため、項目 2〜4 の対象外とする。

警告が出た場合は、まず 1 マスの大きさか要素の配置を見直す。ただし、配置には意味があるため、警告を消す
目的で順番や並びを崩さない。意図した重なりであることを確認できた場合は、警告が残っていてもよい。
"""

import math
from collections.abc import Iterator
from itertools import combinations, pairwise, product
from typing import NamedTuple

import pypdfium2 as pdfium
from page_contents import Point, Rect, read_drawings, read_spans

# 以下の長さ定数の単位はすべて 1/72 インチ (1bp) である。

# 文字の周囲に線が入らないよう確保すべき最小余白 (bp)。
TEXT_MARGIN = 1.5
# 文字とそれを囲む箱・領域の縁との間に必要な最小余白 (bp)。
MIN_PADDING = 3
# 矢印全体の最小長さ (bp)。figstyle.sty の矢尻長 8bp の 2 倍とし、矢尻を除いた軸長が矢尻以上になるようにする。
MIN_ARROW = 16
# 折れた矢印における、最後の角から矢尻の根元までの最小直線長さ (bp)。
MIN_ARROW_END = 2
# 番号の丸の縁と他の矢印の中心線との間に必要な最小間隔 (bp)。
MIN_MARK_GAP = 4
# 番号の丸とみなす正方形の箱の一辺の上限 (bp)。figstyle.sty の `number mark` は最小径 17bp である。
MAX_MARK = 24
# 箱や領域の面として認識する塗りの不透明度の下限 (0〜1)。
# figstyle.sty の影 (opacity=0.1) や veil (opacity=0.18) のような薄い面を除外する。
MIN_OPACITY = 0.5

# 連続する頂点列で表した折れ線の型エイリアス。
Line = list[Point]


class Label(NamedTuple):
    """ページ上のテキスト文字列とその推定描画範囲。"""

    # 前後の空白を除いた文字列。
    text: str
    # 推定した描画範囲 (左上原点、単位は 1/72 インチ)。
    area: Rect


class Box(NamedTuple):
    """文字を含み、内部に別の面を含まない末端の箱。"""

    # 警告文で箱を識別するために使用する、箱内の先頭テキスト。
    name: str
    # 箱の外接長方形。
    area: Rect


class Shapes(NamedTuple):
    """PDF ページから抽出した検査用の面・線・折れ角の集合。"""

    # 不透明な塗りの面 (PDF の描画順、すなわち奥から手前の順)。
    surfaces: list[Rect]
    # `surfaces` のうち、枠線を持たず白色 (RGB 各成分 > 0.99) で塗られた面。
    white: list[Rect]
    # 検査対象となる線幅 (0.9〜3bp) の線および矢尻の折れ線一覧。
    lines: list[Line]
    # 折れた線の最後の角と終点の組 `(角の座標, 終点の座標)` の一覧。
    bends: list[tuple[Point, Point]]


def _read_texts(page: pdfium.PdfPage) -> tuple[list[Label], list[Label]]:
    """`page` 上の文字を `(通常文字リスト, 数式リスト)` に分類して返す。空白のみの文字は除外する。"""
    labels, formulas = [], []
    for span in read_spans(page):
        text = span.text.strip()
        if not text:
            continue
        # フォントメトリクスの行高には上下余白が含まれるため、ベースラインと文字サイズから実寸を推定する。
        # 和文を含む通常文字は数式より上方向の背が高いため 0.8 倍、数式は 0.7 倍、下方向は 0.05 倍とする。
        baseline_y, font_size = span.origin.y, span.size
        is_formula = "Math" in span.font
        ascent_ratio = 0.7 if is_formula else 0.8
        text_rect = Rect(
            span.left,
            baseline_y - ascent_ratio * font_size,
            span.right,
            baseline_y + 0.05 * font_size,
        )
        (formulas if is_formula else labels).append(Label(text, text_rect))
    return labels, formulas


def _polylines(items: list[tuple]) -> list[Line]:
    """PDF の線分・3 次ベジェ曲線列 `items` を折れ線リストへ変換して返す。

    直前の折れ線の終点から 0.01bp 未満の位置で始まる要素は同一の折れ線へ連結する。
    """
    polylines = []
    for kind, *coords in items:
        if kind == "l":
            segment_points = list(coords)
        else:
            # 3 次ベジェ曲線をパラメーター t = 0/8..8/8 で 8 本の線分へ分割近似する。
            p0, p1, p2, p3 = coords
            segment_points = [
                p0 * (1 - t) ** 3
                + p1 * (3 * t * (1 - t) ** 2)
                + p2 * (3 * t * t * (1 - t))
                + p3 * t**3
                for t in (step / 8 for step in range(9))
            ]

        if polylines and abs(polylines[-1][-1] - segment_points[0]) < 0.01:
            polylines[-1].extend(segment_points[1:])
        else:
            polylines.append(segment_points)
    return polylines


def _read_shapes(page: pdfium.PdfPage) -> Shapes:
    """`page` の描画パスを検査用の `Shapes` へ分類・正規化して返す。

    影や薄すぎる面、線幅 0.9〜3bp の範囲外の線、極淡色の線は除外する。塗りつぶしの三角矢尻は
    線のみの矢尻と同じ「く」の字の 3 点折れ線へ正規化し、先端のとがった帯 (`chevron`) は
    とがらせる前の長方形範囲へ戻す。
    """
    shapes = Shapes([], [], [], [])
    for drawing in read_drawings(page):
        bounding_rect, first_outline = drawing.rect, _polylines(drawing.items)[0]
        is_filled = "f" in drawing.kind

        # 塗りつぶし矢尻 (先端・左翼・根元・右翼・先端の 5 点、根元が左右の中点) を 3 点の折れ線へ正規化する。
        if (
            is_filled
            and len(first_outline) == 5
            and abs((first_outline[1] + first_outline[3]) / 2 - first_outline[2]) < 0.1
        ):
            tip, left_wing, head_base, right_wing, _ = first_outline
            for line in shapes.lines:
                # 矢尻の根元で途切れている軸線を先端まで延長し、線のみの矢尻を持つ矢印と同じ形にそろえる。
                if abs(line[-1] - head_base) < 1:
                    line.append(tip)
            shapes.lines.append([left_wing, tip, right_wing])
            continue

        # 7 点かつ x 座標が 4 種類の図形を `chevron` 帯とみなし、左右の凹凸の中点をとって元の長方形へ戻す。
        if (
            len(first_outline) == 7
            and len(distinct_xs := sorted({round(point.x, 1) for point in first_outline})) == 4
        ):
            bounding_rect = Rect(
                (distinct_xs[0] + distinct_xs[1]) / 2,
                bounding_rect.y0,
                (distinct_xs[2] + distinct_xs[3]) / 2,
                bounding_rect.y1,
            )

        # 不透明かつ最小辺 3bp 超の面を `surfaces` へ、幅 0.9〜3bp の濃い線を `lines` へ振り分ける。
        is_opaque = is_filled and drawing.fill_opacity >= MIN_OPACITY
        if is_opaque and min(bounding_rect.width, bounding_rect.height) > 3:
            shapes.surfaces.append(bounding_rect)
            if min(drawing.fill) > 0.99 and drawing.kind == "f":
                shapes.white.append(bounding_rect)
        elif drawing.kind == "s" and 0.9 <= drawing.width <= 3 and min(drawing.color) < 0.9:
            shapes.lines.extend(_polylines(drawing.items))
            # 末尾が線分である複数要素パスについて、直前要素が曲線 (丸め角) か 30 度超の屈曲
            # (cos 30° ≒ 0.866 に基づく内積判定 < 0.87) であれば折れ角として記録する。
            if len(drawing.items) >= 2 and drawing.items[-1][0] == "l":
                (prev_kind, *_, prev_point, corner), (_, seg_start, seg_end) = drawing.items[-2:]
                prev_vec, last_vec = corner - prev_point, seg_end - seg_start
                is_corner = prev_kind == "c" or (
                    prev_vec.x * last_vec.x + prev_vec.y * last_vec.y
                    < 0.87 * abs(prev_vec) * abs(last_vec)
                )
                if abs(corner - seg_start) <= 0.01 and is_corner:
                    shapes.bends.append((corner, seg_end))
    return shapes


def _walk(line: Line) -> Iterator[Point]:
    """折れ線 `line` 上を各辺 1bp 以下の間隔でサンプリングした点を順に生成する。"""
    for start_point, end_point in pairwise(line):
        step_count = max(1, math.ceil(abs(end_point - start_point)))
        for step in range(step_count + 1):
            yield start_point + (end_point - start_point) * (step / step_count)


def _crosses(line: Line, area: Rect) -> bool:
    """折れ線 `line` 上のいずれかのサンプル点が長方形 `area` の内部を通るかを返す。"""
    return any(area.contains(point) for point in _walk(line))


def _check_texts(labels: list[Label], formulas: list[Label], shapes: Shapes) -> list[str]:
    """文字と線・他文字・箱や領域の縁との重なりおよび近接を検査し、警告文のリストを返す。

    数式 (`formulas`) については線との接触のみを検査し、文字どうしの重なりや縁からの余白は調べない。
    """
    # すべての通常文字と数式について、`TEXT_MARGIN` 分広げた範囲を線が横切っていないか調べる。
    problems = []
    for text, area in labels + formulas:
        padded_area = area.widen(TEXT_MARGIN)
        if any(_crosses(line, padded_area) for line in shapes.lines):
            problems.append(f'a line touches the text "{text}"')

    # 通常文字どうしの矩形が重なっていないか調べる。
    for first, second in combinations(labels, 2):
        if first.area.intersects(second.area):
            problems.append(f'the texts "{first.text}" and "{second.text}" overlap')

    # 通常文字と、文字の直下に見えている各面の縁との最短余白を調べ、縁またぎと余白不足を検出する。
    for text, area in labels:
        # 手前の面から順に走査し、文字を完全に内包する面へ達したらそれより奥の面は隠れるため打ち切る。
        paddings = []
        for surface in reversed(shapes.surfaces):
            if surface.intersects(area):
                left_pad, right_pad = area.x0 - surface.x0, surface.x1 - area.x1
                top_pad, bottom_pad = area.y0 - surface.y0, surface.y1 - area.y1
                paddings.append(min(left_pad, right_pad, top_pad, bottom_pad))
                if surface.contains(area):
                    break

        # 1bp 以内のはみ出しは縁またぎではなく余白不足として報告する。
        if any(padding < -1 for padding in paddings):
            problems.append(f'the text "{text}" crosses the edge of a box or an area')
        elif any(padding < MIN_PADDING for padding in paddings):
            problems.append(f'the text "{text}" is too close to the edge of its box or area')
    return problems


def _check_boxes(boxes: list[Box], shapes: Shapes) -> list[str]:
    """箱どうしの重なりと、白地上で輪郭が見えない枠線なしの白い箱を検出し、警告文のリストを返す。"""
    # 辺どうしが接しているだけの箱を誤検出しないよう、一方の箱を四方 1bp 縮小して重なりを判定する。
    problems = []
    for first, second in combinations(boxes, 2):
        if first.area.widen(-1).intersects(second.area):
            problems.append(f'the boxes "{first.name}" and "{second.name}" overlap')

    # 枠線のない白い箱であっても、白以外の色の面 (area など) の上に収まっていれば輪郭を視認できる。
    non_white_surfaces = [surface for surface in shapes.surfaces if surface not in shapes.white]
    for name, area in boxes:
        if area in shapes.white and not any(
            surface.contains(area) for surface in non_white_surfaces
        ):
            problems.append(
                f'the white box "{name}" has no visible edge on the white page '
                "(draw it as a box, or place the card on an area)"
            )
    return problems


def _separates(start: Point, end: Point, first_point: Point, second_point: Point) -> bool:
    """`start` と `end` を通る直線の反対側どうしに `first_point` と `second_point` があるかを返す。

    直線からの距離が 1bp 以内の点は線上とみなし、どちらの側にも属さないものとして False を返す。
    """
    direction = end - start
    length = abs(direction) or 1
    # 2 次元外積を線分長で割ることで、符号付き距離 (符号は直線の左右、絶対値は距離) を求める。
    signed_distances = [
        (direction.x * (point.y - start.y) - direction.y * (point.x - start.x)) / length
        for point in (first_point, second_point)
    ]
    return min(signed_distances) < -1 and max(signed_distances) > 1


def _check_lines(boxes: list[Box], shapes: Shapes) -> list[str]:
    """箱貫通・短すぎる矢印・矢印どうしの交差・折れ後の短さ・番号丸への近接を検査して警告文を返す。"""
    # `shapes.lines` には矢尻も含まれるため、等長の 2 線分からなる 3 点の「く」の字を矢尻として分離する。
    arrowheads, shafts = [], []
    for line in shapes.lines:
        is_arrowhead = len(line) == 3 and abs(abs(line[1] - line[0]) - abs(line[2] - line[1])) < 0.1
        (arrowheads if is_arrowhead else shafts).append(line)
    # 終点から 3bp 以内に矢尻先端が存在する軸線を矢印とみなす。
    arrows = [line for line in shafts if any(abs(line[-1] - tip) < 3 for _, tip, _ in arrowheads)]

    # 各線について箱の貫通と、矢印の全長不足を検査する。
    problems = []
    for line in shapes.lines:
        start_point, end_point = line[0], line[-1]
        for name, area in boxes:
            # 両端が箱の内側 (1bp 許容) にある線は箱内部の装飾線とみなし、貫通判定から除外する。
            expanded_box = area.widen(1)
            is_drawn_inside = expanded_box.contains(start_point) and expanded_box.contains(
                end_point
            )
            # 辺への接続線を誤検出しないよう、箱を 3bp 内側へ縮めた領域を横切る場合のみ貫通とする。
            if _crosses(line, area.widen(-3)) and not is_drawn_inside:
                problems.append(f'a line runs through the box "{name}"')
        total_length = sum(abs(p2 - p1) for p1, p2 in pairwise(line))
        if line in arrows and total_length < MIN_ARROW:
            nearest_box = min(
                boxes, key=lambda box: abs(box.area.center - start_point), default=None
            )
            place_suffix = f' near the box "{nearest_box.name}"' if nearest_box else ""
            problems.append(f"an arrow is too short{place_suffix}")

    # 矢印の線分ペアどうしが互いに相手の両側へ分かれる場合を交差として検出する (分岐・合流は除外)。
    for first_arrow, second_arrow in combinations(arrows, 2):
        for (a_start, a_end), (b_start, b_end) in product(
            pairwise(first_arrow), pairwise(second_arrow)
        ):
            if _separates(a_start, a_end, b_start, b_end) and _separates(
                b_start, b_end, a_start, a_end
            ):
                problems.append("two arrows cross each other (another arrangement may avoid it)")

    # 折れた矢印では、最後の角から矢尻の根元までの直線長が `MIN_ARROW_END` 以上あるか調べる。
    for left_wing, tip, right_wing in arrowheads:
        head_base = (left_wing + right_wing) / 2
        for corner, segment_end in shapes.bends:
            # 線の終点が矢尻の先端または根元から 3bp 以内なら、その折れ線に属する矢尻とみなす。
            is_matching_head = min(abs(segment_end - tip), abs(segment_end - head_base)) < 3
            if is_matching_head and abs(corner - tip) - abs(head_base - tip) < MIN_ARROW_END:
                problems.append("a bent arrow has almost no straight line before its head")

    # 数字のみの小さな正方形の箱を番号の丸とみなし、無関係な矢印が縁へ近接していないか調べる。
    for name, area in boxes:
        radius = area.width / 2
        if name.isdigit() and area.width <= MAX_MARK and abs(area.width - area.height) < 1:
            for line in arrows:
                # 縁から内側へ 1bp 超入る線は丸を載せた線自身、始点が丸に近い線は丸から出る矢印として除く。
                mark_gap = min(abs(point - area.center) for point in _walk(line)) - radius
                if (
                    -1 < mark_gap < MIN_MARK_GAP
                    and abs(line[0] - area.center) > radius + MIN_MARK_GAP
                ):
                    problems.append(f'an arrow is too close to the number mark "{name}"')
    return problems


def _check_thin_lines(page: pdfium.PdfPage, texts: list[Label]) -> list[str]:
    """寸法線や引き出し線などの細い線 (幅 0.5bp 以上 0.9bp 未満) が文字を横切っていないか検査する。

    取り消し線のように文字の周辺に収まる短い線と、線より後に描かれた不透明な面で隠れている線は除く。
    """
    drawings = read_drawings(page)
    problems = []
    for next_index, drawing in enumerate(drawings, 1):
        # 塗りのない細い線のみを対象とし、背景に近い極淡色 (RGB 最小成分 >= 0.9) は除外する。
        if drawing.kind != "s" or not 0.5 <= drawing.width < 0.9 or min(drawing.color) >= 0.9:
            continue
        # この線より手前に描画された不透明な面が文字の下にあれば、線は隠れて見えない。
        covering_surfaces = [
            later.rect
            for later in drawings[next_index:]
            if "f" in later.kind and later.fill_opacity >= MIN_OPACITY
        ]
        for text, area in texts:
            # 文字の高さ分だけ広げた範囲に線全体が収まる場合は、取り消し線や下線とみなして除外する。
            if (
                any(_crosses(line, area) for line in _polylines(drawing.items))
                and not any(surface.contains(area) for surface in covering_surfaces)
                and not area.widen(area.height).contains(drawing.rect)
            ):
                problems.append(f'a thin line runs through the text "{text}"')
    return problems


def find_layout_problems(page: pdfium.PdfPage) -> list[str]:
    """`page` 内の配置の乱れを検査し、英語の警告文を出現順・重複なしのリストで返す。

    問題が検出されない場合は空リストを返す。
    """
    # ページから文字と図形を抽出し、文字を含みかつ他の面を内包しない面を箱として特定する。
    labels, formulas = _read_texts(page)
    shapes = _read_shapes(page)
    boxes = []
    for surface in shapes.surfaces:
        contained_texts = [text for text, area in labels + formulas if surface.contains(area)]
        has_nested_surface = any(
            other != surface and surface.contains(other) for other in shapes.surfaces
        )
        if contained_texts and not has_nested_surface:
            boxes.append(Box(contained_texts[0], surface))

    # テキスト・箱・線・細線の 4 観点で検査し、重複を除いて返す。
    problems = [
        *_check_texts(labels, formulas, shapes),
        *_check_boxes(boxes, shapes),
        *_check_lines(boxes, shapes),
        *_check_thin_lines(page, labels + formulas),
    ]
    return list(dict.fromkeys(problems))
