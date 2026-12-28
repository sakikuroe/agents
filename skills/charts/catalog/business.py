"""standard.py と同一のグラフ一覧を `business` テーマで描画するスクリプト。"""

import runpy
from pathlib import Path

import figstyle

figstyle.use("business")
runpy.run_path(str(Path(__file__).with_name("standard.py")))
