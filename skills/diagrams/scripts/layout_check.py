"""書き出した PDF から、配置の乱れを調べる。

元の .tex ではなく、実際に描かれた線・塗り・文字の位置を見るので、図の書き方によらず調べられる。調べるのは、
機械で判断できる次の 8 つ。それ以外の、主役が目立つか、流れを追えるかといったことは、画像を見て判断する。

    1. 文字に線が重なっている。
    2. 文字どうしが重なっている。
    3. 文字が、箱や領域の縁をまたいでいる。
    4. 文字が、箱や領域の縁に近すぎる。
    5. 線が箱を横切っている。箱どうしが重なっている。
    6. 矢印が短すぎて、向きが読み取りにくい。
    7. 枠線のない白い箱が白地に直接置かれ、輪郭が見えない。
    8. 矢印どうしが交差している。

数式は、1 つの式の中で文字や線が重なるのが普通なので、2 から 4 では調べない。
"""

import math
from itertools import combinations, pairwise
from typing import NamedTuple

import pymupdf

# 長さの単位は、どれも 1/72 インチ。

# 文字と線の間に、少なくとも必要な空き。
TEXT_MARGIN = 1.5
# 文字と、それを囲む箱の縁の間に、少なくとも必要な空き。
MIN_PADDING = 3
# 矢印の長さの下限。矢尻 (長さ 8) を除いた部分が、矢尻と同じ長さになる。
MIN_ARROW = 16
# 面とみなす不透明度の下限。影や薄く重ねた面を、箱や領域とみなさないためにある。
MIN_OPACITY = 0.5

# 折れ線を、通る点の並びで表したもの。
Line = list[pymupdf.Point]


class Label(NamedTuple):
    """文字の内容と、その範囲。"""

    text: str
    area: pymupdf.Rect


class Box(NamedTuple):
    """文字の入った箱。name は、箱を呼び分けるための、中の最初の文字。"""

    name: str
    area: pymupdf.Rect


class Shapes(NamedTuple):
    """ページに描かれた図形。surfaces は塗った面 (奥から順)、white はそのうち枠線のない白い面。"""

    surfaces: list[pymupdf.Rect]
    white: list[pymupdf.Rect]
    lines: list[Line]


def find_layout_problems(page: pymupdf.Page) -> list[str]:
    """1 ページ分の配置の乱れを、英語の説明文のリストで返す。同じ文は 1 度だけ載せる。"""
    labels, formulas = _read_texts(page)
    shapes = _read_shapes(page)
    boxes = _find_boxes(shapes.surfaces, labels + formulas)
    problems = [
        *_check_texts(labels, formulas, shapes),
        *_check_boxes(boxes, shapes),
        *_check_lines(boxes, shapes.lines),
    ]
    return list(dict.fromkeys(problems))


def _check_texts(labels: list[Label], formulas: list[Label], shapes: Shapes) -> list[str]:
    """文字と、線、ほかの文字、箱や領域の縁との重なりを調べる。数式は、線との重なりだけを調べる。"""
    problems = []
    for text, area in labels + formulas:
        around = area + (-TEXT_MARGIN, -TEXT_MARGIN, TEXT_MARGIN, TEXT_MARGIN)
        if any(_crosses(line, around) for line in shapes.lines):
            problems.append(f'a line touches the text "{text}"')

    for a, b in combinations(labels, 2):
        if a.area.intersects(b.area):
            problems.append(f'the texts "{a.text}" and "{b.text}" overlap')

    # 1 までのはみ出しは、縁をまたいでいるとはみなさず、縁に近すぎるほうに数える。
    for text, area in labels:
        paddings = [_padding(surface, area) for surface in _behind(shapes.surfaces, area)]
        if any(padding < -1 for padding in paddings):
            problems.append(f'the text "{text}" crosses the edge of a box or an area')
        elif any(padding < MIN_PADDING for padding in paddings):
            problems.append(f'the text "{text}" is too close to the edge of its box or area')
    return problems


def _check_boxes(boxes: list[Box], shapes: Shapes) -> list[str]:
    """箱どうしの重なりと、輪郭の見えない白い箱を調べる。"""
    # 縁が触れているだけの箱を数えないように、片方を 1 だけ縮めて比べる。
    problems = []
    for a, b in combinations(boxes, 2):
        if (a.area + (1, 1, -1, -1)).intersects(b.area):
            problems.append(f'the boxes "{a.name}" and "{b.name}" overlap')

    # 白い箱も、白くない面に載っていれば輪郭が見える。
    colored = [surface for surface in shapes.surfaces if surface not in shapes.white]
    for name, area in boxes:
        if area in shapes.white and not any(surface.contains(area) for surface in colored):
            problems.append(
                f'the white box "{name}" has no visible edge on the white page '
                "(draw it as a box, or place the card on an area)"
            )
    return problems


