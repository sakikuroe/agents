#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.uv]
# exclude-newer = "2026-12-18T12:00:00Z"
# ///
"""matplotlib のグラフプログラム (.py) を実行し、`--format` で選んだ形式のグラフを書き出すスクリプト。

グラフの形式は PDF、SVG、PNG から 1 つ以上を選ぶ。処理の流れは次の 3 段階で構成する。
    1. LaTeX、フォント、matplotlib を含むコンテナを用意する (container/Containerfile)。
    2. コンテナ内でグラフプログラムを実行し、選ばれた形式のグラフと確認用 PNG 画像を出力する (render.py)。
       見た目の既定値は style/figstyle/ が適用する。
    3. 文字の重なりやはみ出しなどの配置の乱れを検出し、該当があれば警告を出力する (layout_check.py)。
       どの形式を選んだ場合も必ず行う。

確認用画像および中間ファイルは、プログラムと同じディレクトリー内の .cache/ に保存する。.cache/ は git の
管理対象から自動で除外される。

1 つのプログラムで複数の図を作成すると、`svd-steps-1` のように番号の付いたファイルに分かれる。
`plt.subplots(num="before")` のように名前を付けた図では、番号の代わりにその名前が付く。描画時間の大半は
LaTeX の起動に費やされるため、図が多い場合は 1 つのプログラムにまとめると早く完了する。

以前に書き出したファイルは削除しない。図を減らした場合、名前を変更した場合、前回と異なる形式を選んで
描き直した場合は、古い内容のファイルが残るため、不要であれば利用者が削除する。

実行には podman と uv を使用する。コンテナは初回の実行時に構築し、10 分程度かかる。Containerfile を変更した
場合は次の実行時に自動で更新され、`--rebuild` を付けると最初から作り直される。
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


def parse_arguments() -> argparse.Namespace:
    """コマンドライン引数を解析して返す。

    引数が不正な場合、またはヘルプが要求された場合は、argparse が標準エラー出力または標準出力へ
    案内を表示してプロセスを終了する。
    """
    parser = argparse.ArgumentParser(
        description="Draw a matplotlib chart (.py) into PDF, SVG, or PNG, and check its layout.",
        epilog=(
            "The chart is written next to the program. Images to check it with and intermediate files\n"
            "go to .cache/ in the same folder.\n\n"
            "examples:\n"
            "  %(prog)s --format pdf path/to/chart.py\n"
            "  %(prog)s --format svg --format png path/to/chart.py"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("source", type=Path, help="the program that draws the chart (a .py file)")
    parser.add_argument(
        "--format",
        dest="formats",
        action="append",
        choices=["pdf", "svg", "png"],
        required=True,
        help="format of the chart; repeat it to write several (text in an SVG becomes shapes)",
    )
    parser.add_argument(
        "--scale",
        type=float,
        default=2,
        help="scale of the PNG chart; 1 makes 1/72 inch one pixel (default: 2)",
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
    # 補助モジュールを読み込んだ際に、ソースのディレクトリーへ __pycache__ が生成されないよう
    # バイトコードの書き出しを無効化し、figstyle の探索パスを PYTHONPATH に設定する。
    command += [f"--env=PYTHONPATH={SKILL_DIR / 'style'}", "--env=PYTHONDONTWRITEBYTECODE=1"]
    # source_path.parent と SKILL_DIR が同一の場合に重複マウントを避けるため、辞書でまとめる。
    for mount_dir, mode in {SKILL_DIR: "ro", source_path.parent: "rw"}.items():
        command.append(f"--volume={mount_dir}:{mount_dir}:{mode}")
    command.append(image_id)
    return command


def draw(source_path: Path, image_id: str, formats: list[str], *, scale: float) -> None:
    """コンテナ内で render.py を実行し、グラフを `source_path` と同じディレクトリーへ書き出す。

    render.py の標準出力と標準エラー出力は、端末へそのまま表示する。`formats` には書き出す形式を、
    `scale` には形式が PNG の場合の倍率 (1 で 1bp = 1px) を指定する。コンテナ起動または描画が失敗した
    場合は終了する。
    """
    command = container_command(source_path, image_id)
    command += ["/opt/python/bin/python", str(SKILL_DIR / "scripts" / "render.py")]
    command += [str(source_path), f"--scale={scale}"]
    command += [f"--format={name}" for name in formats]

    # 失敗の原因は podman か render.py が標準エラー出力へ表示済みのため、例外にせず同じ終了コードで終了する。
    result = subprocess.run(command, check=False)
    if result.returncode:
        sys.exit(result.returncode)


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

    image_id = prepare_container(rebuild=args.rebuild)
    draw(source_path, image_id, args.formats, scale=args.scale)


if __name__ == "__main__":
    main()
