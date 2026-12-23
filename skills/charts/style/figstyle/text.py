"""文字の行送り。"""

from collections.abc import Callable
from typing import Any

from matplotlib.backend_bases import RendererBase
from matplotlib.text import Text


def _space_lines(
    text: Text, renderer: RendererBase, original: Callable[..., Any] = Text._get_layout
) -> Any:
    """2 行以上ある文字は、行送りを文字の大きさの 1.2 倍にする。書き手が行送りを指定していれば、変えない。"""
    if text._linespacing == "normal" and "\n" in text.get_text():
        text.set_linespacing(1.2)
    return original(text, renderer)


Text._get_layout = _space_lines
