#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pillow==13.0.0", "pypdfium2==5.16.0"]
#
# [tool.uv]
# exclude-newer = "2026-12-22T00:00:00Z"
# ///
"""TikZ の図ソース (.tex) を組版し、同じディレクトリーに PDF を出力するスクリプト。

処理の流れは次の 4 段階で構成する。
    1. LaTeX とフォントを含むコンテナを用意する (container/Containerfile)。
    2. コンテナ内で latexmk (LuaLaTeX) を実行し、PDF を生成する。見た目は style/figstyle.sty が定める。
    3. 目視確認用の PNG 画像を生成し、そのパスを標準出力へ表示する (preview.py)。
    4. PDF の描画結果から配置の乱れを検出し、該当があれば警告を標準エラー出力へ表示する (layout_check.py)。

確認用画像および中間ファイルは、ソースと同じディレクトリー内の .cache/ に保存する。
"""

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pypdfium2 as pdfium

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
# 一覧シートの見出しに使用するフォントのコンテナ内パス。Containerfile で図の本文と同じ書体を配置している。
HEADING_FONT = Path("/usr/local/share/fonts/tsubura/TsuburaSans-R00-Regular.ttf")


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
    cache_dir = source_path.parent / ".cache"
    work_dir = cache_dir / source_path.name
    work_dir.mkdir(parents=True, exist_ok=True)
    # .cache/ 配下の確認用画像や中間ファイルを git の追跡対象から除外する。
    if not (cache_dir / ".gitignore").exists():
        (cache_dir / ".gitignore").write_text("*\n")

    # PDF を組版してソースと同じディレクトリーへ複製し、確認用画像・配置警告・SVG を出力する。
    build_dir = work_dir / "build"
    pdf_path = source_path.with_suffix(".pdf")
    shutil.copyfile(compile_pdf(source_path, image_id, build_dir), pdf_path)
    page_names = report(pdf_path, work_dir, image_id, scale=args.scale)
    if args.svg:
        print(*write_svgs(pdf_path, page_names, image_id, build_dir), sep="\n")


