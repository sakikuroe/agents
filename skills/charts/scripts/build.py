#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = []
#
# [tool.uv]
# exclude-newer = "2026-12-18T12:00:00Z"
# ///
"""matplotlib のグラフ (.py) を描き、同じ場所に PDF を書き出すスクリプト。

処理の流れ:
    1. LaTeX、フォント、matplotlib を入れたコンテナを用意する (container/Containerfile)。
    2. コンテナの中でグラフのプログラムを実行し、できた図と、目で確かめるための画像を書き出す (render.py)。
       見た目は style/figstyle/ が決める。
    3. 文字の重なりやはみ出しを調べ、あれば警告を表示する (layout_check.py)。

確認用の画像と途中のファイルは、プロジェクトの .cache/ に置くので、図の場所には残らない。
"""

import argparse
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
# グラフを描く道具を入れたコンテナの名前。ほかの用途のコンテナと重ならないよう、skill- を付ける。
IMAGE = "skill-charts:latest"


def main() -> None:
    """引数を確かめてグラフを描き、できたファイルの場所を標準出力に、警告を標準エラーに表示する。"""
    args = parse_arguments()
    source = args.source.resolve()
    if not source.is_file():
        sys.exit(f"error: file not found: {args.source}")
    if source.suffix != ".py":
        sys.exit(f"error: expected a .py file: {args.source}")

    image = prepare_container(rebuild=args.rebuild)
    folder = work_folder(source)
    output = draw(source, image, folder, svg=args.svg, scale=args.scale)
    written = copy_figures(output, source, folder / "build", svg=args.svg)
    remove_stale(source, folder / "written.txt", written)


def parse_arguments() -> argparse.Namespace:
    """コマンドラインの引数を読む。誤りがあれば、使い方を表示して終了する。"""
    parser = argparse.ArgumentParser(
        description="Draw a matplotlib chart (.py) into a PDF, and make images to check it by eye.",
        epilog=(
            "The PDF is written next to the program. The images and intermediate files go to .cache/ in\n"
            "the project (the git repository, or the folder of the program when it is not in one).\n\n"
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
        type=positive_number,
        default=2,
        help="scale of the images; 1 makes 1/72 inch one pixel (default: 2)",
    )
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="rebuild the container from scratch instead of reusing the saved one",
    )
    return parser.parse_args()


def positive_number(text: str) -> float:
    """引数の文字列を、0 より大きい有限の数にする。できなければ、argparse が使い方と一緒に表示するエラーを出す。"""
    try:
        number = float(text)
    except ValueError:
        number = math.nan
    if not (math.isfinite(number) and number > 0):
        raise argparse.ArgumentTypeError(f"expected a positive number: {text!r}")
    return number


def project_root(source: Path) -> Path:
    """プログラムのあるプロジェクトの場所。git のリポジトリならその全体で、管理外なら、プログラムのあるフォルダー。"""
    if shutil.which("git"):
        command = ["git", "-C", str(source.parent), "rev-parse", "--show-toplevel"]
        found = subprocess.run(command, capture_output=True, text=True, check=False)
        return Path(found.stdout.removesuffix("\n") or source.parent)
    return source.parent


def work_folder(source: Path) -> Path:
    """確認用の画像と途中のファイルの置き場所を、プロジェクトの .cache/ の中に、プログラムごとに用意する。"""
    root = project_root(source)
    cache = root / ".cache"
    folder = cache / source.relative_to(root)
    folder.mkdir(parents=True, exist_ok=True)
    if not (cache / ".gitignore").exists():
        (cache / ".gitignore").write_text("*\n")  # .cache/ の全体を、git の対象から外す
    return folder


def prepare_container(*, rebuild: bool) -> str:
    """道具を入れたコンテナを用意し、その番号を返す。変更がなければ、前回作ったものを使う。

    podman がないときと、コンテナを作れなかったときは、エラーを表示して終了する。
    """
    if shutil.which("podman") is None:
        sys.exit("error: podman not found; please install it")

    # 前に作ったコンテナがあれば、ふつうはすぐ終わるので、ないときと作り直すときだけ、時間がかかると知らせる。
    exists = subprocess.run(["podman", "image", "exists", IMAGE], check=False).returncode == 0
    note = "" if exists and not rebuild else " (the first run takes several minutes to download)"
    print(f"Preparing the container{note}", file=sys.stderr)

    command = ["podman", "build", "--quiet", "--tag", IMAGE, str(SKILL_DIR / "container")]
    if rebuild:
        command.append("--no-cache")
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode:
        sys.exit(f"error: failed to build the container\n{result.stderr}")
    return result.stdout.split()[-1]


