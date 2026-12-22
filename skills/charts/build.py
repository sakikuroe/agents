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
    1. LaTeX、フォント、matplotlib を入れたコンテナを用意する (Containerfile)。
    2. コンテナの中でグラフのプログラムを実行し、できた図と、目で確かめるための画像を書き出す (render.py)。
       見た目は figstyle.py が決める。
    3. 文字の重なりやはみ出しを調べ、あれば警告を表示する (layout_check.py)。

確認用の画像と途中のファイルは、プロジェクトの .cache/ に置くので、図の場所には残らない。
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent
IMAGE = "charts:latest"


def main() -> None:
    parser = argparse.ArgumentParser(description="matplotlib のグラフ (.py) を PDF に書き出し、確認用の画像を作る。")
    parser.add_argument("source", type=Path, help="グラフを描く .py ファイル")
    parser.add_argument("--svg", action="store_true", help="SVG も、図と同じ場所に書き出す (文字は図形に変わる)")
    parser.add_argument("--scale", type=float, default=2, help="画像の倍率。1 なら 1/72 インチが 1 画素 (既定: 2)")
    parser.add_argument("--rebuild", action="store_true", help="保存済みのコンテナを使わず、最初から作り直す")
    args = parser.parse_args()
    source = args.source.resolve()
    if not source.is_file():
        sys.exit(f"error: file not found: {args.source}")

    image = prepare_container(rebuild=args.rebuild)
    folder = work_folder(source)
    options = [f"--scale={args.scale}"] + ["--svg"] * args.svg
    written = []
    for line in draw(source, image, folder, options).splitlines():
        if "\t" not in line:  # 確認用の画像の場所
            print(line)
            continue
        stem, size = line.split("\t")
        for kind in ["pdf"] + ["svg"] * args.svg:
            file = shutil.copyfile(folder / "build" / f"{stem}.{kind}", source.with_name(f"{stem}.{kind}"))
            written.append(file.name)
            print(f"{file} ({size})" if kind == "pdf" else file)
    remove_stale(source, folder / "written.txt", written)


def remove_stale(source: Path, record: Path, written: list) -> None:
    """前回書き出したのに今回は出なかった図を消し、今回書き出した図の名前を記録する。
    消すのは記録にある名前だけなので、書き手が自分で置いたファイルは、似た名前でも残る。"""
    previous = record.read_text().split() if record.exists() else []
    for name in sorted(set(previous) - set(written)):
        old = source.with_name(name)
        if old.is_file():
            old.unlink()
            print(f"removed: {old}")
    record.write_text("".join(f"{name}\n" for name in written))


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
    """コンテナを用意し、その番号を返す。変更がなければ、前回作ったものを使う。"""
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


def draw(source: Path, image: str, out_dir: Path, options: list) -> str:
    """コンテナの中でグラフを描き、できた図の一覧と、確認用の画像の場所を返す。"""
    # プログラムから「../」でデータを読めるように、プロジェクト全体を見せる。フォルダーはコンテナの中でも同じ場所に置くので、エラーに出る場所がそのまま通じる。
    # 書き込めるのは途中のファイルの置き場所だけで、外への通信もできない。
    run = ["podman", "run", "--rm", "--init", "--network=none", f"--workdir={source.parent}",
           f"--env=PYTHONPATH={SKILL_DIR}", "--env=PYTHONDONTWRITEBYTECODE=1", f"--volume={out_dir}:{out_dir}"]
    run += [f"--volume={folder}:{folder}:ro" for folder in {project_root(source), SKILL_DIR}]
    # 使う CPU を taskset などで絞って呼ばれたら、コンテナの中も同じ範囲に絞る (自動では伝わらない)
    allowed = os.sched_getaffinity(0) if hasattr(os, "sched_getaffinity") else range(os.cpu_count())
    limit = ["taskset", "-c", ",".join(map(str, allowed))] if len(allowed) < os.cpu_count() else []
    run += [image, *limit, "/opt/python/bin/python", str(SKILL_DIR / "render.py"), str(source), str(out_dir), *options]
    result = subprocess.run(run, stdout=subprocess.PIPE, text=True, errors="replace")  # 警告とエラーは、そのまま表示される
    # 125〜127 は、グラフのプログラムではなくコンテナの起動に失敗したことを表す。詳しい理由は、すぐ上に表示されている
    if result.returncode in (125, 126, 127):
        sys.exit("error: failed to run the container")
    if result.returncode:
        sys.exit(result.returncode)
    return result.stdout


if __name__ == "__main__":
    main()
