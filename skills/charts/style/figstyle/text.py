"""複数行テキストの既定の行送りを調整するモジュール。

このモジュールを読み込むだけで、`Text._get_layout` が差し替わり、複数行テキストに適切な
行送りが自動適用される。
"""

from collections.abc import Callable
from typing import Any

from matplotlib.backend_bases import RendererBase
from matplotlib.text import Text


def _space_lines(
    text: Text, renderer: RendererBase, original: Callable[..., Any] = Text._get_layout
) -> Any:
    """改行を含み行送りが未指定 (`"normal"`) のテキストに対し、行送りを 1.2 倍へ設定してレイアウトを返す。

    利用者が明示的に行送りを指定しているテキストや単一行テキストには変更を加えない。
    """
    if text._linespacing == "normal" and "\n" in text.get_text():
        text.set_linespacing(1.2)
    return original(text, renderer)


Text._get_layout = _space_lines
