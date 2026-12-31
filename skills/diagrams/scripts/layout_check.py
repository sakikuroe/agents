"""組版済みの PDF ページから、図の配置の乱れを幾何学的に検出するモジュール。

元の .tex ソースではなく PDF に実際に描画された線・塗り・文字の位置を解析するため、図の記述方法に
依存せず検査できる。機械的に判定可能な次の 13 項目を対象とし、主役の目立ち方や流れの分かりやすさ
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
    12. 同じ列に並ぶ同じ形の箱の幅が異なる。
    13. 1 点から枝分かれする線、または 1 点へ合流する線の曲がる位置が、わずかにずれている。

数式は 1 つの式内で文字や記号の近接・重なりが生じるのが自然なため、項目 2〜4 の対象外とする。

警告が出た場合は、まず 1 マスの大きさか要素の配置を見直す。ただし、配置には意味があるため、警告を消す
目的で順番や並びを崩さない。意図した重なりや、幅で量を表す帯であることを確認できた場合は、警告が残って
いてもよい。
"""

import math
from collections.abc import Iterator
from itertools import combinations, pairwise, product
from typing import NamedTuple

import pypdfium2 as pdfium
from page_contents import Drawing, Point, Rect, read_drawings, read_spans

# 以下の長さ定数の単位はすべて 1/72 インチ (1bp) である。

# 文字の周囲に線が入らないよう確保すべき最小余白 (bp)。
TEXT_MARGIN = 1.5
# 文字とそれを囲む箱・領域の縁との間に必要な最小余白 (bp)。
MIN_PADDING = 3
# 矢印全体の最小長さ (bp)。figstyle.sty の矢尻長 8bp の 2 倍とし、矢尻を除いた軸長が矢尻以上になるようにする。
MIN_ARROW = 16
# 他の線の上から出る矢印の最小長さ (bp)。向きは元の線から続けて読めるため、矢尻長 8bp に軸が 2bp 見えればよい。
MIN_BRANCH = 10
# 折れた矢印における、最後の角から矢尻の根元までの最小直線長さ (bp)。
MIN_ARROW_END = 2
# 番号の丸の縁と他の矢印の中心線との間に必要な最小間隔 (bp)。
MIN_MARK_GAP = 4
# 番号の丸とみなす正方形の箱の一辺の上限 (bp)。figstyle.sty の `number mark` は最小径 17bp である。
MAX_MARK = 24
# 箱や領域の面として認識する塗りの不透明度の下限 (0〜1)。
# figstyle.sty の影 (opacity=0.1) や veil (opacity=0.18) のような薄い面を除外する。
MIN_OPACITY = 0.5
# そろっているとみなすずれの上限 (bp)。figstyle.sty の `flow` の線の太さと同じで、線がずれても重なって見える。
ALIGN_TOLERANCE = 1.25
# 同じ列で続いているとみなす箱どうしの上下の間隔の上限 (bp)。figstyle.sty の縦 1 マスと同じ長さとする。
MAX_COLUMN_GAP = 92
# 意図せず生じたとみなす幅の差の上限 (広いほうの幅に対する比)。半分に満たない幅は、意図して狭くしたとみなす。
MAX_WIDTH_DIFFERENCE = 0.5
# 意図せず生じたとみなす曲がる位置のずれの上限 (bp)。`to[elbow]` は両端の箱の中間で曲がるため、箱の幅の差の
# 4 分の 1 だけずれる。15bp は幅の差 60bp に当たり、半マス (84bp) 離れた列への枝分かれで生じる 42bp より小さい。
MAX_BEND_SHIFT = 15

# 連続する頂点列で表した折れ線の型エイリアス。
Line = list[Point]


class NamedArea(NamedTuple):
    """文字または箱の範囲と、警告文でそれを示すための名前。"""

    # 文字の場合は前後の空白を除いた文字列、箱の場合は箱内の先頭の文字列。
    name: str
    # ページ上の範囲 (左上原点、単位は 1/72 インチ)。文字の場合は推定値である。
    area: Rect


class Shapes(NamedTuple):
    """PDF ページから抽出した検査用の面・線・折れ角の集合。"""

    # 不透明な塗りの面 (PDF の描画順、すなわち奥から手前の順)。
    surfaces: list[Rect]
    # `surfaces` のうち、枠線を持たず白色 (RGB 各成分 > 0.99) で塗られた面。
    white: list[Rect]
    # 検査対象となる線幅 (0.9〜3bp) の線および矢尻の折れ線一覧。
    lines: list[Line]
    # `surfaces` の各面の輪郭をなす線分 (l) と曲線 (c) の並び。箱の形が同じかどうかの比較に使う。
    outlines: dict[Rect, str]
    # 折れた線の始点・最後の角・終点の組の一覧。
    bends: list[tuple[Point, Point, Point]]


