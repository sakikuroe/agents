#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.uv]
# exclude-newer = "2026-12-18T12:00:00Z"
# ///
"""matplotlib のグラフプログラム (.py) を実行し、同じディレクトリーに PDF を出力するスクリプト。

処理の流れは次の 3 段階で構成する。
    1. LaTeX、フォント、matplotlib を含むコンテナを用意する (container/Containerfile)。
    2. コンテナ内でグラフプログラムを実行し、PDF と確認用 PNG 画像を出力する (render.py)。
       見た目の既定値は style/figstyle/ が適用する。
    3. 文字の重なりやはみ出しなどの配置の乱れを検出し、該当があれば警告を出力する (layout_check.py)。

確認用画像および中間ファイルは、プログラムと同じディレクトリー内の .cache/ に保存する。
"""

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

# このスキルのルートディレクトリー。scripts/ の 1 つ上の階層に位置する。
SKILL_DIR = Path(__file__).resolve().parent.parent
# グラフ描画環境を収めたコンテナのイメージ名。
# 利用者が別用途で持つ一般的な名前のイメージを上書きしないよう、接頭辞 skill- を付与している。
IMAGE = "skill-charts:latest"


def main() -> None:
    """コマンドライン引数を検証してグラフを描画し、出力パスを標準出力へ、警告を標準エラー出力へ出力する。

    指定されたソースファイルが存在しない場合、拡張子が .py でない場合、またはコンテナの構築や
    描画に失敗した場合は、エラーメッセージを標準エラー出力へ表示して非 0 の終了コードで終了する。
    """
    # コマンドライン引数を解析し、入力ファイルが存在する .py ファイルであることを確認する。
    args = parse_arguments()
    source_path = args.source.resolve()
    if not source_path.is_file():
        sys.exit(f"error: file not found: {args.source}")
    if source_path.suffix != ".py":
        sys.exit(f"error: expected a .py file: {args.source}")

    # コンテナを用意し、ソース別の作業ディレクトリーを .cache/ 配下に作成する。
    image_id = prepare_container(rebuild=args.rebuild)
    cache_dir = source_path.parent / ".cache"
    work_dir = cache_dir / source_path.name
    work_dir.mkdir(parents=True, exist_ok=True)
    # .cache/ 配下の確認用画像や中間ファイルを git の追跡対象から除外する。
    if not (cache_dir / ".gitignore").exists():
        (cache_dir / ".gitignore").write_text("*\n")

    # コンテナ内で描画を実行し、生成された図をソースと同じディレクトリーへ複製する。
    render_output = draw(source_path, image_id, work_dir, svg=args.svg, scale=args.scale)
    copy_figures(render_output, source_path, work_dir / "build", svg=args.svg)


def parse_arguments() -> argparse.Namespace:
    """コマンドライン引数を解析して返す。

    引数が不正な場合、またはヘルプが要求された場合は、argparse が標準エラー出力または標準出力へ
    案内を表示してプロセスを終了する。
    """
    parser = argparse.ArgumentParser(
        description="Draw a matplotlib chart (.py) into a PDF, and make images to check it by eye.",
        epilog=(
            "The PDF is written next to the program. The images and intermediate files go to .cache/\n"
            "in the same folder.\n\n"
            "examples:\n"
            "  %(prog)s path/to/chart.py\n"
            "  %(prog)s --svg --scale 3 path/to/chart.py"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("source", type=Path, help="the program that draws the chart (a .py file)")
    parser.add_argument(
        "--svg",
        action="store_true",
        help="also write an SVG next to the program (text becomes shapes)",
    )
    parser.add_argument(
        "--scale",
        type=float,
        default=2,
        help="scale of the images; 1 makes 1/72 inch one pixel (default: 2)",
    )
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="rebuild the container from scratch instead of reusing the saved one",
    )
    return parser.parse_args()


def prepare_container(*, rebuild: bool) -> str:
    """描画用のコンテナイメージを用意し、そのイメージ ID を返す。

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


def draw(source_path: Path, image_id: str, work_dir: Path, *, svg: bool, scale: float) -> str:
    """コンテナ内で render.py を実行してグラフを描画し、その標準出力をそのまま返す。

    `source_path` のプログラムが標準エラー出力へ出力した内容と配置チェックの警告は、端末へそのまま
    表示する。`svg` が True の場合は SVG も生成し、`scale` は確認用 PNG の倍率 (1 で 1bp = 1px) を
    指定する。コンテナ起動または描画が失敗した場合は終了する。
    """
    # 読み取り専用でマウントしたスキルディレクトリーへ Python が __pycache__ を生成しようとしないよう
    # バイトコードの書き出しを無効化し、figstyle の探索パスを PYTHONPATH に設定する。
    env_vars = [f"PYTHONPATH={SKILL_DIR / 'style'}", "PYTHONDONTWRITEBYTECODE=1"]
    command = container_command(source_path, image_id, work_dir, env_vars)
    command += ["/opt/python/bin/python", str(SKILL_DIR / "scripts" / "render.py")]
    command += [str(source_path), str(work_dir), f"--scale={scale}"]
    if svg:
        command.append("--svg")

    # 終了コードに応じてコンテナ起動失敗とプログラム失敗を区別して処理するため check=False とする。
    result = subprocess.run(
        command, stdout=subprocess.PIPE, text=True, errors="replace", check=False
    )
    # 125〜127 は podman の仕様上、内部プログラムではなくコンテナ自体の起動失敗を示す終了コード。
    if result.returncode in (125, 126, 127):
        sys.exit("error: failed to run the container")
    if result.returncode:
        sys.exit(result.returncode)
    return result.stdout


def copy_figures(render_output: str, source_path: Path, build_dir: Path, *, svg: bool) -> None:
    """render.py が生成した図を `build_dir` から `source_path` と同じディレクトリーへ複製し、結果を表示する。

    `render_output` の各行のうち、タブを含む `"名前\\t寸法"` 形式の行を図 1 点の情報として
    処理し、対応する PDF (および `svg` が True の場合は SVG) を複製して出力先を標準出力へ表示する。
    タブを含まない行 (確認用 PNG の場所を知らせる行など) はそのまま標準出力へ表示する。
    """
    for line in render_output.splitlines():
        if "\t" not in line:
            print(line)
            continue
        stem, dimensions = line.split("\t")
        for extension in ("pdf", "svg") if svg else ("pdf",):
            filename = f"{stem}.{extension}"
            copied_path = shutil.copyfile(build_dir / filename, source_path.with_name(filename))
            print(f"{copied_path} ({dimensions})" if extension == "pdf" else copied_path)


if __name__ == "__main__":
    main()
