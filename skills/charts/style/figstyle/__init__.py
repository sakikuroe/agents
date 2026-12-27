"""figstyle: 共通のデザインでグラフを描くための matplotlib の設定と、小さな部品。

import するだけで、以後の matplotlib の既定の見た目が変わる。色は、どの命令でも名前で指定できる。

    blue, red, amber, yellow, green, purple, rose    主役に使う色
    blue-light, blue-mid, blue-main, blue-deep       同じ色の 4 段階 (淡い順)。blue と blue-main は同じ
    gray-50 から gray-900                            土台の灰色

面の色で値を表すときの colormap は 3 つある。

    sequential    青から緑を経て黄へ明るくなる (既定)
    alert         淡い黄から濃い赤へ、警戒すべき値ほど濃くなる
    diverging     0 を境に、青と赤に分かれる

use("business") と書くと、以後の色が business テーマのものに替わる。名前と使い方は変わらない。

中身は、次のモジュールに分かれている。

    theme     色とテーマ、rcParams で決まる見た目
    text      文字の行送り
    axes      軸、目盛り、題名
    marks     線、棒、面、凡例、カラーバー
    parts     書き手が呼ぶ部品
    _patch    matplotlib の命令に既定値を足す道具
"""

from . import axes, marks, text  # noqa: F401  # 読み込むだけで、matplotlib の命令の動きが変わる
from .parts import arrow, cell_label, donut, label, name_lines, plane, table
from .theme import GRAYS, HUES, THEMES, use

__all__ = [
    "GRAYS",
    "HUES",
    "THEMES",
    "arrow",
    "cell_label",
    "donut",
    "label",
    "name_lines",
    "plane",
    "table",
    "use",
]
