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

import pymupdf

TEXT_MARGIN = 1.5  # 文字と線の間に、少なくとも必要な空き
MIN_PADDING = 3  # 文字と、それを囲む箱の縁の間に、少なくとも必要な空き
MIN_ARROW = 16  # 矢尻 (長さ 8) を除いた部分が、矢尻と同じ長さになる矢印の長さ
MIN_OPACITY = 0.5  # 影や薄く重ねた面は、箱や領域とみなさない


def find_layout_problems(page: pymupdf.Page) -> list[str]:
    """1 ページ分の配置の乱れを、説明文のリストで返す。"""
    labels, formulas = _texts(page)
    surfaces, lines, white = _shapes(page)
    problems = []

    for text, box in labels + formulas:
        if any(_crosses(line, box + (-TEXT_MARGIN, -TEXT_MARGIN, TEXT_MARGIN, TEXT_MARGIN)) for line in lines):
            problems.append(f'a line touches the text "{text}"')
    for (text_a, a), (text_b, b) in combinations(labels, 2):
        if a.intersects(b):
            problems.append(f'the texts "{text_a}" and "{text_b}" overlap')
    for text, box in labels:
        paddings = [_padding(surface, box) for surface in _behind(surfaces, box)]
        if any(padding < -1 for padding in paddings):
            problems.append(f'the text "{text}" crosses the edge of a box or an area')
        elif any(padding < MIN_PADDING for padding in paddings):
            problems.append(f'the text "{text}" is too close to the edge of its box or area')

    boxes = _boxes(surfaces, labels + formulas)
    for (name_a, a), (name_b, b) in combinations(boxes, 2):
        if (a + (1, 1, -1, -1)).intersects(b):
            problems.append(f'the boxes "{name_a}" and "{name_b}" overlap')
    for name, box in boxes:
        if box in white and not any(other not in white and other.contains(box) for other in surfaces):
            problems.append(f'the white box "{name}" has no visible edge on the white page (draw it as a box, or place the card on an area)')
    heads = [line[1] for line in lines if _is_arrow_head(line)]
    arrows = [line for line in lines if not _is_arrow_head(line) and any(abs(line[-1] - tip) < 3 for tip in heads)]
    for line in lines:
        start, end = line[0], line[-1]
        for name, box in boxes:
            around = box + (-1, -1, 1, 1)
            if _crosses(line, box + (3, 3, -3, -3)) and not (around.contains(start) and around.contains(end)):
                problems.append(f'a line runs through the box "{name}"')
        if line in arrows and _length(line) < MIN_ARROW:
            near = min(boxes, key=lambda item: _distance(item[1], start), default=None)
            problems.append("an arrow is too short" + (f' near the box "{near[0]}"' if near else ""))
    if any(_intersect(a, b) for a, b in combinations(arrows, 2)):
        problems.append("two arrows cross each other (another arrangement may avoid it)")
    return list(dict.fromkeys(problems))


def _texts(page: pymupdf.Page) -> tuple[list, list]:
    """文字を (内容, 範囲) の組にし、普通の文字と数式に分けて返す。"""
    labels, formulas = [], []
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                text = span["text"].strip()
                if not text:
                    continue
                # 書体が持つ行の高さには余白が含まれるので、基準線と字の大きさから範囲を求める
                x0, _, x1, _ = span["bbox"]
                y, size = span["origin"][1], span["size"]
                is_formula = "Math" in span["font"]
                height = 0.7 if is_formula else 0.8  # 和文は欧文や数式より背が高い
                box = pymupdf.Rect(x0, y - height * size, x1, y + 0.05 * size)
                (formulas if is_formula else labels).append((text, box))
    return labels, formulas


def _shapes(page: pymupdf.Page) -> tuple[list, list, list]:
    """塗った面の範囲、線 (点の並び)、枠線のない白い面の範囲を返す。印の中の白い模様は除く。

    塗った三角の矢尻は、線だけの矢尻と同じ「く」の字の線として、先のとがった帯は、とがらせる前の長方形として返す。
    """
    surfaces, lines, white = [], [], []
    for drawing in page.get_drawings():
        rect, outline = drawing["rect"], _polylines(drawing["items"])[0]
        if "f" in drawing["type"] and len(outline) == 5 and abs((outline[1] + outline[3]) / 2 - outline[2]) < 0.1:
            tip, left, base, right, _ = outline
            for line in lines:
                if abs(line[-1] - base) < 1:  # 矢尻の根元で終わっている軸を、先端まで延ばす
                    line.append(tip)
            lines.append([left, tip, right])
            continue
        if len(outline) == 7 and len(xs := sorted({round(point.x, 1) for point in outline})) == 4:
            rect = pymupdf.Rect((xs[0] + xs[1]) / 2, rect.y0, (xs[2] + xs[3]) / 2, rect.y1)
        if "f" in drawing["type"] and (drawing["fill_opacity"] or 0) >= MIN_OPACITY and min(rect.width, rect.height) > 3:
            surfaces.append(rect)
            if min(drawing["fill"]) > 0.99 and drawing["type"] == "f":
                white.append(rect)
        elif drawing["type"] == "s" and 0.9 <= drawing["width"] <= 3 and min(drawing["color"]) < 0.9:
            lines.extend(_polylines(drawing["items"]))
    return surfaces, lines, white


