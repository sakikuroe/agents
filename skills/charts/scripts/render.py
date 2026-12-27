"""コンテナの中で動く部分。グラフのプログラムを実行し、できた図を PDF に、目で確かめるための画像を PNG に書き出す。

build.py から呼ばれる。標準出力には、できた図を 1 行に 1 つ「名前<タブ>寸法」の形で書き、続けて画像の場所を書く。
グラフのプログラムの print と、警告やエラーは、標準エラーに書く。
"""

import argparse
import contextlib
import functools
import os
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

import figstyle  # noqa: F401  # 読み込むだけで、既定の見た目が変わる
import matplotlib.pyplot as plt
import pypdfium2 as pdfium
from layout_check import find_layout_problems
from matplotlib.backends.backend_pgf import LatexError, LatexManager, _get_preamble
from matplotlib.figure import Figure
from preview import write_previews

SKILL_DIR = Path(__file__).resolve().parent.parent
# エラーの表示から除く場所。スキル自身のコード、ライブラリ、Python 本体の行は、直す手がかりにならない。
HIDDEN = (f"{SKILL_DIR / 'scripts'}/", f"{SKILL_DIR / 'style'}/", "/opt", "/usr", "<")
# 一覧に添える名前の書体。図と同じ書体を、コンテナに入れてある。
HEADING_FONT = Path("/usr/local/share/fonts/tsubura/TsuburaSans-R00-Regular.ttf")


