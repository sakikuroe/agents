#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["fonttools==4.69.1", "pikepdf==10.18.5", "pillow==13.0.0", "pypdfium2==5.16.0"]
#
# [tool.uv]
# exclude-newer = "2026-12-22T00:00:00Z"
# ///
"""TikZ の図ソース (.tex) を組版し、`--format` で選んだ形式の図を同じディレクトリーに出力するスクリプト。

図の形式は PDF、SVG、PNG から 1 つ以上を選ぶ。処理の流れは次の 4 段階で構成する。
    1. LaTeX とフォントを含むコンテナを用意する (container/Containerfile)。
    2. コンテナ内で latexmk (LuaLaTeX) を実行し、PDF を生成する。見た目は style/figstyle.sty が定める。
    3. 出来を確かめるための PNG 画像を生成し、配置の乱れがあれば警告を標準エラー出力へ表示する
       (layout_check.py)。どの形式を選んだ場合も必ず行う。
    4. 選ばれた形式の図を、組版した PDF から書き出す。

確認用画像および中間ファイルは、ソースと同じディレクトリー内の .cache/ に保存する。.cache/ は git の
管理対象から自動で除外される。

2 ページ以上ある図では、PDF は 1 つのファイルのままで、SVG、PNG、確認用画像は `binary-search-1` のように
番号の付いたファイルに分かれる。

以前に書き出した図は削除しない。ページを減らした場合や、前回と異なる形式を選んで作り直した場合は、古い
内容の図が残るため、不要であれば利用者が削除する。

実行には podman と uv を使用する。コンテナは初回の実行時に構築し、10 分程度かかる。Containerfile を変更した
場合は次の実行時に自動で更新され、`--rebuild` を付けると最初から作り直される。
"""

import argparse
import io
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pikepdf
import pypdfium2 as pdfium
from fontTools.ttLib import TTFont

# 利用者の環境でスキルの scripts/ 配下に __pycache__ を残さないよう、
# 同ディレクトリーの補助モジュールを読み込む前にバイトコード書き出しを無効化する。
sys.dont_write_bytecode = True
from layout_check import find_layout_problems

# このスキルのルートディレクトリー。scripts/ の 1 つ上の階層に位置する。
SKILL_DIR = Path(__file__).resolve().parent.parent
# LaTeX とフォントを収めたコンテナのイメージ名。
# 利用者が別用途で持つ一般的な名前のイメージを上書きしないよう、接頭辞 skill- を付与している。
IMAGE = "skill-diagrams:latest"
# 確認用画像の倍率。1bp を 2 画素で描画し、小さな文字まで読み取れる大きさにする。
PREVIEW_SCALE = 2


