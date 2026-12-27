#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pillow==13.0.0", "pypdfium2==5.16.0"]
#
# [tool.uv]
# exclude-newer = "2026-12-22T00:00:00Z"
# ///
"""TikZ の図 (.tex) を組み、同じ場所に PDF を書き出すスクリプト。

処理の流れ:
    1. LaTeX とフォントを入れたコンテナを用意する (container/Containerfile)。
    2. コンテナの中で latexmk (LuaLaTeX) を動かし、PDF を作る。見た目は style/figstyle.sty が決める。
    3. 目で確かめるための画像を作り、その場所を表示する (preview.py)。
    4. 配置の乱れを PDF から調べ、あれば警告を表示する (layout_check.py)。

確認用の画像と途中のファイルは、プロジェクトの .cache/ に置くので、図の場所には残らない。
"""

import argparse
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pypdfium2 as pdfium

# 使う人の手元で、スキルのフォルダーに __pycache__ を残さないよう、次に読む 2 つは .pyc を書かない
sys.dont_write_bytecode = True
from layout_check import find_layout_problems
from preview import write_previews

SKILL_DIR = Path(__file__).resolve().parent.parent
# LaTeX とフォントを入れたコンテナの名前。ほかの用途のコンテナと重ならないよう、skill- を付ける。
IMAGE = "skill-diagrams:latest"
# 一覧に添える名前の書体。図と同じ書体を、コンテナに入れてある。
HEADING_FONT = Path("/usr/local/share/fonts/tsubura/TsuburaSans-R00-Regular.ttf")


def main() -> None:
    """引数を確かめて図を組み、できたファイルの場所を標準出力に、警告を標準エラーに表示する。"""
    args = parse_arguments()
    source = args.source.resolve()
    if not source.is_file():
        sys.exit(f"error: file not found: {args.source}")
    if source.suffix != ".tex":
        sys.exit(f"error: expected a .tex file: {args.source}")

    folder = work_folder(source)
    image = prepare_container(rebuild=args.rebuild)
    out_dir = folder / "build"
    pdf = source.with_suffix(".pdf")
    shutil.copyfile(compile_pdf(source, image, out_dir), pdf)
    report(pdf, folder, image, scale=args.scale)
    written = [pdf.name]
    if args.svg:
        svgs = write_svgs(pdf, image, out_dir)
        print(*svgs, sep="\n")
        written += [svg.name for svg in svgs]
    remove_stale(source, folder / "written.txt", written)


