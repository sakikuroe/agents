"""figstyle: 共通のデザインでグラフを描画するための matplotlib 設定パッケージ。

このパッケージを読み込むだけで、以降の matplotlib の既定デザインが切り替わる。色はすべての
描画命令で名前により指定できる。

    blue, red, amber, yellow, green, purple, rose    強調や系列に用いる基本色
    blue-light, blue-mid, blue-main, blue-deep       同一色の 4 段階 (淡い順)。blue は blue-main と同義
    gray-50 から gray-900                            土台となる 10 段階の灰色

面の色で数値を表すカラーマップは 3 種類を提供する。

    sequential    青から緑を経て黄へ明るくなる連続配色 (既定)
    alert         淡い黄から濃い赤へ、警戒すべき値ほど濃くなる配色
    diverging     0 を境に青と赤へ分かれる発散配色

`use("business")` を呼び出すと、以降の配色が business テーマへ切り替わる。色の名前は
standard テーマと共通である。色と既定の見た目の定義は `theme` モジュールにある。
"""

from .theme import GRAYS, HUES, THEMES, use

# パッケージ利用者に公開する定数および関数の一覧。
__all__ = [
    "GRAYS",
    "HUES",
    "THEMES",
    "use",
]
