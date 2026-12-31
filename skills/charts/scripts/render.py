"""コンテナ内でグラフプログラムを実行し、選ばれた形式のグラフと確認用 PNG 画像を書き出すスクリプト。

グラフ中の文字と数式は LaTeX で組版する。matplotlib は PDF を直接書き出さず、図を LaTeX 用の描画命令の
ファイル (.pgf) として書き出し、それを LuaLaTeX が PDF に変換する。

build.py からコンテナ内で呼び出される。標準出力には、グラフの寸法と、確認用 PNG 画像および
書き出したグラフの場所を出力する。グラフプログラム自身の標準出力、配置チェックの警告、およびエラーメッセージはすべて
標準エラー出力へ送る。
"""

import argparse
import contextlib
import io
import os
import re
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import figstyle  # noqa: F401  # 読み込むだけで matplotlib の既定デザインを適用する
import matplotlib.pyplot as plt
import pikepdf
import pypdfium2 as pdfium
from fontTools.ttLib import TTFont
from layout_check import find_layout_problems
from matplotlib.backends.backend_pgf import _get_preamble
from matplotlib.figure import Figure

# 確認用画像の倍率。1bp を 2 画素で描画し、小さな文字まで読み取れる大きさにする。
PREVIEW_SCALE = 2


def run_program(source_path: Path) -> list[Figure]:
    """`source_path` のグラフプログラムを実行し、生成された Figure を番号順のリストで返す。

    図が 1 つも作成されなかった場合は空リストを返す。副作用として、同一ディレクトリーの補助モジュールを
    読み込めるよう `sys.path` の先頭に `source_path.parent` を追加し、プログラムの標準出力を
    標準エラー出力へ切り替える。プログラムが `sys.exit(0)` または `sys.exit()` で終了した場合は正常終了とみなして
    図を回収し、それ以外の終了コードの場合はエラーを表示して終了する。
    """
    sys.path.insert(0, str(source_path.parent))
    with contextlib.redirect_stdout(sys.stderr):
        try:
            runpy.run_path(str(source_path), run_name="__main__")
        except SystemExit as exit_exc:
            # `sys.exit(main())` で終了する一般的なスクリプトでは 0 または None を正常終了とみなす。
            if exit_exc.code not in (0, None):
                sys.exit(f"error: the script stopped with sys.exit({exit_exc.code!r})")
    return [plt.figure(figure_number) for figure_number in plt.get_fignums()]


