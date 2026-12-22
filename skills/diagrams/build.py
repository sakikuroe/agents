#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pymupdf==2.3"]
#
# [tool.uv]
# exclude-newer = "2026-12-18T12:00:00Z"
# ///
"""TikZ の図 (.tex) を組み、同じ場所に PDF を書き出すスクリプト。

処理の流れ:
    1. LaTeX とフォントを入れたコンテナを用意する (Containerfile)。
    2. コンテナの中で latexmk (LuaLaTeX) を動かし、PDF を作る。figstyle.sty はこのスクリプトと同じ場所から読み込まれる。
    3. 配置の乱れを PDF から調べ、あれば警告を表示する (layout_check.py)。
    4. 目で確かめるための画像を作り、その場所を表示する (preview.py)。

確認用の画像と途中のファイルは、プロジェクトの .cache/ に置くので、図の場所には残らない。
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pymupdf

from layout_check import find_layout_problems
from preview import write_previews

SKILL_DIR = Path(__file__).resolve().parent
# LaTeX とフォントを入れたコンテナの名前。
IMAGE = "diagrams:latest"


def project_root(source: Path) -> Path:
    """図のあるプロジェクトの場所。git のリポジトリならその全体で、管理外なら、図のあるフォルダー。"""
    if shutil.which("git"):
        found = subprocess.run(["git", "-C", str(source.parent), "rev-parse", "--show-toplevel"], capture_output=True, text=True)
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
    """LaTeX とフォントを入れたコンテナを用意し、その番号を返す。変更がなければ、前回作ったものを使う。"""
    if shutil.which("podman") is None:
        sys.exit("error: podman not found; please install it")
    print("Preparing the container (the first run takes several minutes to download)", file=sys.stderr)
    build = ["podman", "build", "--quiet", "--tag", IMAGE, str(SKILL_DIR)]
    if rebuild:
        build.append("--no-cache")
    result = subprocess.run(build, capture_output=True, text=True)
    if result.returncode:
        sys.exit(f"error: failed to build the container\n{result.stderr}")
    return result.stdout.split()[-1]


def compile_pdf(source: Path, image: str, out_dir: Path) -> Path:
    """図をコンテナの中で組み、PDF の場所を返す。失敗したら、エラーの箇所だけを表示して終わる。"""
    # 途中のファイルは、次に組むときに使い回す。ただし、コンテナが変わったら、初めから組み直す。
    stamp = out_dir / "container.txt"
    if out_dir.exists() and not (stamp.exists() and stamp.read_text() == image):
        shutil.rmtree(out_dir)
    out_dir.mkdir(exist_ok=True)
    stamp.write_text(image)

    # 図から「../」で画像を読めるように、プロジェクト全体を見せる。フォルダーはコンテナの中でも同じ場所に置くので、エラーに出る場所がそのまま通じる。
    # 書き込めるのは途中のファイルの置き場所だけで、外への通信もできない。
    run = ["podman", "run", "--rm", "--init", "--network=none", f"--workdir={source.parent}",
           f"--env=TEXINPUTS={SKILL_DIR}:", "--env=max_print_line=1000", f"--volume={out_dir}:{out_dir}"]
    run += [f"--volume={folder}:{folder}:ro" for folder in {project_root(source), SKILL_DIR}]
    # 使う CPU を taskset などで絞って呼ばれたら、コンテナの中も同じ範囲に絞る (自動では伝わらない)
    allowed = os.sched_getaffinity(0) if hasattr(os, "sched_getaffinity") else range(os.cpu_count())
    limit = ["taskset", "-c", ",".join(map(str, allowed))] if len(allowed) < os.cpu_count() else []
    run += [image, *limit, "latexmk", "-lualatex", "-silent", "-interaction=nonstopmode", "-halt-on-error", "-file-line-error",
            f"-outdir={out_dir}", source.name]
    result = subprocess.run(run, capture_output=True, text=True, errors="replace")
    # 125〜127 は、LaTeX ではなくコンテナの起動に失敗したことを表す
    if result.returncode in (125, 126, 127):
        sys.exit(f"error: failed to run the container\n{result.stderr}")
    log_file = out_dir / f"{source.stem}.log"
    log = log_file.read_text(errors="replace") if log_file.exists() else result.stdout + result.stderr
    if result.returncode:
        # latexmk は、原稿が変わらなければ前回の失敗をそのまま返す。原稿の外を直したときのために、次は必ず組み直させる。
        (out_dir / f"{source.stem}.fdb_latexmk").unlink(missing_ok=True)
        found = re.search(r"^(?:!|\S+:\d+:) .*(?:\n.*){0,8}", log, re.M)
        message = found[0].split("\nHere is how much")[0].rstrip() if found else log[-2000:]
        if not found and "Rerun to get" in log:
            message = "the positions keep moving. Something visible probably points at a \\term that is hidden in that step"
        sys.exit(f"error: {message}\n(full log: {log_file})")
    for line in sorted(set(re.findall(r"Missing character: .*", log))):
        print(f"warning: {line}", file=sys.stderr)
    return out_dir / f"{source.stem}.pdf"


def main() -> None:
    parser = argparse.ArgumentParser(description="TikZ の図 (.tex) を PDF に書き出し、確認用の画像を作る。")
    parser.add_argument("source", type=Path, help="図の .tex ファイル")
    parser.add_argument("--svg", action="store_true", help="SVG も、図と同じ場所に書き出す (文字は図形に変わる)")
    parser.add_argument("--scale", type=float, default=2, help="画像の倍率。1 なら 1bp が 1 画素 (既定: 2)")
    parser.add_argument("--rebuild", action="store_true", help="保存済みのコンテナを使わず、最初から作り直す")
    args = parser.parse_args()
    source = args.source.resolve()
    if not source.is_file():
        sys.exit(f"error: file not found: {args.source}")

    folder = work_folder(source)
    pdf = source.with_suffix(".pdf")
    shutil.copyfile(compile_pdf(source, prepare_container(rebuild=args.rebuild), folder / "build"), pdf)
    with pymupdf.open(pdf) as document:
        width, height = (side / 72 * 25.4 for side in document[0].rect.br)
        print(f"{pdf} ({width:.0f} x {height:.0f} mm)")
        names = [source.stem + (f"-{page.number + 1}" if len(document) > 1 else "") for page in document]
        print(*write_previews(document, names, folder, scale=args.scale), sep="\n")
        for page, name in zip(document, names):
            if args.svg:
                source.with_name(f"{name}.svg").write_text(page.get_svg_image())
                print(source.with_name(f"{name}.svg"))
            for problem in find_layout_problems(page):
                print(f"warning: page {page.number + 1}: {problem}", file=sys.stderr)


if __name__ == "__main__":
    main()
