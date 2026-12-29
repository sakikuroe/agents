"""コンテナ内でグラフプログラムを実行し、PDF と確認用 PNG 画像を書き出すスクリプト。

グラフ中の文字と数式は LaTeX で組版する。matplotlib は PDF を直接書き出さず、図を LaTeX 用の描画命令の
ファイル (.pgf) として書き出し、それを LuaLaTeX が PDF に変換する。

build.py からコンテナ内で呼び出される。標準出力には、書き出した PDF と SVG、および確認用 PNG 画像の
場所を出力する。グラフプログラム自身の標準出力、配置チェックの警告、およびエラーメッセージはすべて
標準エラー出力へ送る。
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

import figstyle  # noqa: F401  # 読み込むだけで matplotlib の既定デザインを適用する
import matplotlib.pyplot as plt
import pypdfium2 as pdfium
from layout_check import find_layout_problems
from matplotlib.backends.backend_pgf import LatexError, LatexManager, _get_preamble
from matplotlib.figure import Figure
from preview import write_previews

# このスキルのルートディレクトリー。scripts/ の 1 つ上の階層に位置する。
SKILL_DIR = Path(__file__).resolve().parent.parent
# トレースバック表示から除外するファイルパスの接頭辞。
# スキル内部コード、コンテナ内の Python 環境 (/opt)、システム領域 (/usr)、仮想ファイル名 ("<") を
# 除き、利用者が修正すべき箇所のみを表示する。
HIDDEN_TRACEBACK_PREFIXES = (
    f"{SKILL_DIR / 'scripts'}/",
    f"{SKILL_DIR / 'style'}/",
    "/opt",
    "/usr",
    "<",
)
# 一覧シートの見出しに使用するフォントのパス。Containerfile で図の本文と同じ書体を配置している。
HEADING_FONT = Path("/usr/local/share/fonts/tsubura/TsuburaSans-R00-Regular.ttf")


def main() -> None:
    """引数を解析し、グラフの実行・組版・配置検査・PDF/SVG/PNG の書き出しを行う。

    図が 1 つも生成されなかった場合や、プログラム実行・LaTeX 組版で例外が発生した場合は、
    利用者が原因を特定できるメッセージを表示して非 0 で終了する。
    """
    # build.py から渡された引数を解析する。
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--scale", type=float)
    parser.add_argument("--svg", action="store_true")
    args = parser.parse_args()

    # 確認用 PNG と中間ファイルを置く作業ディレクトリーを、ソース別に .cache/ 配下へ作成する。
    # 拡張子だけが異なる同名のソースと混ざらないよう、ディレクトリー名には拡張子も含める。
    cache_dir = args.source.parent / ".cache"
    work_dir = cache_dir / args.source.name
    work_dir.mkdir(parents=True, exist_ok=True)
    # .cache/ 配下の確認用画像や中間ファイルを git の追跡対象から除外する。
    if not (cache_dir / ".gitignore").exists():
        (cache_dir / ".gitignore").write_text("*\n")

    # グラフプログラムの実行、PDF への一括組版、および配置検査を順に行う。
    # ここで発生する例外は利用者のプログラムに起因するため、すべて捕捉して整形表示する。
    try:
        figures = run_program(args.source)
        if not figures:
            sys.exit("error: the script made no figure")
        combined_pdf = typeset(figures, work_dir / "build")
        figure_problems = [find_layout_problems(figure) for figure in figures]
    except Exception as error:  # noqa: BLE001
        sys.exit(describe_error(error))

    # 図が複数ある場合はソース名の末尾に図のラベルまたは 1 始まりの連番を付与する。
    figure_stems = [args.source.stem]
    if len(figures) > 1:
        figure_stems = [
            f"{args.source.stem}-{figure.get_label() or figure_number}"
            for figure_number, figure in enumerate(figures, 1)
        ]

    # まとめた PDF を 1 図 1 ファイルに分割してプログラムと同じディレクトリーへ書き出し、場所・寸法・警告を
    # 出力する。最後に確認用 PNG を生成する。
    with pdfium.PdfDocument(combined_pdf) as document:
        for page_index, (stem, warnings) in enumerate(
            zip(figure_stems, figure_problems, strict=True)
        ):
            # 図のラベルに "." が含まれる場合でも拡張子が欠けないよう with_suffix は使わない。
            pdf_path = args.source.with_name(f"{stem}.pdf")
            with pdfium.PdfDocument.new() as single_pdf:
                single_pdf.import_pages(document, [page_index])
                single_pdf.save(pdf_path)

            # PDF の寸法はポイント単位 (1/72 インチ) のため、25.4 / 72 を掛けてミリメートルへ換算する。
            width_mm, height_mm = (side / 72 * 25.4 for side in document[page_index].get_size())
            print(f"{pdf_path} ({width_mm:.0f} x {height_mm:.0f} mm)")
            if args.svg:
                svg_path = args.source.with_name(f"{stem}.svg")
                subprocess.run(["pdftocairo", "-svg", pdf_path, svg_path], check=True)
                print(svg_path)
            for warning in warnings:
                print(f"warning: {stem}: {warning}", file=sys.stderr)
        print(
            *write_previews(document, figure_stems, work_dir, scale=args.scale, font=HEADING_FONT),
            sep="\n",
        )


def run_program(source_path: Path) -> list[Figure]:
    """`source_path` のグラフプログラムを実行し、生成された Figure を番号順のリストで返す。

    図が 1 つも作成されなかった場合は空リストを返す。副作用として、同一ディレクトリーの補助モジュールを
    読み込めるよう `sys.path` の先頭に `source_path.parent` を追加し、高速化のため
    `LatexManager.__init__` を `start_manager` に差し替え、プログラムの標準出力を標準エラー出力へ
    切り替える。プログラムが `sys.exit(0)` または `sys.exit()` で終了した場合は正常終了とみなして
    図を回収し、それ以外の終了コードの場合はエラーを表示して終了する。
    """
    sys.path.insert(0, str(source_path.parent))
    LatexManager.__init__ = start_manager
    with contextlib.redirect_stdout(sys.stderr):
        try:
            runpy.run_path(str(source_path), run_name="__main__")
        except SystemExit as exit_exc:
            # `sys.exit(main())` で終了する一般的なスクリプトでは 0 または None を正常終了とみなす。
            if exit_exc.code not in (0, None):
                sys.exit(f"error: the script stopped with sys.exit({exit_exc.code!r})")
    return [plt.figure(figure_number) for figure_number in plt.get_fignums()]


def start_manager(self: LatexManager) -> None:
    """matplotlib の文字寸法計測用 `LatexManager` を初期化する代替メソッド。

    matplotlib 標準の `__init__` から LuaLaTeX の起動確認のみを行う初回呼び出しを省いて高速化する。
    一時ディレクトリーの作成とメトリクス取得のキャッシュ設定は標準実装と同一である。
    """
    self._tmpdir = tempfile.TemporaryDirectory()
    self.tmpdir = self._tmpdir.name
    # LuaLaTeX プロセスは初めて文字の寸法を計測する時点で遅延起動させる。
    self.latex = None
    self._get_box_metrics = functools.lru_cache(self._get_box_metrics)


def typeset(figures: list[Figure], build_dir: Path) -> Path:
    """`figures` の全図を 1 図 1 ページの単一 PDF にまとめて `build_dir` へ出力し、そのパスを返す。

    各図を .pgf として書き出し、それらを読み込む 1 本の TeX ソースを LuaLaTeX で PDF に変換する。
    中間ファイルはすべて `build_dir` を初期化した上でそこへ書き出す。LaTeX の起動を 1 回に集約して
    処理時間を短縮する。フォントに存在しない文字が検出された場合は警告を標準エラー出力へ表示して
    処理を継続する。LuaLaTeX の組版が失敗した場合は、抽出したエラー内容とログの場所を表示して終了する。
    """
    # 前回の中間ファイルが残らないよう出力ディレクトリーを毎回作り直す。
    # 初回実行時は存在しないため、削除時の不在エラーは無視する。
    shutil.rmtree(build_dir, ignore_errors=True)
    build_dir.mkdir()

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
    # 組版失敗時は自前のエラー抽出で終了させるため check=False とする。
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
        sys.exit(f"error: LaTeX failed\n{find_latex_error(result.stdout)}\n(full log: {log_path})")

    # ログから欠落文字の警告を重複除去して抽出し、標準エラー出力へ通知する。
    log_text = log_path.read_text(errors="replace")
    for line in sorted(set(re.findall(r"Missing character: .*", log_text))):
        print(f"warning: {line}", file=sys.stderr)
    return tex_path.with_suffix(".pdf")


def describe_error(error: Exception) -> str:
    """グラフプログラムの実行中または組版中に発生した例外を、原因箇所を示す説明文へ整形して返す。

    LaTeX の文字寸法計測で失敗した場合は組版できなかった文字列と LaTeX のエラー内容を返し、
    それ以外の例外ではスキル内部とライブラリーのフレームを除いたトレースバックを添える。
    """
    # 文字寸法計測時の LatexError は、matplotlib が例外 1 行目の `\def%{\%}` の直後に
    # 対象文字列を埋め込む仕様を利用して、組版に失敗した文字列を取り出す。
    cause = error.__cause__
    if isinstance(cause, LatexError):
        match = re.search(r"\\def%\{\\%\}(.*)\}$", str(error).splitlines()[0])
        failed_text = match[1] if match else "a text"
        return (
            f"error: LaTeX could not typeset {failed_text}\n{find_latex_error(cause.latex_output)}"
        )

    # スキルやライブラリーのフレームを除き、利用者のコードに該当する行のみを連結する。
    user_frames = [
        frame
        for frame in traceback.extract_tb(error.__traceback__)
        if not frame.filename.startswith(HIDDEN_TRACEBACK_PREFIXES)
    ]
    return f"error: {type(error).__name__}: {error}\n{''.join(traceback.format_list(user_frames))}".rstrip()


def find_latex_error(output: str) -> str:
    """LaTeX の標準出力から最初のエラー箇所を抽出して返す。

    該当箇所が見つからない場合は、出力末尾の最大 1500 文字をそのまま返す。
    """
    # 行頭の `! ` から始まり、次の `\typeout`、ノードメモリー使用量行、または致命的終了行の直前までを
    # 最短一致で取得する。
    match = re.search(
        r"^! .*?(?=\n\s*(?:\\typeout|\d+ words of node|!  ==>))",
        output,
        re.MULTILINE | re.DOTALL,
    )
    return match[0] if match else output[-1500:]


if __name__ == "__main__":
    main()
