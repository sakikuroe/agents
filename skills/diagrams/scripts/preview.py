"""完成した PDF から目視確認用の PNG 画像を生成するモジュール。

確認用画像は成果物ではないため、図の隣ではなく .cache/ に保存する。複数ページの PDF では、
各ページの個別画像に加えて全体の流れを一覧できるシート画像も生成し、前回から内容が変化した
ページを知らせる文を返す。
"""

import io
import math
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFont

# 一覧シート 1 枚あたりに並べる最大ページ数。3 列構成で最大 4 段となる。
PAGES_PER_SHEET = 12


def write_previews(
    document: pdfium.PdfDocument,
    names: list[str],
    output_dir: Path,
    *,
    scale: float,
    font: Path,
) -> list[str]:
    """PDF の各ページを `<name>.png` として `output_dir` へ書き出し、利用者へ知らせる文を 1 行ずつのリストで返す。

    `names` は各ページの名前 (拡張子を除いたファイル名) で、`document` のページ数と同じ長さを持つ必要がある。
    `scale` は 1/72 インチ (1bp) あたりの画素数を表す描画倍率、`font` は一覧シートの見出しに
    使用するフォントファイルのパスである。内容が前回と一致するページはファイルを上書きせず、
    今回生成されなかった `output_dir` 内の既存 `.png` は前回の残りとして削除する。
    """
    # 各ページを PNG に変換し、前回とバイト列が異なるページのみを書き換えて変更番号を記録する。
    changed_indices: list[int] = []
    written_paths: set[Path] = set()
    for page_index, (page, name) in enumerate(zip(document, names, strict=True)):
        image_path = output_dir / f"{name}.png"
        png_buffer = io.BytesIO()
        page.render(scale=scale).to_pil().save(png_buffer, "PNG")
        png_bytes = png_buffer.getvalue()
        if not image_path.exists() or image_path.read_bytes() != png_bytes:
            image_path.write_bytes(png_bytes)
            changed_indices.append(page_index)
        written_paths.add(image_path)

    # 1 ページのみなら個別画像のパスを返し、複数ページなら変更一覧とシート画像も生成して案内する。
    if len(names) == 1:
        messages = [
            f"preview: {output_dir / names[0]}.png" + ("" if changed_indices else " (unchanged)")
        ]
    else:
        # 全ページ変更または変更なしの場合は個別のページ名を列挙せず要約表現にまとめる。
        if len(changed_indices) in (0, len(names)):
            change_summary = "all pages" if changed_indices else "nothing"
        else:
            change_summary = ", ".join(names[index] for index in changed_indices)
        messages = [
            f"previews: {output_dir / names[0]}.png ... {names[-1]}.png",
            f"changed since the last build: {change_summary}",
        ]
        for start_index in range(0, len(names), PAGES_PER_SHEET):
            page_range = range(start_index, min(start_index + PAGES_PER_SHEET, len(names)))
            sheet_path = output_dir / f"overview-{start_index // PAGES_PER_SHEET + 1}.png"
            _draw_sheet(document, names, page_range, font).save(sheet_path)
            written_paths.add(sheet_path)
            if set(page_range) & set(changed_indices):
                messages.append(
                    f"overview: {sheet_path} ({names[page_range[0]]} ... {names[page_range[-1]]})"
                )

    # ページ数の減少や名前変更により不要となった前回の PNG ファイルを削除する。
    for stale_path in set(output_dir.glob("*.png")) - written_paths:
        stale_path.unlink()
    return messages


def _draw_sheet(
    document: pdfium.PdfDocument, names: list[str], page_range: range, font: Path
) -> Image.Image:
    """`page_range` のページ (0 始まり) を縮小し、ページ名を添えて格子状に並べた画像を返す。

    `page_range` には 1 ページ以上が含まれている必要がある。`names` は全ページの名前一覧、
    `font` は各マスの見出し描画に用いるフォントファイルのパスである。
    """
    # ページ数が 4 以下なら 2 列、5 以上なら 3 列とし、縦長ページで全体が長くなりすぎないよう
    # マスの高さの上限をマスの幅と同じ値に抑える。
    column_count = 2 if len(page_range) <= 4 else 3
    # 全体幅 1900px を列数で等分して 1 マスの幅とし、余白 16px と見出し領域 24px を確保する。
    cell_width, padding, heading_height = 1900 / column_count, 16, 24
    page_sizes = [document[page_index].get_size() for page_index in page_range]
    cell_height = min(
        max(page_height / page_width for page_width, page_height in page_sizes)
        * (cell_width - padding),
        cell_width,
    )
    # 負数の切り捨て除算を利用して、ページ数を列数で割った値の切り上げ (行数) を求める。
    row_count = -(-len(page_range) // column_count)

    # 灰色の背景上に各ページの見出しと縮小画像を左上から右方向へ順に配置する。
    overview = Image.new(
        "RGB",
        (1900 + padding, math.ceil(row_count * (cell_height + heading_height + padding) + padding)),
        "#cccccc",
    )
    canvas = ImageDraw.Draw(overview)
    heading_font = ImageFont.truetype(font, 17)
    for cell_index, (page_index, (page_width, page_height)) in enumerate(
        zip(page_range, page_sizes, strict=True)
    ):
        row, column = divmod(cell_index, column_count)
        left = padding + column * cell_width
        top = padding + row * (cell_height + heading_height + padding)
        # ベースライン基準 (anchor="ls") で見出し文字列の高さ 17px 分下げて配置する。
        canvas.text(
            (left, top + 17), names[page_index], fill="black", font=heading_font, anchor="ls"
        )

        # アスペクト比を保ったままマス内に収まる最大倍率を求め、左上にそろえて貼り付ける。
        render_scale = min((cell_width - padding) / page_width, cell_height / page_height)
        overview.paste(
            document[page_index].render(scale=render_scale).to_pil(),
            (round(left), round(top + heading_height)),
        )
    return overview
