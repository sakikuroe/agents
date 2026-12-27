"""matplotlib の命令に、このデザインの既定値を足す道具。

rcParams では決められない既定値は、命令を包んで与える。書き手が指定した値があれば、そちらを使う。
"""

import functools
from collections.abc import Callable
from typing import Any

# 同じことを、別の名前でも指定できる引数。別の名前で指定されていたら、既定値を足さない。
OTHER_NAMES = {"linewidth": "lw", "linestyle": "ls", "edgecolor": "ec", "facecolor": "color"}


def customize(
    owner: type,
    name: str,
    *,
    after: Callable[[Any, Any], Any] | None = None,
    place: int | None = None,
    **defaults: Any,
) -> None:
    """クラス owner の命令 name を、既定値と仕上げを足したものに差し替える。

    defaults は、引数の名前と既定値。既定値が関数なら、書き手の指定 (辞書) を渡して値を決める。place は、最初の
    既定値を名前なしで渡せる位置で、self を除いて 1 から数える。after は、描いた後に行う仕上げ。命令を呼ばれた
    オブジェクトと、命令の結果を受け取り、None 以外を返すと、命令の結果がそれに置き換わる。
    """
    original = getattr(owner, name)

    @functools.wraps(original)
    def draw(self: Any, *args: Any, **options: Any) -> Any:
        """既定値を足して元の命令を呼び、仕上げをする。"""
        given = list(defaults)[:1] if place and len(args) >= place else []
        for key, value in defaults.items():
            if key not in given and OTHER_NAMES.get(key) not in options:
                options.setdefault(key, value(options) if callable(value) else value)

        result = original(self, *args, **options)
        changed = after(self, result) if after else None
        return result if changed is None else changed

    setattr(owner, name, draw)
