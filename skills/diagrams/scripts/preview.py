"""完成した PDF から目視確認用の PNG 画像を生成するモジュール。

確認用画像は成果物ではないため、図の隣ではなく .cache/ に保存する。
"""

from pathlib import Path

import pypdfium2 as pdfium


def write_previews(
    document: pdfium.PdfDocument, names: list[str], output_dir: Path, *, scale: float
) -> str:
    """PDF の各ページを `<name>.png` として `output_dir` へ書き出し、その場所を利用者へ知らせる文を返す。

    `names` は各ページの名前 (拡張子を除いたファイル名) で、`document` のページ数と同じ長さを持つ必要がある。
    `scale` は 1/72 インチ (1bp) あたりの画素数を表す描画倍率である。今回生成されなかった
    `output_dir` 内の既存 `.png` は前回の残りとして削除する。
    """
    written_paths: set[Path] = set()
    for page, name in zip(document, names, strict=True):
        image_path = output_dir / f"{name}.png"
        page.render(scale=scale).to_pil().save(image_path)
        written_paths.add(image_path)

    # ページ数の減少や名前変更により不要となった前回の PNG ファイルを削除する。
    for stale_path in set(output_dir.glob("*.png")) - written_paths:
        stale_path.unlink()

    if len(names) == 1:
        return f"preview: {output_dir / names[0]}.png"
    return f"previews: {output_dir / names[0]}.png ... {names[-1]}.png"