def parse_arguments() -> argparse.Namespace:
    """コマンドライン引数を解析して返す。

    引数が不正な場合、またはヘルプが要求された場合は、argparse が標準エラー出力または標準出力へ
    案内を表示してプロセスを終了する。
    """
    parser = argparse.ArgumentParser(
        description="Build a TikZ figure (.tex) into a PDF, and make images to check it by eye.",
        epilog=(
            "The PDF is written next to the figure. The images and intermediate files go to .cache/\n"
            "in the same folder.\n\n"
            "examples:\n"
            "  %(prog)s path/to/figure.tex\n"
            "  %(prog)s --svg --scale 3 path/to/figure.tex"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("source", type=Path, help="the figure (a .tex file)")
    parser.add_argument(
        "--svg",
        action="store_true",
        help="also write an SVG next to the figure (text becomes shapes)",
    )
    parser.add_argument(
        "--scale",
        type=float,
        default=2,
        help="scale of the images; 1 makes 1bp one pixel (default: 2)",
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


def container_command(
    source_path: Path, image_id: str, out_dir: Path, env_vars: list[str]
) -> list[str]:
    """コンテナ内で処理を実行するための podman コマンド列の先頭部分を組み立てて返す。

    作業ディレクトリーは `source_path` の親ディレクトリーに設定し、その親ディレクトリーとスキル
    ディレクトリーのみを読み取り専用でマウントする。書き込みは `out_dir` のみに制限し、外部への
    ネットワーク通信も無効化する。`env_vars` には `"NAME=VALUE"` 形式の環境変数指定を渡す。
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
    command += [f"--env={env_var}" for env_var in env_vars]
    command.append(f"--volume={out_dir}:{out_dir}")
    # source_path.parent と SKILL_DIR が同一の場合に重複マウントを避けるため集合でまとめる。
    for mount_dir in {source_path.parent, SKILL_DIR}:
        command.append(f"--volume={mount_dir}:{mount_dir}:ro")
    command.append(image_id)
    return command


def compile_pdf(source_path: Path, image_id: str, out_dir: Path) -> Path:
    """`source_path` をコンテナ内の latexmk (LuaLaTeX) で組版し、生成された PDF のパスを返す。

    中間ファイルはすべて `out_dir` を初期化した上でそこへ書き出す。フォントにない文字がある場合は
    警告を標準エラー出力へ表示して処理を継続する。コンテナ起動や組版に失敗した場合はエラー内容を
    表示して終了する。
    """
    # 前回の中間ファイルが残らないよう出力ディレクトリーを毎回作り直す。
    # 初回実行時は存在しないため、削除時の不在エラーは無視する。
    shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir()

    # style/ を TEXINPUTS に通し、長いエラー・警告行の折り返しを防ぐため max_print_line=1000 を指定する。
    env_vars = [f"TEXINPUTS={SKILL_DIR / 'style'}:", "max_print_line=1000"]
    command = container_command(source_path, image_id, out_dir, env_vars)
    command += ["latexmk", "-lualatex", "-silent", "-interaction=nonstopmode", "-halt-on-error"]
    command += ["-file-line-error", f"-outdir={out_dir}", source_path.name]
    # 終了コードに応じてコンテナ起動失敗と LaTeX エラーを切り分けるため check=False とする。
    result = subprocess.run(command, capture_output=True, text=True, errors="replace", check=False)
    # 125〜127 は podman の仕様上、LaTeX ではなくコンテナ自体の起動失敗を示す終了コード。
    if result.returncode in (125, 126, 127):
        sys.exit(f"error: failed to run the container\n{result.stderr}")

    # LaTeX 起動前に失敗した場合は .log が生成されないため、latexmk の標準出力・標準エラー出力を使う。
    log_path = out_dir / f"{source_path.stem}.log"
    log_text = (
        log_path.read_text(errors="replace") if log_path.exists() else result.stdout + result.stderr
    )
    if result.returncode:
        sys.exit(f"error: {find_error(log_text)}\n(full log: {log_path})")
    for line in sorted(set(re.findall(r"Missing character: .*", log_text))):
        print(f"warning: {line}", file=sys.stderr)
    return out_dir / f"{source_path.stem}.pdf"


def find_error(log_text: str) -> str:
    """LaTeX のログ全文 `log_text` から最初のエラー箇所を抽出して返す。

    該当箇所が見つからない場合は、位置収束失敗の案内またはログ末尾の最大 2000 文字を返す。
    """
    # 行頭の `! ` または `ファイル名:行番号: ` から始まるエラー行と、直後の原因コンテキスト最大 8 行を抽出する。
    match = re.search(r"^(?:!|\S+:\d+:) .*(?:\n.*){0,8}", log_text, re.MULTILINE)
    if match:
        # 抽出範囲に LaTeX のメモリー統計行が紛れ込んだ場合はそれ以降を切り捨てる。
        return match[0].split("\nHere is how much")[0].rstrip()

    # 相互参照の位置が収束せず latexmk が上限回数で停止した場合はエラー行が出ないため専用案内を返す。
    if "Rerun to get" in log_text:
        return (
            "the positions keep moving. "
            "Something visible probably points at a \\term that is hidden in that step"
        )
    return log_text[-2000:]


def report(pdf_path: Path, work_dir: Path, image_id: str, *, scale: float) -> list[str]:
    """`pdf_path` の寸法と確認用 PNG の案内を標準出力へ、配置チェックの警告を標準エラー出力へ表示する。

    確認用 PNG は `work_dir` に書き出す。戻り値はページごとの名前 (拡張子を除いたファイル名) のリストであり、
    確認用 PNG および SVG のファイル名決定に使用する。
    """
    with pdfium.PdfDocument(pdf_path) as document:
        # 先頭ページの寸法をポイント単位 (1/72 インチ) からミリメートルへ換算して表示する。
        width_mm, height_mm = (side / 72 * 25.4 for side in document[0].get_size())
        print(f"{pdf_path} ({width_mm:.0f} x {height_mm:.0f} mm)")

        # 複数ページの場合は 1 始まりの連番を付与し、一覧見出し用フォントをコンテナから取り出して PNG を作る。
        page_names = [pdf_path.stem]
        if len(document) > 1:
            page_names = [
                f"{pdf_path.stem}-{page_number}" for page_number in range(1, len(document) + 1)
            ]
        font_path = work_dir / "build" / HEADING_FONT.name
        subprocess.run(
            [
                *container_command(pdf_path, image_id, font_path.parent, []),
                "cp",
                str(HEADING_FONT),
                str(font_path),
            ],
            check=True,
        )
        print(
            *write_previews(document, page_names, work_dir, scale=scale, font=font_path), sep="\n"
        )

        # 各ページの配置の乱れを検査し、検出された警告をページ番号付きで標準エラー出力へ出力する。
        for page_number, page in enumerate(document, 1):
            for problem in find_layout_problems(page):
                print(f"warning: page {page_number}: {problem}", file=sys.stderr)
    return page_names


def write_svgs(pdf_path: Path, page_names: list[str], image_id: str, out_dir: Path) -> list[Path]:
    """`pdf_path` の各ページを `<name>.svg` として `pdf_path` と同じディレクトリーへ書き出し、パスのリストを返す。

    変換にはコンテナ内の `pdftocairo` を使用する。変換に失敗した場合はエラーを表示して終了する。
    """
    # pdftocairo は 1 回の呼び出しで 1 ページのみ SVG 化するため、コンテナ内のシェルループで一括処理する。
    convert_script = """
        pdf=$1; shift
        page=1
        for svg; do
            pdftocairo -svg -f "$page" -l "$page" "$pdf" "$svg" || exit
            page=$((page + 1))
        done
    """
    # ソースのディレクトリーはコンテナから読み取り専用のため、いったん out_dir へ出力してから移動する。
    staged_paths = [out_dir / f"{name}.svg" for name in page_names]
    command = [
        *container_command(pdf_path, image_id, out_dir, []),
        "sh",
        "-c",
        convert_script,
        "sh",
        str(pdf_path),
    ]
    # 失敗時に自前のエラー文言で終了させるため check=False とする。
    result = subprocess.run(
        [*command, *map(str, staged_paths)], capture_output=True, text=True, check=False
    )
    if result.returncode:
        sys.exit(f"error: failed to write the SVG\n{result.stderr}")
    return [
        shutil.move(staged_path, pdf_path.with_name(staged_path.name))
        for staged_path in staged_paths
    ]


if __name__ == "__main__":
    main()