def _read_texts(page: pdfium.PdfPage) -> tuple[list[NamedArea], list[NamedArea]]:
    """`page` 上の文字を `(通常文字リスト, 数式リスト)` に分類して返す。"""
    labels, formulas = [], []
    for span in read_spans(page):
        # フォントメトリクスの行高には上下余白が含まれるため、ベースラインと文字サイズから実寸を推定する。
        # 和文を含む通常文字は数式より上方向の背が高いため 0.8 倍、数式は 0.7 倍、下方向は 0.05 倍とする。
        is_formula = "Math" in span.font
        ascent_ratio = 0.7 if is_formula else 0.8
        text_rect = Rect(
            span.left,
            span.baseline - ascent_ratio * span.size,
            span.right,
            span.baseline + 0.05 * span.size,
        )
        (formulas if is_formula else labels).append(NamedArea(span.text.strip(), text_rect))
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


def _classify_shapes(drawings: list[Drawing]) -> Shapes:
    """`drawings` を検査用の `Shapes` へ分類・正規化して返す。

    影や薄すぎる面、線幅 0.9〜3bp の範囲外の線、極淡色の線は除外する。塗りつぶしの三角矢尻は
    線のみの矢尻と同じ「く」の字の 3 点折れ線へ正規化し、先端のとがった帯 (`chevron`) は
    とがらせる前の長方形範囲へ戻す。
    """
    shapes = Shapes([], [], [], {}, [])
    for drawing in drawings:
        bounding_rect, first_outline = drawing.rect, _polylines(drawing.items)[0]
        is_filled = drawing.fill is not None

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
            shapes.outlines[bounding_rect] = "".join(kind for kind, *_ in drawing.items)
            if min(drawing.fill) > 0.99 and drawing.color is None:
                shapes.white.append(bounding_rect)
        elif not is_filled and 0.9 <= drawing.width <= 3 and min(drawing.color) < 0.9:
            polylines = _polylines(drawing.items)
            shapes.lines.extend(polylines)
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
                    shapes.bends.append((polylines[-1][0], corner, seg_end))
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


def _check_texts(labels: list[NamedArea], formulas: list[NamedArea], shapes: Shapes) -> list[str]:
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
            problems.append(f'the texts "{first.name}" and "{second.name}" overlap')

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


def _check_boxes(boxes: list[NamedArea], shapes: Shapes) -> list[str]:
    """箱どうしの重なり、箱を横切る線、白地上で輪郭が見えない枠線なしの白い箱を検出し、警告文を返す。"""
    # 辺どうしが接しているだけの箱を誤検出しないよう、一方の箱を四方 1bp 縮小して重なりを判定する。
    problems = []
    for first, second in combinations(boxes, 2):
        if first.area.widen(-1).intersects(second.area):
            problems.append(f'the boxes "{first.name}" and "{second.name}" overlap')

    # 線が箱を横切っていないか調べる。
    for line in shapes.lines:
        for name, area in boxes:
            # 両端が箱の内側 (1bp 許容) にある線は、箱の中に描かれた線とみなして除外する。
            is_drawn_inside = all(area.widen(1).contains(end) for end in (line[0], line[-1]))
            # 辺への接続線を誤検出しないよう、箱を 3bp 内側へ縮めた領域を通る場合のみ横切りとする。
            if not is_drawn_inside and _crosses(line, area.widen(-3)):
                problems.append(f'a line runs through the box "{name}"')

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


def _near(point: Point, boxes: list[NamedArea]) -> str:
    """警告文で場所を示すため、`point` に最も近い箱の名前を添える語句を返す。箱がなければ空文字列を返す。"""
    nearest_box = min(boxes, key=lambda box: abs(box.area.center - point), default=None)
    return f' near the box "{nearest_box.name}"' if nearest_box else ""


def _is_on(point: Point, line: Line) -> bool:
    """`point` が折れ線 `line` の線上 (距離 1bp 未満) にあるかを返す。"""
    return any(abs(point - line_point) < 1 for line_point in _walk(line))


def _check_arrows(boxes: list[NamedArea], shapes: Shapes) -> list[str]:
    """矢印の短さ・矢印どうしの交差・最後の角から矢尻までの短さ・番号の丸への近接を検査して警告文を返す。"""
    # `shapes.lines` には矢尻も含まれるため、等長の 2 線分からなる 3 点の「く」の字を矢尻として分離する。
    arrowheads, shafts = [], []
    for line in shapes.lines:
        is_arrowhead = len(line) == 3 and abs(abs(line[1] - line[0]) - abs(line[2] - line[1])) < 0.1
        (arrowheads if is_arrowhead else shafts).append(line)
    # 終点から 3bp 以内に矢尻先端が存在する軸線を矢印とみなす。
    arrows = [line for line in shafts if any(abs(line[-1] - tip) < 3 for _, tip, _ in arrowheads)]

    # figstyle.sty の `\connect` は、始点から幹まで、幹、幹から終点までを別々の線で描く。矢印の始点が載る線を幹とみなす。
    trunks = [
        line
        for line in shafts
        if any(_is_on(arrow[0], line) for arrow in arrows if arrow is not line)
    ]

    # 矢尻を含めた全長が下限に満たない矢印を調べる。
    problems = []
    for arrow in arrows:
        is_branch = any(_is_on(arrow[0], trunk) for trunk in trunks if trunk is not arrow)
        min_length = MIN_BRANCH if is_branch else MIN_ARROW
        if sum(abs(p2 - p1) for p1, p2 in pairwise(arrow)) < min_length:
            problems.append(f"an arrow is too short{_near(arrow[0], boxes)}")

    # 以降の検査では、幹と、始点から幹まで届く線も矢印として扱う。
    arrows = [
        line
        for line in shafts
        if line in arrows + trunks or any(_is_on(line[-1], trunk) for trunk in trunks)
    ]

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
        for _, corner, segment_end in shapes.bends:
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