def parse_arguments() -> argparse.Namespace:
    """コマンドライン引数を解析して返す。

    引数が不正な場合、またはヘルプが要求された場合は、argparse が標準エラー出力または標準出力へ
    案内を表示してプロセスを終了する。
    """
    parser = argparse.ArgumentParser(
        description="Build a TikZ figure (.tex) into PDF, SVG, or PNG, and check its layout.",
        epilog=(
            "The figure is written next to the source. Images to check it with and intermediate files\n"
            "go to .cache/ in the same folder.\n\n"
            "examples:\n"
            "  %(prog)s --format pdf path/to/figure.tex\n"
            "  %(prog)s --format svg --format png path/to/figure.tex"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("source", type=Path, help="the figure (a .tex file)")
    parser.add_argument(
        "--format",
        dest="formats",
        action="append",
        choices=["pdf", "svg", "png"],
        required=True,
        help="format of the figure; repeat it to write several (text in an SVG becomes shapes)",
    )
    parser.add_argument(
        "--scale",
        type=float,
        default=2,
        help="scale of the PNG figure; 1 makes 1bp one pixel (default: 2)",
    )
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="rebuild the container from scratch instead of reusing the saved one",
    )
    return parser.parse_args()


def prepare_container(*, rebuild: bool) -> str:
    """組版用のコンテナイメージを用意し、そのイメージ ID を返す。

    `rebuild` が False の場合は既存のキャッシュを再利用し、True の場合はキャッシュを使わず最初から
    構築する。podman が見つからない場合やイメージの構築に失敗した場合は、エラーを標準エラー出力へ
    表示して終了する。
    """
    # コンテナの構築に必要な podman が利用可能であることを確認する。
    if shutil.which("podman") is None:
        sys.exit("error: podman not found; please install it")

    # コンテナイメージを構築し、標準出力の末尾に出力されるイメージ ID を取得する。
    print(
        "Preparing the container (the first run takes several minutes to download)",
        file=sys.stderr,
    )
    command = ["podman", "build", "--quiet", "--tag", IMAGE, str(SKILL_DIR / "container")]
    if rebuild:
        command.append("--no-cache")
    # 構築失敗時は例外送出ではなく自前のエラー文言で終了させるため check=False とする。
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        sys.exit(f"error: failed to build the container\n{result.stderr}")
    return result.stdout.split()[-1]


def run_in_container(
    command: list[str | Path], work_dir: Path, image_id: str
) -> subprocess.CompletedProcess[str]:
    """`command` をコンテナ内で `work_dir` を作業ディレクトリーとして実行し、終了コードと出力を返す。

    コンテナから見えるホスト側のディレクトリーは、読み書きできる `work_dir` と、読み取り専用のスキルの
    ディレクトリーのみで、ネットワークにも接続できない。どちらもホスト側と同じパスで見えるため、`command` には
    ホスト側のパスをそのまま指定できる。コマンドが失敗しても例外は送出しない。
    """
    podman_command = ["podman", "run", "--rm", "--init", "--network=none", f"--workdir={work_dir}"]
    # SELinux が有効な環境 (Fedora など) で、ホスト側のファイルラベルを書き換える `:z` を使わずに
    # マウント先を読み取れるよう、コンテナ側のラベル分離を無効化する。
    podman_command.append("--security-opt=label=disable")
    # style/ を TEXINPUTS に通し、長いエラー・警告行の折り返しを防ぐため max_print_line=1000 を指定する。
    podman_command += [f"--env=TEXINPUTS={SKILL_DIR / 'style'}:", "--env=max_print_line=1000"]
    # work_dir と SKILL_DIR が同一の場合に重複マウントを避けるため、辞書でまとめる。
    for mount_dir, mode in {SKILL_DIR: "ro", work_dir: "rw"}.items():
        podman_command.append(f"--volume={mount_dir}:{mount_dir}:{mode}")
    return subprocess.run(
        [*podman_command, image_id, *command],
        capture_output=True,
        text=True,
        errors="replace",
        check=False,
    )


def compile_pdf(source_path: Path, build_dir: Path, image_id: str) -> Path:
    """`source_path` を latexmk (LuaLaTeX) で組版し、`build_dir` に出力された PDF のパスを返す。

    中間ファイルもすべて `build_dir` へ書き出す。フォントにない文字がある場合は警告を標準エラー出力へ
    表示して処理を継続する。コンテナ起動や組版に失敗した場合はログの末尾を表示して終了する。
    """
    command = ["latexmk", "-lualatex", "-silent", "-interaction=nonstopmode", "-halt-on-error"]
    command += ["-file-line-error", f"-outdir={build_dir}", source_path.name]
    result = run_in_container(command, source_path.parent, image_id)
    # LaTeX 起動前に失敗した場合は .log が生成されないため、latexmk の標準出力・標準エラー出力を使う。
    log_path = build_dir / f"{source_path.stem}.log"
    log_text = (
        log_path.read_text(errors="replace") if log_path.exists() else result.stdout + result.stderr
    )
    if result.returncode:
        sys.exit(f"error: failed to typeset\n{log_text[-2000:]}\n(full log: {log_path})")
    for line in sorted(set(re.findall(r"Missing character: .*", log_text))):
        print(f"warning: {line}", file=sys.stderr)

    return build_dir / f"{source_path.stem}.pdf"


def write_pdf(pdf_path: Path, output_dir: Path) -> Path:
    """`pdf_path` を、表示に使われないデータを除いて小さくした上で `output_dir` へ同じ名前で書き出す。

    戻り値は書き出した PDF のパスである。
    """
    # LuaLaTeX は、1 書体あたり約 60 KB の文字コード対応表 (cmap) もフォントとともに PDF へ埋め込む。
    # CID フォントの表示や検索には使われない表であるため、フォント名の表 (name) とともに取り除く。
    # 貼り込んだ PDF に含まれうる CID 以外のフォントは、表示に cmap を必要とするため変更しない。
    figure_path = output_dir / pdf_path.name
    with pikepdf.open(pdf_path) as document:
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
        document.save(figure_path)
    return figure_path


def write_svgs(
    pdf_path: Path, page_names: list[str], output_dir: Path, image_id: str
) -> list[Path]:
    """`pdf_path` の各ページを `<ページの名前>.svg` として `output_dir` へ書き出し、パスのリストを返す。

    変換はコンテナ内で行うため、`pdf_path` は `output_dir` の中になければならない。変換に失敗した場合は
    エラーを表示して終了する。
    """
    svg_paths = [output_dir / f"{name}.svg" for name in page_names]
    for page_number, svg_path in enumerate(svg_paths, 1):
        # pdftocairo は 1 回の呼び出しで 1 ページのみを SVG へ変換する。
        command = ["pdftocairo", "-svg", "-f", str(page_number), "-l", str(page_number)]
        result = run_in_container([*command, pdf_path, svg_path], output_dir, image_id)
        if result.returncode:
            sys.exit(f"error: failed to write the SVG\n{result.stderr}")
    return svg_paths


def write_pngs(
    document: pdfium.PdfDocument, page_names: list[str], output_dir: Path, *, scale: float
) -> list[Path]:
    """`document` の各ページを `<ページの名前>.png` として `output_dir` へ書き出し、パスのリストを返す。

    `scale` は 1bp (1/72 インチ) あたりの画素数を表す。
    """
    png_paths = [output_dir / f"{name}.png" for name in page_names]
    for page, png_path in zip(document, png_paths, strict=True):
        page.render(scale=scale).to_pil().save(png_path)
    return png_paths


def main() -> None:
    """コマンドライン引数を検証して図を組版し、出力パスを標準出力へ、警告を標準エラー出力へ出力する。

    指定されたソースファイルが存在しない場合、拡張子が .tex でない場合、またはコンテナ構築・
    組版・SVG 変換に失敗した場合は、エラーを標準エラー出力へ表示して非 0 で終了する。
    """
    # コマンドライン引数を解析し、入力ファイルが存在する .tex ファイルであることを確認する。
    args = parse_arguments()
    source_path = args.source.resolve()
    if not source_path.is_file():
        sys.exit(f"error: file not found: {args.source}")
    if source_path.suffix != ".tex":
        sys.exit(f"error: expected a .tex file: {args.source}")
    image_id = prepare_container(rebuild=args.rebuild)

    # 確認用画像と中間ファイルを置くディレクトリーを、前回の内容が残らないよう毎回作り直す。
    # 拡張子だけが異なる同名のソースと混ざらないよう、ディレクトリー名には拡張子も含める。
    cache_dir = source_path.parent / ".cache"
    preview_dir = cache_dir / source_path.name
    build_dir = preview_dir / "build"
    shutil.rmtree(preview_dir, ignore_errors=True)
    build_dir.mkdir(parents=True)
    # .cache/ 配下の確認用画像や中間ファイルを git の追跡対象から除外する。
    if not (cache_dir / ".gitignore").exists():
        (cache_dir / ".gitignore").write_text("*\n")

    pdf_path = compile_pdf(source_path, build_dir, image_id)
    with pdfium.PdfDocument(pdf_path) as document:
        # ページごとのファイル名 (拡張子を除く) を決める。2 ページ以上ある場合は 1 始まりの連番を付与する。
        page_names = [source_path.stem]
        if len(document) > 1:
            page_names = [f"{source_path.stem}-{number}" for number in range(1, len(document) + 1)]

        # 図の出来を確かめるための情報として、寸法、確認用画像の場所、配置の警告を表示する。
        # 寸法は、先頭ページのものをポイント単位 (1/72 インチ) からミリメートルへ換算する。
        width_mm, height_mm = (side / 72 * 25.4 for side in document[0].get_size())
        print(f"size: {width_mm:.0f} x {height_mm:.0f} mm")
        for preview_path in write_pngs(document, page_names, preview_dir, scale=PREVIEW_SCALE):
            print(f"preview: {preview_path}")
        for page_number, page in enumerate(document, 1):
            for problem in find_layout_problems(page):
                print(f"warning: page {page_number}: {problem}", file=sys.stderr)

        # 選ばれた形式の図をソースと同じディレクトリーへ書き出し、その場所を表示する。
        figure_paths: list[Path] = []
        if "pdf" in args.formats:
            figure_paths.append(write_pdf(pdf_path, source_path.parent))
        if "svg" in args.formats:
            figure_paths += write_svgs(pdf_path, page_names, source_path.parent, image_id)
        if "png" in args.formats:
            figure_paths += write_pngs(document, page_names, source_path.parent, scale=args.scale)
        for figure_path in figure_paths:
            print(f"figure: {figure_path}")


if __name__ == "__main__":
    main()
