"""出来上がった PDF を、目で確かめるための画像にする。

画像は成果物ではないので、図の横ではなく、プロジェクトの .cache/ に置く。1 ページごとの画像のほかに、複数ページなら、
全体の流れを見渡すための一覧も作る。どれを開けばよいかが分かるように、前回から変わったページを知らせる。
"""

import io
import math
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFont

PER_SHEET = 12  # 一覧 1 枚に並べるページ数。3 列なので、4 段になる


def write_previews(
    document: pdfium.PdfDocument,
    names: list[str],
    folder: Path,
    *,
    scale: float,
    font: Path | None,
) -> list[str]:
    """各ページの画像を「名前.png」として folder に書き、利用者に知らせる内容を 1 行ずつ返す。

    names はページごとの名前で、数は document のページ数と同じ。scale は、1/72 インチを何画素にするか。
    font は、一覧に添える名前の書体。None なら Pillow の既定の書体にする (和文の字はない)。
    folder にあるほかの .png は、前回の画像の残りとみなして消す。
    """
    # 前回と中身が変わったページだけを書き換え、その番号を覚えておく。
    changed, made = [], set()
    for number, (page, name) in enumerate(zip(document, names, strict=True)):
        image = folder / f"{name}.png"
        data = _png(page.render(scale=scale).to_pil())
        if not image.exists() or image.read_bytes() != data:
            image.write_bytes(data)
            changed.append(number)
        made.add(image)

    # 複数ページなら一覧も作り、変わったページを含む一覧だけを知らせる。
    if len(names) == 1:
        report = [f"preview: {folder / names[0]}.png" + ("" if changed else " (unchanged)")]
    else:
        report = [
            f"previews: {folder / names[0]}.png ... {names[-1]}.png",
            "changed since the last build: " + _describe(changed, names),
        ]
        for start in range(0, len(names), PER_SHEET):
            pages = range(start, min(start + PER_SHEET, len(names)))
            sheet = folder / f"overview-{start // PER_SHEET + 1}.png"
            sheet.write_bytes(_png(_draw_sheet(document, names, pages, font)))
            made.add(sheet)
            if set(pages) & set(changed):
                report.append(f"overview: {sheet} ({names[pages[0]]} ... {names[pages[-1]]})")

    # ページが減ったときや、名前が変わったときに残る、前回の画像を消す。
    for old in set(folder.glob("*.png")) - made:
        old.unlink()
    return report


def _describe(changed: list[int], names: list[str]) -> str:
    """変わったページを、名前を並べた文字列にする。全部のときと 1 つもないときは、名前を並べずにそう書く。"""
    if len(changed) in (0, len(names)):
        return "all pages" if changed else "nothing"
    return ", ".join(names[number] for number in changed)


def _draw_sheet(
    document: pdfium.PdfDocument, names: list[str], pages: range, font: Path | None
) -> Image.Image:
    """pages の番号 (0 から数える) のページを、縮めて、名前を添えて並べた画像を返す。ページは 1 つ以上あること。"""
    # マスの高さは、最も縦長のページに合わせる。ただし、縦長のページで一覧が長くなりすぎないように、幅までに抑える。
    columns = 2 if len(pages) <= 4 else 3
    width, gap, title = 1900 / columns, 16, 24
    sizes = [document[number].get_size() for number in pages]
    height = min(
        max(page_height / page_width for page_width, page_height in sizes) * (width - gap), width
    )
    rows = -(-len(pages) // columns)  # 切り上げの割り算

    # 灰色の地に、名前と、ページの画像を、左上から右へ順に置く。ページの画像は、白い紙に描いてある。
    sheet = Image.new(
        "RGB", (1900 + gap, math.ceil(rows * (height + title + gap) + gap)), "#cccccc"
    )
    draw = ImageDraw.Draw(sheet)
    heading = ImageFont.truetype(font, 17) if font else ImageFont.load_default(size=17)
    for index, (number, (page_width, page_height)) in enumerate(zip(pages, sizes, strict=True)):
        row, column = divmod(index, columns)
        left, top = gap + column * width, gap + row * (height + title + gap)
        draw.text((left, top + 17), names[number], fill="black", font=heading, anchor="ls")

        # 枠いっぱいに収まる大きさにして、左上にそろえる。
        zoom = min((width - gap) / page_width, height / page_height)
        sheet.paste(document[number].render(scale=zoom).to_pil(), (round(left), round(top + title)))
    return sheet


def _png(image: Image.Image) -> bytes:
    """画像を PNG のバイト列にする。"""
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()