def typeset(figures: list[Figure], build_dir: Path) -> Path:
    """`figures` の全図を 1 図 1 ページの単一 PDF にまとめて `build_dir` へ出力し、そのパスを返す。

    各図を .pgf として書き出し、それらを読み込む 1 本の TeX ソースを LuaLaTeX で PDF に変換する。
    中間ファイルもすべて `build_dir` へ書き出す。LaTeX の起動を 1 回に集約して
    処理時間を短縮する。フォントに存在しない文字が検出された場合は警告を標準エラー出力へ表示して
    処理を継続する。LuaLaTeX の組版が失敗した場合は、LaTeX の出力の末尾とログの場所を表示して終了する。
    """
    # 各図を .pgf として書き出し、図ごとのページ寸法を設定して 1 本の TeX ソースへまとめる。
    # \hoffset と \voffset に -1in を指定し、TeX 既定の左・上 1 インチの余白を打ち消す。
    page_commands = []
    for figure_number, figure in enumerate(figures, 1):
        figure.savefig(build_dir / f"{figure_number}.pgf")
        width_in, height_in = figure.get_size_inches()
        page_commands.append(
            rf"\pagewidth={width_in:f}in \pageheight={height_in:f}in "
            rf"\shipout\vbox{{\hbox{{\input{{{figure_number}.pgf}}}}}}"
        )
    tex_path = build_dir / "book.tex"
    tex_path.write_text(
        "\n".join(
            [
                r"\documentclass{article}",
                r"\usepackage{pgf}",
                _get_preamble(),
                r"\hoffset=-1in \voffset=-1in",
                r"\begin{document}",
                *page_commands,
                r"\end{document}",
            ]
        )
    )

    # 長い警告行がログの途中で折り返されて抽出漏れしないよう max_print_line を 1000 に設定する。
    # 組版失敗時は LaTeX の出力を表示して終了させるため check=False とする。
    result = subprocess.run(
        [
            "lualatex",
            "-interaction=nonstopmode",
            "-halt-on-error",
            "-no-shell-escape",
            tex_path.name,
        ],
        cwd=build_dir,
        env={**os.environ, "max_print_line": "1000"},
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    log_path = tex_path.with_suffix(".log")
    if result.returncode:
        sys.exit(f"error: LaTeX failed\n{result.stdout[-1500:]}\n(full log: {log_path})")

    # ログから欠落文字の警告を重複除去して抽出し、標準エラー出力へ通知する。
    log_text = log_path.read_text(errors="replace")
    for line in sorted(set(re.findall(r"Missing character: .*", log_text))):
        print(f"warning: {line}", file=sys.stderr)
    return tex_path.with_suffix(".pdf")


def write_pdfs(combined_pdf: Path, names: list[str], output_dir: Path) -> list[Path]:
    """`combined_pdf` の各ページを 1 ページの `<名前>.pdf` として `output_dir` へ書き出し、パスのリストを返す。

    ファイルを小さくするため、表示にも文字の検索にも使われないデータを取り除く。
    """
    figure_paths = [output_dir / f"{name}.pdf" for name in names]
    with pikepdf.open(combined_pdf) as document:
        # LuaLaTeX は、1 書体あたり数十 KB の文字コード対応表 (cmap) もフォントとともに PDF へ埋め込む。
        # CID フォントの表示や検索には使われない表であるため、フォント名の表 (name) とともに取り除く。
        # 貼り込んだ PDF に含まれうる CID 以外のフォントは、表示に cmap を必要とするため変更しない。
        cid_fonts = [
            item
            for item in document.objects
            if isinstance(item, pikepdf.Dictionary) and item.get("/Subtype") == "/CIDFontType2"
        ]
        for cid_font in cid_fonts:
            # 貼り込んだ PDF では、フォントが埋め込まれていない場合がある。
            font_file = cid_font.FontDescriptor.get("/FontFile2")
            if font_file is None:
                continue
            font = TTFont(io.BytesIO(font_file.read_bytes()), recalcBBoxes=False)
            for tag in ("cmap", "name"):
                if tag in font:
                    del font[tag]
            font_data = io.BytesIO()
            font.save(font_data)
            font_file.write(font_data.getvalue())
            font_file.Length1 = len(font_data.getvalue())

        for page, figure_path in zip(document.pages, figure_paths, strict=True):
            with pikepdf.new() as single_pdf:
                single_pdf.pages.append(page)
                single_pdf.save(figure_path)
    return figure_paths


def write_svgs(pdf_path: Path, names: list[str], output_dir: Path) -> list[Path]:
    """`pdf_path` の各ページを `<名前>.svg` として `output_dir` へ書き出し、パスのリストを返す。"""
    svg_paths = [output_dir / f"{name}.svg" for name in names]
    for page_number, svg_path in enumerate(svg_paths, 1):
        # pdftocairo は 1 回の呼び出しで 1 ページのみを SVG へ変換する。
        command = ["pdftocairo", "-svg", "-f", str(page_number), "-l", str(page_number)]
        subprocess.run([*command, pdf_path, svg_path], check=True)
    return svg_paths


def write_pngs(
    document: pdfium.PdfDocument, names: list[str], output_dir: Path, *, scale: float
) -> list[Path]:
    """`document` の各ページを `<名前>.png` として `output_dir` へ書き出し、パスのリストを返す。

    `scale` は 1bp (1/72 インチ) あたりの画素数を表す。
    """
    png_paths = [output_dir / f"{name}.png" for name in names]
    for page, png_path in zip(document, png_paths, strict=True):
        page.render(scale=scale).to_pil().save(png_path)
    return png_paths


def main() -> None:
    """引数を解析し、グラフの実行・組版・配置検査と、選ばれた形式での書き出しを行う。

    図が 1 つも生成されなかった場合は、エラーを表示して非 0 で終了する。プログラムの実行中や組版中に
    発生した例外は捕捉せず、Python の標準のトレースバックを表示して終了する。
    """
    # build.py から渡された引数を解析する。
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--format", dest="formats", action="append")
    parser.add_argument("--scale", type=float)
    args = parser.parse_args()

    # 確認用画像と中間ファイルを置くディレクトリーを、前回の内容が残らないよう毎回作り直す。
    # 拡張子だけが異なる同名のソースと混ざらないよう、ディレクトリー名には拡張子も含める。
    cache_dir = args.source.parent / ".cache"
    preview_dir = cache_dir / args.source.name
    build_dir = preview_dir / "build"
    shutil.rmtree(preview_dir, ignore_errors=True)
    build_dir.mkdir(parents=True)
    # .cache/ 配下の確認用画像や中間ファイルを git の追跡対象から除外する。
    if not (cache_dir / ".gitignore").exists():
        (cache_dir / ".gitignore").write_text("*\n")

    # グラフプログラムを実行し、得られた図を 1 図 1 ページの PDF に組版する。
    figures = run_program(args.source)
    if not figures:
        sys.exit("error: the script made no figure")
    combined_pdf = typeset(figures, build_dir)

    # 図ごとのファイル名 (拡張子を除く) を決める。図が複数ある場合は、図のラベルまたは 1 始まりの連番を付与する。
    names = [args.source.stem]
    if len(figures) > 1:
        names = [
            f"{args.source.stem}-{figure.get_label() or figure_number}"
            for figure_number, figure in enumerate(figures, 1)
        ]

    with pdfium.PdfDocument(combined_pdf) as document:
        # グラフの出来を確かめるための情報として、寸法、確認用画像の場所、配置の警告を表示する。
        for name, page in zip(names, document, strict=True):
            # PDF の寸法はポイント単位 (1/72 インチ) のため、ミリメートルへ換算する。
            width_mm, height_mm = (side / 72 * 25.4 for side in page.get_size())
            print(f"size: {name}: {width_mm:.0f} x {height_mm:.0f} mm")
        for preview_path in write_pngs(document, names, preview_dir, scale=PREVIEW_SCALE):
            print(f"preview: {preview_path}")
        for name, figure in zip(names, figures, strict=True):
            for problem in find_layout_problems(figure):
                print(f"warning: {name}: {problem}", file=sys.stderr)

        # 選ばれた形式のグラフをプログラムと同じディレクトリーへ書き出し、その場所を表示する。
        figure_paths: list[Path] = []
        if "pdf" in args.formats:
            figure_paths += write_pdfs(combined_pdf, names, args.source.parent)
        if "svg" in args.formats:
            figure_paths += write_svgs(combined_pdf, names, args.source.parent)
        if "png" in args.formats:
            figure_paths += write_pngs(document, names, args.source.parent, scale=args.scale)
        for figure_path in figure_paths:
            print(f"figure: {figure_path}")


if __name__ == "__main__":
    main()
