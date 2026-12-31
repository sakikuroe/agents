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
    3. 出来を確かめるための PNG 画像を生成し (preview.py)、配置の乱れがあれば警告を標準エラー出力へ
       表示する (layout_check.py)。どの形式を選んだ場合も必ず行う。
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
from preview import write_previews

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


def container_command(source_path: Path, image_id: str) -> list[str]:
    """コンテナ内で処理を実行するための podman コマンド列の先頭部分を組み立てて返す。

    作業ディレクトリーは `source_path` の親ディレクトリーに設定する。コンテナから見えるホスト側の
    ディレクトリーは、図を書き出すその親ディレクトリーと、読み取り専用のスキルディレクトリーのみとし、
    外部へのネットワーク通信も無効化する。
    実行するコマンドと引数は、戻り値のリストの末尾に連結して使用する。
    """
    # ネットワークを遮断し、エラー表示のパスがホスト側と一致するよう同一パスにマウントする。
    command = [
        "podman",
        "run",
        "--rm",
        "--init",
        "--network=none",
        f"--workdir={source_path.parent}",
    ]
    # SELinux が有効な環境 (Fedora など) で、ホスト側のファイルラベルを書き換える `:z` を使わずに
    # マウント先を読み取れるよう、コンテナ側のラベル分離を無効化する。
    command.append("--security-opt=label=disable")
    # style/ を TEXINPUTS に通し、長いエラー・警告行の折り返しを防ぐため max_print_line=1000 を指定する。
    command += [f"--env=TEXINPUTS={SKILL_DIR / 'style'}:", "--env=max_print_line=1000"]
    # source_path.parent と SKILL_DIR が同一の場合に重複マウントを避けるため、辞書でまとめる。
    for mount_dir, mode in {SKILL_DIR: "ro", source_path.parent: "rw"}.items():
        command.append(f"--volume={mount_dir}:{mount_dir}:{mode}")
    command.append(image_id)
    return command


def compile_pdf(source_path: Path, image_id: str, build_dir: Path) -> Path:
    """`source_path` をコンテナ内の latexmk (LuaLaTeX) で組版し、`build_dir` に出力された PDF のパスを返す。

    `build_dir` は初期化した上で使用し、中間ファイルもすべてそこへ書き出す。フォントにない文字がある場合は
    警告を標準エラー出力へ表示して処理を継続する。コンテナ起動や組版に失敗した場合はログの末尾を
    表示して終了する。
    """
    # 前回の中間ファイルが残らないよう出力ディレクトリーを毎回作り直す。
    # 初回実行時は存在しないため、削除時の不在エラーは無視する。
    shutil.rmtree(build_dir, ignore_errors=True)
    build_dir.mkdir()

    command = container_command(source_path, image_id)
    command += ["latexmk", "-lualatex", "-silent", "-interaction=nonstopmode", "-halt-on-error"]
    command += ["-file-line-error", f"-outdir={build_dir}", source_path.name]
    # 失敗時は LaTeX のログを表示して終了させるため check=False とする。
    result = subprocess.run(command, capture_output=True, text=True, errors="replace", check=False)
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


def report(pdf_path: Path, work_dir: Path) -> list[str]:
    """`pdf_path` の寸法と確認用 PNG の案内を標準出力へ、配置チェックの警告を標準エラー出力へ表示する。

    確認用 PNG は `work_dir` に書き出す。戻り値はページごとの名前 (拡張子を除いたファイル名) のリストであり、
    SVG と PNG の図のファイル名にも使用する。
    """
    with pdfium.PdfDocument(pdf_path) as document:
        # 先頭ページの寸法をポイント単位 (1/72 インチ) からミリメートルへ換算して表示する。
        width_mm, height_mm = (side / 72 * 25.4 for side in document[0].get_size())
        print(f"size: {width_mm:.0f} x {height_mm:.0f} mm")

        # 複数ページの場合は 1 始まりの連番を付与する。
        page_names = [pdf_path.stem]
        if len(document) > 1:
            page_names = [
                f"{pdf_path.stem}-{page_number}" for page_number in range(1, len(document) + 1)
            ]
        print(write_previews(document, page_names, work_dir, scale=PREVIEW_SCALE))

        # 各ページの配置の乱れを検査し、検出された警告をページ番号付きで標準エラー出力へ出力する。
        for page_number, page in enumerate(document, 1):
            for problem in find_layout_problems(page):
                print(f"warning: page {page_number}: {problem}", file=sys.stderr)
    return page_names


