"""figstyle: 共通のデザインでグラフを描画するための matplotlib 設定および補助部品パッケージ。

このパッケージを読み込むだけで、以降の matplotlib の既定デザインが切り替わる。色はすべての
描画命令で名前により指定できる。

    blue, red, amber, yellow, green, purple, rose    強調や系列に用いる基本色
    blue-light, blue-mid, blue-main, blue-deep       同一色の 4 段階 (淡い順)。blue は blue-main と同義
    gray-50 から gray-900                            土台となる 10 段階の灰色

面の色で数値を表すカラーマップは 3 種類を提供する。

    sequential    青から緑を経て黄へ明るくなる連続配色 (既定)
    alert         淡い黄から濃い赤へ、警戒すべき値ほど濃くなる配色
    diverging     0 を境に青と赤へ分かれる発散配色

`use("business")` を呼び出すと、以降の配色が business テーマへ切り替わる。色の名前と
関数の使い方は standard テーマと共通である。

パッケージは次のモジュールで構成する。

    theme     色・テーマ定義と rcParams による既定の見た目
    text      複数行文字列の行送り調整
    axes      軸の範囲・目盛り・軸線・軸ラベル・タイトル
    marks     線・棒・面・凡例・カラーバーの既定値と仕上げ
    parts     利用者が直接呼び出す補助部品
    _patch    matplotlib の既存メソッドへ既定値と後処理を追加する仕組み
"""

from . import axes, marks, text  # noqa: F401  # 読み込み時の副作用で matplotlib の挙動を変更する
from .parts import arrow, cell_label, donut, label, name_lines, plane, table
from .theme import GRAYS, HUES, THEMES, use

# パッケージ利用者に公開する定数および関数の一覧。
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
