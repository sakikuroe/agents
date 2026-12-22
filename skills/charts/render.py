"""コンテナの中で動く部分。グラフのプログラムを実行し、できた図を PDF に、目で確かめるための画像を PNG に書き出す。"""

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

import matplotlib.pyplot as plt
import pymupdf
from matplotlib.backends.backend_pgf import LatexError, LatexManager, _get_preamble

import figstyle  # 読み込むだけで、既定の見た目が変わる
from layout_check import find_layout_problems
from preview import write_previews


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--scale", type=float)
    parser.add_argument("--svg", action="store_true")
    args = parser.parse_args()

    out_dir = args.folder / "build"
    shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir()
    sys.path.insert(0, str(args.source.parent))  # 同じ場所に置いた、ほかの .py も読み込めるようにする
    LatexManager.__init__ = start_manager
    plt.show = lambda *_, **__: None
    try:
        with contextlib.redirect_stdout(sys.stderr):  # 標準出力は、できた図の一覧を build.py へ渡すのに使う
            runpy.run_path(str(args.source), run_name="__main__")
        figures = [plt.figure(number) for number in plt.get_fignums()]
        if not figures:
            sys.exit("error: the script made no figure")
        book = typeset(figures, out_dir)
        for figure in figures:
            figure.warnings = find_layout_problems(figure)
    except Exception as error:
        if isinstance(error.__cause__, LatexError):  # 文字の寸法を測るところで失敗した
            text = re.search(r"\\def%\{\\%\}(.*)\}$", str(error).splitlines()[0])
            sys.exit(f"error: LaTeX could not typeset {text[1] if text else 'a text'}\n{explain(error.__cause__.latex_output)}")
        own = {__file__, figstyle.__file__}  # グラフのプログラムの中の場所だけを見せる
        steps = [step for step in traceback.extract_tb(error.__traceback__)
                 if step.filename not in own and not step.filename.startswith(("/opt", "/usr", "<"))]
        where = "".join(traceback.format_list(steps))
        sys.exit(f"error: {type(error).__name__}: {error}\n{where}".rstrip())

    with pymupdf.open(book) as document:
        # 図が 2 つ以上あれば、付けた名前か番号で呼び分ける
        stems = [args.source.stem + (f"-{figure.get_label() or number}" if len(figures) > 1 else "")
                 for number, figure in enumerate(figures, 1)]
        for page, figure, stem in zip(document, figures, stems):
            with pymupdf.open() as single:
                single.insert_pdf(document, from_page=page.number, to_page=page.number)
                single.save(out_dir / f"{stem}.pdf", garbage=3, deflate=True)
            if args.svg:
                (out_dir / f"{stem}.svg").write_text(page.get_svg_image())
            width, height = (side / 72 * 25.4 for side in page.rect.br)
            print(f"{stem}\t{width:.0f} x {height:.0f} mm")
            for problem in figure.warnings:
                print(f"warning: {stem}: {problem}", file=sys.stderr)
        print(*write_previews(document, stems, args.folder, scale=args.scale), sep="\n")


def start_manager(self: LatexManager) -> None:
    """文字の寸法を測る LaTeX の準備。matplotlib の元の処理から、起動できるかを試すだけの 1 回を省いて速くする。"""
    self._tmpdir = tempfile.TemporaryDirectory()
    self.tmpdir = self._tmpdir.name
    self.latex = None  # 初めて寸法を測るときに起動される
    self._get_box_metrics = functools.lru_cache(self._get_box_metrics)


def typeset(figures: list, folder: Path) -> Path:
    """全部の図を、1 図 1 ページの PDF にまとめる。LaTeX の起動が 1 回で済むので、別々に組むより速い。"""
    pages = []
    for number, figure in enumerate(figures, 1):
        figure.savefig(folder / f"{number}.pgf")
        width, height = figure.get_size_inches()
        pages.append(rf"\pagewidth={width:f}in \pageheight={height:f}in \shipout\vbox{{\hbox{{\input{{{number}.pgf}}}}}}")
    book = folder / "book.tex"
    book.write_text("\n".join([
        r"\documentclass{article}", r"\usepackage{pgf}", _get_preamble(), r"\hoffset=-1in \voffset=-1in",
        r"\begin{document}", *pages, r"\end{document}"]))
    command = ["lualatex", "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape", book.name]
    environment = {**os.environ, "max_print_line": "1000"}  # 長い警告が、ログの途中で折り返されないようにする
    result = subprocess.run(command, cwd=folder, env=environment, capture_output=True, text=True, errors="replace")
    if result.returncode:
        sys.exit(f"error: LaTeX failed\n{explain(result.stdout)}")
    for line in sorted(set(re.findall(r"Missing character: .*", book.with_suffix(".log").read_text(errors="replace")))):
        print(f"warning: {line}", file=sys.stderr)
    return book.with_suffix(".pdf")


def explain(output: str) -> str:
    """LaTeX の長い出力から、原因の部分だけを取り出す。"""
    found = re.search(r"^! .*?(?=\n\s*(?:\\typeout|\d+ words of node|!  ==>))", output, re.M | re.S)
    return found[0] if found else output[-1500:]


if __name__ == "__main__":
    main()