def container_command(source: Path, image: str, out_dir: Path, variables: list[str]) -> list[str]:
    """プログラムのあるフォルダーで、コンテナの中の道具を動かすコマンドを返す。動かすものは、この後ろに足す。

    variables は、コンテナの中に渡す環境変数で、「名前=値」の形で書く。
    """
    # プログラムから「../」でデータを読めるように、プロジェクト全体を見せる。
    # フォルダーはコンテナの中でも同じ場所に置くので、エラーに出る場所がそのまま通じる。
    # 書き込めるのは途中のファイルの置き場所だけで、外への通信もできない。
    command = ["podman", "run", "--rm", "--init", "--network=none", f"--workdir={source.parent}"]
    # SELinux が有効な環境 (Fedora など) でも、見せたフォルダーをコンテナから読めるようにする。
    # マウントの指定に「:z」を付ける方法は、手元のファイルの SELinux のラベルを書き換えるので使わない。
    command.append("--security-opt=label=disable")
    command += [f"--env={variable}" for variable in variables]
    command.append(f"--volume={out_dir}:{out_dir}")
    for folder in {project_root(source), SKILL_DIR}:
        command.append(f"--volume={folder}:{folder}:ro")
    command.append(image)

    # 使う CPU を taskset などで絞って呼ばれたら、コンテナの中も同じ範囲に絞る (自動では伝わらない)。
    every = range(os.cpu_count())
    allowed = os.sched_getaffinity(0) if hasattr(os, "sched_getaffinity") else every
    if len(allowed) < len(every):
        command += ["taskset", "-c", ",".join(map(str, allowed))]
    return command


def draw(source: Path, image: str, folder: Path, *, svg: bool, scale: float) -> str:
    """コンテナの中でグラフを描き、できた図の一覧と、確認用の画像の場所を、render.py が出力した形のまま返す。

    プログラムの警告とエラーは、そのまま表示される。失敗したら終了する。
    """
    # 読み取り専用で見せるスキルのフォルダーに、Python が __pycache__ を書こうとしないようにする。
    variables = [f"PYTHONPATH={SKILL_DIR / 'style'}", "PYTHONDONTWRITEBYTECODE=1"]
    command = container_command(source, image, folder, variables)
    command += ["/opt/python/bin/python", str(SKILL_DIR / "scripts" / "render.py")]
    command += [str(source), str(folder), f"--scale={scale}"]
    if svg:
        command.append("--svg")
    result = subprocess.run(
        command, stdout=subprocess.PIPE, text=True, errors="replace", check=False
    )
    # 125〜127 は、グラフのプログラムではなくコンテナの起動に失敗したことを表す。詳しい理由は、すぐ上に表示されている。
    if result.returncode in (125, 126, 127):
        sys.exit("error: failed to run the container")
    if result.returncode:
        sys.exit(result.returncode)
    return result.stdout


def copy_figures(output: str, source: Path, build_dir: Path, *, svg: bool) -> list[str]:
    """できた図を build_dir からプログラムと同じ場所に写して、その場所を表示し、写したファイルの名前を返す。

    output は render.py の出力。「名前<タブ>寸法」の行が図 1 つを表し、ほかの行 (確認用の画像の場所) は、そのまま表示する。
    """
    written = []
    for line in output.splitlines():
        if "\t" not in line:
            print(line)
            continue
        stem, size = line.split("\t")
        for kind in ("pdf", "svg") if svg else ("pdf",):
            name = f"{stem}.{kind}"
            copied = shutil.copyfile(build_dir / name, source.with_name(name))
            written.append(name)
            print(f"{copied} ({size})" if kind == "pdf" else copied)
    return written


def remove_stale(source: Path, record: Path, written: list[str]) -> None:
    """前回書き出したのに今回は出なかった図を消し、今回書き出した図の名前を record に記録する。

    消すのは記録にある名前だけなので、書き手が自分で置いたファイルは、似た名前でも残る。
    """
    previous = record.read_text().splitlines() if record.exists() else []
    for name in sorted(set(previous) - set(written)):
        old = source.with_name(name)
        if old.is_file():
            old.unlink()
            print(f"removed: {old}")
    record.write_text("".join(f"{name}\n" for name in written))


if __name__ == "__main__":
    main()