def parse_arguments() -> argparse.Namespace:
    """コマンドラインの引数を読む。誤りがあれば、使い方を表示して終了する。"""
    parser = argparse.ArgumentParser(
        description="Build a TikZ figure (.tex) into a PDF, and make images to check it by eye.",
        epilog=(
            "The PDF is written next to the figure. The images and intermediate files go to .cache/ in\n"
            "the project (the git repository, or the folder of the figure when it is not in one).\n\n"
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
        type=positive_number,
        default=2,
        help="scale of the images; 1 makes 1bp one pixel (default: 2)",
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
    """図のあるプロジェクトの場所。git のリポジトリならその全体で、管理外なら、図のあるフォルダー。"""
    if shutil.which("git"):
        command = ["git", "-C", str(source.parent), "rev-parse", "--show-toplevel"]
        found = subprocess.run(command, capture_output=True, text=True, check=False)
        return Path(found.stdout.removesuffix("\n") or source.parent)
    return source.parent


def work_folder(source: Path) -> Path:
    """確認用の画像と途中のファイルの置き場所を、プロジェクトの .cache/ の中に、図ごとに用意する。"""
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
    """図のあるフォルダーで、コンテナの中の道具を動かすコマンドを返す。動かすものは、この後ろに足す。

    variables は、コンテナの中に渡す環境変数で、「名前=値」の形で書く。
    """
    # 図から「../」でほかのファイルを読めるように、プロジェクト全体を見せる。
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


def compile_pdf(source: Path, image: str, out_dir: Path) -> Path:
    """図をコンテナの中で組み、PDF の場所を返す。失敗したら、エラーの箇所だけを表示して終了する。

    書体にない文字があれば、警告を表示して続ける。
    """
    # 途中のファイルは、次に組むときに使い回す。ただし、コンテナが変わったら、初めから組み直す。
    stamp = out_dir / "container.txt"
    if out_dir.exists() and not (stamp.exists() and stamp.read_text() == image):
        shutil.rmtree(out_dir)
    out_dir.mkdir(exist_ok=True)
    stamp.write_text(image)

    # max_print_line は、長いエラーや警告が、ログの途中で折り返されないようにするための指定。
    variables = [f"TEXINPUTS={SKILL_DIR / 'style'}:", "max_print_line=1000"]
    command = container_command(source, image, out_dir, variables)
    command += ["latexmk", "-lualatex", "-silent", "-interaction=nonstopmode", "-halt-on-error"]
    command += ["-file-line-error", f"-outdir={out_dir}", source.name]
    result = subprocess.run(command, capture_output=True, text=True, errors="replace", check=False)
    # 125〜127 は、LaTeX ではなくコンテナの起動に失敗したことを表す。
    if result.returncode in (125, 126, 127):
        sys.exit(f"error: failed to run the container\n{result.stderr}")

    # LaTeX が動く前に失敗すると、ログはできない。そのときは、latexmk の出力から原因を探す。
    log_file = out_dir / f"{source.stem}.log"
    log = result.stdout + result.stderr
    if log_file.exists():
        log = log_file.read_text(errors="replace")
    if result.returncode:
        # latexmk は、原稿が変わらなければ前回の失敗をそのまま返す。
        # 原稿の外を直したときのために、次は必ず組み直させる。
        (out_dir / f"{source.stem}.fdb_latexmk").unlink(missing_ok=True)
        sys.exit(f"error: {find_error(log)}\n(full log: {log_file})")
    for line in sorted(set(re.findall(r"Missing character: .*", log))):
        print(f"warning: {line}", file=sys.stderr)
    return out_dir / f"{source.stem}.pdf"


def find_error(log: str) -> str:
    """LaTeX の長いログから、最初のエラーの部分だけを取り出す。見つからなければ、最後の 2000 文字を返す。"""
    # エラーは「!」か「ファイル名:行番号:」で始まる。原因の行の中身が続くので、後ろの 8 行までを含める。
    found = re.search(r"^(?:!|\S+:\d+:) .*(?:\n.*){0,8}", log, re.MULTILINE)
    if found:
        # 「Here is how much」の行から後ろは、メモリーの使用量なので除く。
        return found[0].split("\nHere is how much")[0].rstrip()

    # 位置が決まらず、組み直しが終わらなかったときは、エラーの行がない。
    if "Rerun to get" in log:
        return (
            "the positions keep moving. "
            "Something visible probably points at a \\term that is hidden in that step"
        )
    return log[-2000:]


def page_names(pdf: Path, pages: int) -> list[str]:
    """ページごとの、拡張子を除いたファイルの名前。複数ページなら、PDF の名前に、1 から数えた番号を付ける。"""
    if pages == 1:
        return [pdf.stem]
    return [f"{pdf.stem}-{number}" for number in range(1, pages + 1)]


def report(pdf: Path, folder: Path, image: str, *, scale: float) -> None:
    """できた PDF の寸法、確認用の画像の場所、配置の警告を表示する。画像は folder に書き出す。"""
    with pdfium.PdfDocument(pdf) as document:
        width, height = (side / 72 * 25.4 for side in document[0].get_size())
        print(f"{pdf} ({width:.0f} x {height:.0f} mm)")
        names = page_names(pdf, len(document))
        # 一覧を作るのは複数ページのときだけなので、書体もそのときだけ取り出す。
        font = heading_font(pdf, image, folder / "build") if len(document) > 1 else None
        print(*write_previews(document, names, folder, scale=scale, font=font), sep="\n")

        for number, page in enumerate(document, 1):
            for problem in find_layout_problems(page):
                print(f"warning: page {number}: {problem}", file=sys.stderr)


def heading_font(pdf: Path, image: str, out_dir: Path) -> Path | None:
    """一覧に添える名前の書体を、コンテナから out_dir に取り出し、その場所を返す。取り出せなければ None を返す。"""
    # out_dir は、コンテナが変わると空になるので、書体もそのとき取り出し直される。
    font = out_dir / HEADING_FONT.name
    if not font.exists():
        command = [*container_command(pdf, image, out_dir, []), "cp", str(HEADING_FONT), str(font)]
        if subprocess.run(command, capture_output=True, check=False).returncode:
            return None
    return font


def write_svgs(pdf: Path, image: str, out_dir: Path) -> list[Path]:
    """PDF の各ページを、PDF と同じ場所に SVG で書き出し、その場所を返す。

    SVG はコンテナの中の pdftocairo が作る。失敗したら、エラーを表示して終了する。
    """
    # 図のある場所は、コンテナからは書き込めないので、いったん out_dir に書いてから移す。
    with pdfium.PdfDocument(pdf) as document:
        names = page_names(pdf, len(document))
    # pdftocairo は 1 回に 1 ページだけ SVG にするので、ページの数だけ呼ぶ。引数は PDF と、各ページの書き出し先。
    script = """
        pdf=$1; shift
        page=1
        for svg; do
            pdftocairo -svg -f "$page" -l "$page" "$pdf" "$svg" || exit
            page=$((page + 1))
        done
    """
    drafts = [out_dir / f"{name}.svg" for name in names]
    command = [*container_command(pdf, image, out_dir, []), "sh", "-c", script, "sh", str(pdf)]
    result = subprocess.run(
        [*command, *map(str, drafts)], capture_output=True, text=True, check=False
    )
    if result.returncode:
        sys.exit(f"error: failed to write the SVG\n{result.stderr}")
    return [shutil.move(draft, pdf.with_name(draft.name)) for draft in drafts]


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