def _polylines(items: list) -> list[list[pymupdf.Point]]:
    """PDF の線と曲線を、つながった点の並びに直す。"""
    result = []
    for kind, *args in items:
        if kind == "l":
            points = list(args)
        elif kind == "c":
            p0, p1, p2, p3 = args
            points = [p0 * (1 - t) ** 3 + p1 * (3 * t * (1 - t) ** 2) + p2 * (3 * t * t * (1 - t)) + p3 * t**3
                      for t in (i / 8 for i in range(9))]
        else:
            rect = pymupdf.Rect(args[0].rect if kind == "qu" else args[0])
            points = [rect.tl, rect.tr, rect.br, rect.bl, rect.tl]
        if result and abs(result[-1][-1] - points[0]) < 0.01:
            result[-1].extend(points[1:])
        else:
            result.append(points)
    return result


def _boxes(surfaces: list, texts: list) -> list[tuple[str, pymupdf.Rect]]:
    """文字が入っていて、中に別の面を含まない面を「箱」とみなし、(中の文字, 範囲) の組で返す。"""
    boxes = []
    for surface in surfaces:
        names = [text for text, box in texts if surface.contains(box)]
        nested = any(other != surface and surface.contains(other) for other in surfaces)
        if names and not nested:
            boxes.append((names[0], surface))
    return boxes


def _behind(surfaces: list, box: pymupdf.Rect) -> list:
    """文字のすぐ後ろに見えている面を返す。文字を丸ごと囲む面があれば、それより奥の面は隠れている。"""
    visible = []
    for surface in reversed(surfaces):  # 手前の面から順に見る
        if surface.intersects(box):
            visible.append(surface)
            if surface.contains(box):
                break
    return visible


def _padding(surface: pymupdf.Rect, box: pymupdf.Rect) -> float:
    """面の縁から、中の文字までの空きのうち、最も狭いもの。文字がはみ出していれば負になる。"""
    return min(box.x0 - surface.x0, box.y0 - surface.y0, surface.x1 - box.x1, surface.y1 - box.y1)


def _crosses(line: list[pymupdf.Point], box: pymupdf.Rect) -> bool:
    """線の一部が範囲の中を通るか。"""
    return any(box.contains(a + (b - a) * (i / steps))
               for a, b in pairwise(line)
               for steps in [max(1, math.ceil(abs(b - a)))]
               for i in range(steps + 1))


def _intersect(line_a: list[pymupdf.Point], line_b: list[pymupdf.Point]) -> bool:
    """2 本の線が交差しているか。同じ所から枝分かれする線や、途中で合流する線は、交差とみなさない。"""
    def side(p: pymupdf.Point, a: pymupdf.Point, b: pymupdf.Point) -> float:
        """点 p が、直線 ab のどちら側に、どれだけ離れているか。"""
        return ((b.x - a.x) * (p.y - a.y) - (b.y - a.y) * (p.x - a.x)) / (abs(b - a) or 1)

    return any(min(side(a1, b1, b2), side(a2, b1, b2)) < -1 and max(side(a1, b1, b2), side(a2, b1, b2)) > 1
               and min(side(b1, a1, a2), side(b2, a1, a2)) < -1 and max(side(b1, a1, a2), side(b2, a1, a2)) > 1
               for a1, a2 in pairwise(line_a) for b1, b2 in pairwise(line_b))


def _length(line: list[pymupdf.Point]) -> float:
    return sum(abs(b - a) for a, b in pairwise(line))


def _is_arrow_head(line: list[pymupdf.Point]) -> bool:
    """長さの等しい 2 本の線が「く」の字につながった形か。"""
    return len(line) == 3 and abs(abs(line[1] - line[0]) - abs(line[2] - line[1])) < 0.1


def _distance(box: pymupdf.Rect, point: pymupdf.Point) -> float:
    return abs((box.tl + box.br) / 2 - point)
