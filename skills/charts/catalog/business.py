"""standard.py と同一のグラフ一覧を `business` テーマで描画するスクリプト。

`business` は濃紺と灰色のテーマで、経営会議の資料や、金融機関とコンサルティング会社の報告書に適する。
技術資料、論文、製品の紹介には、既定の `standard` を使用する。1 つの資料に載せるグラフは、同じテーマに
そろえる。

切り替えるには、プログラムの冒頭で `figstyle.use("business")` を呼び出す。色の名前、文字の大きさ、余白は
共通なので、ほかの部分を変更する必要はない。落ち着いた印象は色数の少なさから生まれるため、全体を灰色の
濃淡で描いて主役のみを濃紺にし、赤は、負の値や悪化のように注意を促したい箇所に限って使用する。
"""

import runpy
from pathlib import Path

import figstyle

figstyle.use("business")
runpy.run_path(str(Path(__file__).with_name("standard.py")))