def main() -> None:
    """グラフのプログラムを実行し、できた図を PDF に、確認用の画像を PNG に書き出す。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--scale", type=float)
    parser.add_argument("--svg", action="store_true")
    args = parser.parse_args()

    out_dir = args.folder / "build"
    shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir()

    # 失敗の原因はグラフのプログラムにあるので、どの例外も、直すべき場所が分かる形にして表示する。
    try:
        figures = run_program(args.source)
        if not figures:
            sys.exit("error: the script made no figure")
        book = typeset(figures, out_dir)
        problems = [find_layout_problems(figure) for figure in figures]
    except Exception as error:  # noqa: BLE001
        sys.exit(describe_error(error))

    stems = figure_stems(args.source, figures)
    with pdfium.PdfDocument(book) as document:
        for number, (stem, warnings) in enumerate(zip(stems, problems, strict=True)):
            save_page(document, number, out_dir / stem, svg=args.svg)
            width, height = (side / 72 * 25.4 for side in document[number].get_size())
            print(f"{stem}\t{width:.0f} x {height:.0f} mm")
            for warning in warnings:
                print(f"warning: {stem}: {warning}", file=sys.stderr)
        previews = write_previews(document, stems, args.folder, scale=args.scale, font=HEADING_FONT)
        print(*previews, sep="\n")


def run_program(source: Path) -> list[Figure]:
    """グラフのプログラムを実行し、作られた図を番号の順に返す。図がなければ、空のリストを返す。

    プログラムが同じ場所のほかの .py を読み込めるように、sys.path を書き換える。matplotlib の一部も差し替える。
    プログラムが sys.exit で終わっても、0 か None で終わったなら図を集め、ほかの値ならエラーを表示して終了する。
    """
    sys.path.insert(0, str(source.parent))
    LatexManager.__init__ = start_manager
    with contextlib.redirect_stdout(sys.stderr):
        try:
            runpy.run_path(str(source), run_name="__main__")
        except SystemExit as end:
            # sys.exit(main()) で終わるプログラムもあるので、正常に終わったときは、そのまま図を集める。
            if end.code not in (0, None):
                sys.exit(f"error: the script stopped with sys.exit({end.code!r})")
    return [plt.figure(number) for number in plt.get_fignums()]


def start_manager(self: LatexManager) -> None:
    """文字の寸法を測る LaTeX の準備。

    matplotlib の元の処理から、起動できるかを試すだけの 1 回を省いて速くする。それ以外は、元の処理と同じ。
    """
    self._tmpdir = tempfile.TemporaryDirectory()
    self.tmpdir = self._tmpdir.name
    self.latex = None  # 初めて寸法を測るときに起動される
    self._get_box_metrics = functools.lru_cache(self._get_box_metrics)


def typeset(figures: list[Figure], folder: Path) -> Path:
    """全部の図を、1 図 1 ページの PDF にまとめて folder に書き出し、その場所を返す。

    LaTeX の起動が 1 回で済むので、別々に組むより速い。書体にない文字があれば、警告を表示して続ける。
    LaTeX が失敗したら、エラーを表示して終了する。
    """
    # ページの大きさは、図ごとに変える。\hoffset と \voffset は、TeX が左と上に空ける 1 インチを打ち消す。
    pages = []
    for number, figure in enumerate(figures, 1):
        figure.savefig(folder / f"{number}.pgf")
        width, height = figure.get_size_inches()
        size = rf"\pagewidth={width:f}in \pageheight={height:f}in"
        pages.append(rf"{size} \shipout\vbox{{\hbox{{\input{{{number}.pgf}}}}}}")
    lines = [
        r"\documentclass{article}",
        r"\usepackage{pgf}",
        _get_preamble(),
        r"\hoffset=-1in \voffset=-1in",
        r"\begin{document}",
        *pages,
        r"\end{document}",
    ]
    book = folder / "book.tex"
    book.write_text("\n".join(lines))

    # max_print_line は、長い警告が、ログの途中で折り返されないようにするための指定。
    command = ["lualatex", "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape"]
    result = subprocess.run(
        [*command, book.name],
        cwd=folder,
        env={**os.environ, "max_print_line": "1000"},
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )
    if result.returncode:
        sys.exit(f"error: LaTeX failed\n{find_latex_error(result.stdout)}")
    log = book.with_suffix(".log").read_text(errors="replace")
    for line in sorted(set(re.findall(r"Missing character: .*", log))):
        print(f"warning: {line}", file=sys.stderr)
    return book.with_suffix(".pdf")


def describe_error(error: Exception) -> str:
    """グラフのプログラムで起きた例外を、直すべき場所が分かる説明文にする。"""
    # 文字の寸法を測るところで失敗したときは、組めなかった文字と、LaTeX のエラーを示す。
    # matplotlib は、例外の 1 行目に、「\def%{\%}」に続けてその文字を載せる。
    cause = error.__cause__
    if isinstance(cause, LatexError):
        found = re.search(r"\\def%\{\\%\}(.*)\}$", str(error).splitlines()[0])
        text = found[1] if found else "a text"
        return f"error: LaTeX could not typeset {text}\n{find_latex_error(cause.latex_output)}"

    steps = [
        step
        for step in traceback.extract_tb(error.__traceback__)
        if not step.filename.startswith(HIDDEN)
    ]
    where = "".join(traceback.format_list(steps))
    return f"error: {type(error).__name__}: {error}\n{where}".rstrip()


def find_latex_error(output: str) -> str:
    """LaTeX の長い出力から、最初のエラーの部分だけを取り出す。見つからなければ、最後の 1500 文字を返す。"""
    # エラーは「!」で始まる。その後ろに続く、入力の写し、メモリーの使用量、終了の知らせは除く。
    pattern = r"^! .*?(?=\n\s*(?:\\typeout|\d+ words of node|!  ==>))"
    found = re.search(pattern, output, re.MULTILINE | re.DOTALL)
    return found[0] if found else output[-1500:]


def figure_stems(source: Path, figures: list[Figure]) -> list[str]:
    """図ごとの、拡張子を除いたファイルの名前。

    図が 1 つなら、プログラムと同じ名前にする。2 つ以上なら、図に付けた名前か、1 から数えた番号を後ろに付ける。
    ファイルの名前にできない名前の図や、同じ名前になる図があれば、エラーを表示して終了する。
    """
    if len(figures) == 1:
        return [source.stem]
    stems = []
    for number, figure in enumerate(figures, 1):
        label = figure.get_label()
        # 「/」はフォルダーの区切りになり、改行やタブは、build.py に図の一覧を渡す行の形を崩す。
        if "/" in label or not label.isprintable():
            sys.exit(f"error: the figure name {label!r} cannot be used in a file name")
        stem = f"{source.stem}-{label or number}"
        if stem in stems:
            sys.exit(f"error: two figures would both be saved as {stem}; give them different names")
        stems.append(stem)
    return stems


def save_page(document: pdfium.PdfDocument, number: int, target: Path, *, svg: bool) -> None:
    """document の number 番目 (0 から数える) のページだけの PDF を書き出す。svg が真なら SVG も書き出す。

    target は、拡張子を除いた書き出し先。
    """
    # 名前に「.」が入ることもあるので、with_suffix ではなく、後ろに拡張子を足す。
    pdf = f"{target}.pdf"
    with pdfium.PdfDocument.new() as single:
        single.import_pages(document, [number])
        single.save(pdf)
    if svg:
        subprocess.run(["pdftocairo", "-svg", pdf, f"{target}.svg"], check=True)


if __name__ == "__main__":
    main()