def _check_lines(boxes: list[Box], lines: list[Line]) -> list[str]:
    """箱を横切る線、短すぎる矢印、矢印どうしの交差を調べる。"""
    # 矢印は、終点に矢尻の先端がある線。矢尻も「く」の字の線として lines に入っているので、分けておく。
    tips = [line[1] for line in lines if _is_arrow_head(line)]
    arrows = [
        line
        for line in lines
        if not _is_arrow_head(line) and any(abs(line[-1] - tip) < 3 for tip in tips)
    ]

    # 両端とも箱の中にある線は、箱の中に描いたものなので、横切っているとはみなさない。
    problems = []
    for line in lines:
        start, end = line[0], line[-1]
        for name, area in boxes:
            around = area + (-1, -1, 1, 1)
            drawn_inside = around.contains(start) and around.contains(end)
            if _crosses(line, area + (3, 3, -3, -3)) and not drawn_inside:
                problems.append(f'a line runs through the box "{name}"')
        if line in arrows and _length(line) < MIN_ARROW:
            near = min(boxes, key=lambda box: _distance(box.area, start), default=None)
            place = f' near the box "{near.name}"' if near else ""
            problems.append(f"an arrow is too short{place}")

    if any(_intersect(a, b) for a, b in combinations(arrows, 2)):
        problems.append("two arrows cross each other (another arrangement may avoid it)")
    return problems


def _read_texts(page: pymupdf.Page) -> tuple[list[Label], list[Label]]:
    """ページの文字を、普通の文字と数式に分けて返す。空白だけの文字は除く。"""
    labels, formulas = [], []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                text = span["text"].strip()
                if not text:
                    continue
                # 書体が持つ行の高さには余白が含まれるので、基準線と字の大きさから範囲を求める。
                # 和文は、欧文や数式より背が高い。
                left, _, right, _ = span["bbox"]
                baseline, size = span["origin"][1], span["size"]
                is_formula = "Math" in span["font"]
                height = 0.7 if is_formula else 0.8
                area = pymupdf.Rect(left, baseline - height * size, right, baseline + 0.05 * size)
                (formulas if is_formula else labels).append(Label(text, area))
    return labels, formulas


def _read_shapes(page: pymupdf.Page) -> Shapes:
    """ページの面と線を返す。影、印の中の白い模様、細すぎる線や太すぎる線は除く。

    塗った三角の矢尻は、線だけの矢尻と同じ「く」の字の線にする。先のとがった帯は、とがらせる前の長方形にする。
    """
    shapes = Shapes([], [], [])
    for drawing in page.get_drawings():
        rect, outline = drawing["rect"], _polylines(drawing["items"])[0]
        filled = "f" in drawing["type"]

        # 塗った矢尻は、先端、左、根元、右、先端の順の 5 点で描かれ、根元は左右の真ん中にある。
        if filled and len(outline) == 5 and abs((outline[1] + outline[3]) / 2 - outline[2]) < 0.1:
            tip, left, base, right, _ = outline
            for line in shapes.lines:
                if abs(line[-1] - base) < 1:  # 矢尻の根元で終わっている軸を、先端まで延ばす
                    line.append(tip)
            shapes.lines.append([left, tip, right])
            continue

        # 先のとがった帯は、7 点で描かれ、x 座標が 4 通りある。とがらせる前の縁は、左右それぞれ 2 つの x の真ん中。
        if len(outline) == 7 and len(xs := sorted({round(point.x, 1) for point in outline})) == 4:
            rect = pymupdf.Rect((xs[0] + xs[1]) / 2, rect.y0, (xs[2] + xs[3]) / 2, rect.y1)

        opaque = filled and (drawing["fill_opacity"] or 0) >= MIN_OPACITY
        if opaque and min(rect.width, rect.height) > 3:
            shapes.surfaces.append(rect)
            if min(drawing["fill"]) > 0.99 and drawing["type"] == "f":
                shapes.white.append(rect)
        elif (
            drawing["type"] == "s" and 0.9 <= drawing["width"] <= 3 and min(drawing["color"]) < 0.9
        ):
            shapes.lines.extend(_polylines(drawing["items"]))
    return shapes