def _check_alignment(boxes: list[NamedArea], shapes: Shapes) -> list[str]:
    """同じ列の箱の幅と、枝分かれ・合流する線の曲がる位置の不ぞろいを検査して警告文を返す。"""
    # 中心をそろえて上下に続く同じ形の箱の幅を比べる。形が違う箱は役割も違うため、比べない。
    problems = []
    for first, second in combinations(boxes, 2):
        upper, lower = sorted((first.area, second.area), key=lambda area: area.y0)
        narrow, wide = sorted((upper.width, lower.width))
        if (
            abs(upper.center.x - lower.center.x) <= ALIGN_TOLERANCE
            and 0 <= lower.y0 - upper.y1 <= MAX_COLUMN_GAP
            and shapes.outlines[upper] == shapes.outlines[lower]
            and ALIGN_TOLERANCE < wide - narrow <= MAX_WIDTH_DIFFERENCE * wide
        ):
            problems.append(
                f'the boxes "{first.name}" and "{second.name}" in one column have '
                f"different widths ({first.area.width:.0f}bp and {second.area.width:.0f}bp; "
                "set the widest one as the minimum width of the whole column)"
            )

    # 同じ点から枝分かれする線と、同じ点へ合流する線について、曲がる位置がわずかにずれていないか調べる。
    for (start_a, corner_a, end_a), (start_b, corner_b, end_b) in combinations(shapes.bends, 2):
        is_branch = abs(start_a - start_b) <= ALIGN_TOLERANCE
        is_join = abs(end_a - end_b) <= ALIGN_TOLERANCE
        # 最後の角から同じ向きに進む線どうしに限り、その向きに沿った角のずれを内積で求める。
        direction_a, direction_b = (
            (end - corner) / (abs(end - corner) or 1)
            for corner, end in ((corner_a, end_a), (corner_b, end_b))
        )
        offset = corner_b - corner_a
        shift = abs(offset.x * direction_a.x + offset.y * direction_a.y)
        if (
            (is_branch or is_join)
            and abs(direction_a - direction_b) < 0.01
            and ALIGN_TOLERANCE < shift <= MAX_BEND_SHIFT
        ):
            problems.append(
                f"two lines{_near(start_a if is_branch else end_a, boxes)} bend at slightly "
                "different positions (draw them with one \\connect)"
            )
    return problems


def _check_thin_lines(drawings: list[Drawing], texts: list[NamedArea]) -> list[str]:
    """寸法線や引き出し線などの細い線 (幅 0.5bp 以上 0.9bp 未満) が文字を横切っていないか検査する。

    取り消し線のように文字の周辺に収まる短い線と、線より後に描かれた不透明な面で隠れている線は除く。
    """
    problems = []
    for next_index, drawing in enumerate(drawings, 1):
        # 塗りのない細い線のみを対象とし、背景に近い極淡色 (RGB 最小成分 >= 0.9) は除外する。
        if drawing.fill is not None or not 0.5 <= drawing.width < 0.9 or min(drawing.color) >= 0.9:
            continue
        # この線より手前に描画された不透明な面が文字の下にあれば、線は隠れて見えない。
        covering_surfaces = [
            later.rect
            for later in drawings[next_index:]
            if later.fill is not None and later.fill_opacity >= MIN_OPACITY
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
    # ページから文字と図形を抽出し、文字を含み、かつ他の面を内包しない末端の面を箱として特定する。
    labels, formulas = _read_texts(page)
    drawings = read_drawings(page)
    shapes = _classify_shapes(drawings)
    boxes = []
    for surface in shapes.surfaces:
        contained_texts = [text for text, area in labels + formulas if surface.contains(area)]
        has_nested_surface = any(
            other != surface and surface.contains(other) for other in shapes.surfaces
        )
        if contained_texts and not has_nested_surface:
            boxes.append(NamedArea(contained_texts[0], surface))

    # 文字・箱・矢印・不ぞろい・細い線の 5 観点で検査し、重複を除いて返す。数式だけを囲む面は、式の一部を
    # 強調する塗りであることが多く、幅が式の長さで決まるため、不ぞろいの対象から除く。
    label_boxes = [box for box in boxes if any(box.area.contains(area) for _, area in labels)]
    problems = [
        *_check_texts(labels, formulas, shapes),
        *_check_boxes(boxes, shapes),
        *_check_arrows(boxes, shapes),
        *_check_alignment(label_boxes, shapes),
        *_check_thin_lines(drawings, labels + formulas),
    ]
    return list(dict.fromkeys(problems))
