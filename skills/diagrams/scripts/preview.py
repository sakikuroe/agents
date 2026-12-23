"""出来上がった PDF を、目で確かめるための画像にする。

画像は成果物ではないので、図の横ではなく、プロジェクトの .cache/ に置く。1 ページごとの画像のほかに、複数ページなら、
全体の流れを見渡すための一覧も作る。どれを開けばよいかが分かるように、前回から変わったページを知らせる。
"""

from pathlib import Path

import pymupdf

PER_SHEET = 12  # 一覧 1 枚に並べるページ数。3 列なので、4 段になる


def write_previews(
    document: pymupdf.Document, names: list[str], folder: Path, *, scale: float
) -> list[str]:
    """各ページの画像を「名前.png」として folder に書き、利用者に知らせる内容を 1 行ずつ返す。

    names はページごとの名前で、数は document のページ数と同じ。scale は、1/72 インチを何画素にするか。
    folder にあるほかの .png は、前回の画像の残りとみなして消す。
    """
    # 前回と中身が変わったページだけを書き換え、その番号を覚えておく。
    changed, made = [], set()
    for number, (page, name) in enumerate(zip(document, names, strict=True)):
        image = folder / f"{name}.png"
        data = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale)).tobytes("png")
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
            _draw_sheet(document, names, pages).save(sheet)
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


def _draw_sheet(document: pymupdf.Document, names: list[str], pages: range) -> pymupdf.Pixmap:
    """pages の番号 (0 から数える) のページを、縮めて、名前を添えて並べた画像を返す。ページは 1 つ以上あること。"""
    # マスの高さは、最も縦長のページに合わせる。ただし、縦長のページで一覧が長くなりすぎないように、幅までに抑える。
    columns = 2 if len(pages) <= 4 else 3
    width, gap, title = 1900 / columns, 16, 24
    sizes = [document[number].rect for number in pages]
    height = min(max(size.height / size.width for size in sizes) * (width - gap), width)
    rows = -(-len(pages) // columns)  # 切り上げの割り算

    # 灰色の地に、名前と、白い紙に載せたページを、左上から右へ順に置く。
    with pymupdf.open() as book:
        sheet = book.new_page(width=1900 + gap, height=rows * (height + title + gap) + gap)
        sheet.draw_rect(sheet.rect, color=None, fill=(0.8, 0.8, 0.8))
        heading, font = pymupdf.TextWriter(sheet.rect), pymupdf.Font("cjk")
        for index, number in enumerate(pages):
            row, column = divmod(index, columns)
            left, top = gap + column * width, gap + row * (height + title + gap)
            heading.append((left, top + 17), names[number], font=font, fontsize=17)

            # 枠いっぱいに収まる大きさにして、左上にそろえる。
            size = document[number].rect
            zoom = min((width - gap) / size.width, height / size.height)
            place = pymupdf.Rect(
                left, top + title, left + size.width * zoom, top + title + size.height * zoom
            )
            sheet.draw_rect(place, color=None, fill=(1, 1, 1))
            sheet.show_pdf_page(place, document, number)
        heading.write_text(sheet)
        return sheet.get_pixmap()
