"""standard.py と同じ一覧を、business テーマで描く。"""

import runpy
from pathlib import Path

import figstyle

figstyle.use("business")
runpy.run_path(str(Path(__file__).with_name("standard.py")))