def write_figures(
    pdf_path: Path,
    source_path: Path,
    page_names: list[str],
    image_id: str,
    *,
    formats: list[str],
    scale: float,
) -> list[Path]:
    """`pdf_path` を `formats` の各形式で `source_path` と同じディレクトリーへ書き出し、パスのリストを返す。

    PDF は 1 つのファイル、SVG と PNG はページごとに `page_names` の名前を付けたファイルになる。`scale` は
    PNG の 1bp あたりの画素数を表す。SVG への変換に失敗した場合はエラーを表示して終了する。
    """
    figure_paths: list[Path] = []

    if "pdf" in formats:
        figure_paths.append(source_path.with_suffix(".pdf"))
        # LuaLaTeX は、1 書体あたり約 60 KB の文字コード対応表 (cmap) もフォントとともに PDF へ埋め込む。
        # CID フォントの表示や検索には使われない表であるため、フォント名の表 (name) とともに取り除く。
        # 貼り込んだ PDF に含まれうる CID 以外のフォントは、表示に cmap を必要とするため変更しない。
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
            document.save(figure_paths[-1])

    if "svg" in formats:
        svg_paths = [source_path.with_name(f"{name}.svg") for name in page_names]
        # pdftocairo は 1 回の呼び出しで 1 ページのみ SVG 化するため、コンテナ内のシェルループで一括処理する。
        convert_script = """
            pdf=$1; shift
            page=1
            for svg; do
                pdftocairo -svg -f "$page" -l "$page" "$pdf" "$svg" || exit
                page=$((page + 1))
            done
        """
        command = container_command(source_path, image_id)
        command += ["sh", "-c", convert_script, "sh", str(pdf_path), *map(str, svg_paths)]
        # 失敗時に自前のエラー文言で終了させるため check=False とする。
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        if result.returncode:
            sys.exit(f"error: failed to write the SVG\n{result.stderr}")
        figure_paths += svg_paths

    if "png" in formats:
        with pdfium.PdfDocument(pdf_path) as document:
            for page, name in zip(document, page_names, strict=True):
                figure_paths.append(source_path.with_name(f"{name}.png"))
                page.render(scale=scale).to_pil().save(figure_paths[-1])

    return figure_paths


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

    # コンテナを用意し、ソース別の作業ディレクトリーを .cache/ 配下に作成する。
    image_id = prepare_container(rebuild=args.rebuild)
    # 拡張子だけが異なる同名のソースと混ざらないよう、ディレクトリー名には拡張子も含める。
    cache_dir = source_path.parent / ".cache"
    work_dir = cache_dir / source_path.name
    work_dir.mkdir(parents=True, exist_ok=True)
    # .cache/ 配下の確認用画像や中間ファイルを git の追跡対象から除外する。
    if not (cache_dir / ".gitignore").exists():
        (cache_dir / ".gitignore").write_text("*\n")

    # 図を組版し、確認用画像と配置の警告を出力する。
    pdf_path = compile_pdf(source_path, image_id, work_dir / "build")
    page_names = report(pdf_path, work_dir)

    # 選ばれた形式の図をソースと同じディレクトリーへ書き出し、そのパスを表示する。
    for figure_path in write_figures(
        pdf_path, source_path, page_names, image_id, formats=args.formats, scale=args.scale
    ):
        print(f"figure: {figure_path}")


if __name__ == "__main__":
    main()