def _polylines(items: list[tuple]) -> list[Line]:
    """PDF の線と曲線を、折れ線に直す。前の終点から続くものは、1 本につなぐ。四角形は、左上から 1 周する線にする。"""
    result = []
    for kind, *args in items:
        if kind == "l":
            points = list(args)
        elif kind == "c":
            # 3 次のベジェ曲線は、8 本の線分で近似する。
            p0, p1, p2, p3 = args
            points = [
                p0 * (1 - t) ** 3
                + p1 * (3 * t * (1 - t) ** 2)
                + p2 * (3 * t * t * (1 - t))
                + p3 * t**3
                for t in (step / 8 for step in range(9))
            ]
        else:
            rect = pymupdf.Rect(args[0].rect if kind == "qu" else args[0])
            points = [rect.tl, rect.tr, rect.br, rect.bl, rect.tl]

        if result and abs(result[-1][-1] - points[0]) < 0.01:
            result[-1].extend(points[1:])
        else:
            result.append(points)
    return result


def _find_boxes(surfaces: list[pymupdf.Rect], texts: list[Label]) -> list[Box]:
    """文字が入っていて、中に別の面を含まない面を、箱とみなして返す。順は surfaces と同じ。"""
    boxes = []
    for surface in surfaces:
        names = [text for text, area in texts if surface.contains(area)]
        nested = any(other != surface and surface.contains(other) for other in surfaces)
        if names and not nested:
            boxes.append(Box(names[0], surface))
    return boxes


def _behind(surfaces: list[pymupdf.Rect], area: pymupdf.Rect) -> list[pymupdf.Rect]:
    """文字の範囲 area のすぐ後ろに見えている面を、手前から順に返す。"""
    # 文字を丸ごと囲む面があれば、それより奥の面は隠れているので、そこで止める。
    visible = []
    for surface in reversed(surfaces):
        if surface.intersects(area):
            visible.append(surface)
            if surface.contains(area):
                break
    return visible


def _padding(surface: pymupdf.Rect, area: pymupdf.Rect) -> float:
    """面の縁から、中の文字までの空きのうち、最も狭いもの。文字がはみ出していれば負になる。"""
    return min(
        area.x0 - surface.x0,
        area.y0 - surface.y0,
        surface.x1 - area.x1,
        surface.y1 - area.y1,
    )


def _crosses(line: Line, area: pymupdf.Rect) -> bool:
    """線の一部が、範囲 area の中を通るか。"""
    # 線の上に 1 以下の間隔で点を取り、どれかが範囲に入るかを見る。
    for start, end in pairwise(line):
        steps = max(1, math.ceil(abs(end - start)))
        for step in range(steps + 1):
            if area.contains(start + (end - start) * (step / steps)):
                return True
    return False


def _intersect(line_a: Line, line_b: Line) -> bool:
    """2 本の線が交差しているか。同じ所から枝分かれする線や、途中で合流する線は、交差とみなさない。"""
    for a1, a2 in pairwise(line_a):
        for b1, b2 in pairwise(line_b):
            if _separates(a1, a2, b1, b2) and _separates(b1, b2, a1, a2):
                return True
    return False


def _separates(
    start: pymupdf.Point, end: pymupdf.Point, p: pymupdf.Point, q: pymupdf.Point
) -> bool:
    """start と end を通る直線の両側に、p と q が分かれているか。直線から 1 以内にある点は、どちらの側とも数えない。"""
    direction = end - start
    length = abs(direction) or 1
    # 外積を長さで割ると、直線からの距離になる。符号は、直線のどちら側にあるかを表す。
    sides = [
        (direction.x * (point.y - start.y) - direction.y * (point.x - start.x)) / length
        for point in (p, q)
    ]
    return min(sides) < -1 and max(sides) > 1


def _length(line: Line) -> float:
    """折れ線の長さ。"""
    return sum(abs(end - start) for start, end in pairwise(line))


def _is_arrow_head(line: Line) -> bool:
    """長さの等しい 2 本の線が「く」の字につながった形か。"""
    return len(line) == 3 and abs(abs(line[1] - line[0]) - abs(line[2] - line[1])) < 0.1


def _distance(area: pymupdf.Rect, point: pymupdf.Point) -> float:
    """範囲の中心から点までの距離。"""
    return abs((area.tl + area.br) / 2 - point)
