"""matplotlib の描画メソッドへ共通デザインの既定値と後処理を追加するための内部モジュール。

rcParams では指定できない引数の既定値や描画後の調整を、元のメソッドを包む形で適用する。
利用者が明示的に値を指定した引数については、その指定を優先する。
"""

import functools
import inspect
import itertools
from collections.abc import Callable
from typing import Any

# matplotlib で同一の属性を指定する別名引数名の組。
# いずれかの別名が利用者から渡されている場合、重複指定によるエラーや既定値の上書きを防ぐため
# 既定値を補わない。`color` は塗りの色も兼ねるため `facecolor` の組にも含めている。
PARAMETER_ALIASES = (
    {"linewidth", "linewidths", "lw"},
    {"linestyle", "linestyles", "ls"},
    {"edgecolor", "edgecolors", "ec"},
    {"facecolor", "facecolors", "fc", "color"},
    {"color", "c"},
    {"ncols", "ncol"},
)


def customize(
    owner: type,
    method_name: str,
    *,
    after: Callable[[Any, Any], Any] | None = None,
    **defaults: Any,
) -> None:
    """クラス `owner` のメソッド `method_name` を、既定値補完と後処理を行うラッパーへ差し替える。

    副作用として `owner` の属性を書き換える。`defaults` には補完する引数名と既定値を渡す。
    既定値が呼び出し可能オブジェクトの場合は、それまでに決まった引数の名前と値の辞書を引数として
    呼び出し、返り値が None 以外のときのみ既定値として設定する。`after` は元のメソッド実行後に
    `(対象インスタンス, 元の戻り値)` を受け取る後処理関数であり、None 以外を返した場合はその値が
    最終的な戻り値となる。
    """
    original = getattr(owner, method_name)
    # 位置引数で指定された項目を特定するため、self と `*args` 以降を除く引数名を定義順に並べる。
    # 位置引数での指定が非推奨の引数は、定義上はキーワード専用でも受け付けられるため除外しない。
    params = inspect.signature(original).parameters.values()
    positional_names = [
        param.name
        for param in itertools.takewhile(lambda param: param.kind != param.VAR_POSITIONAL, params)
    ][1:]

    @functools.wraps(original)
    def wrapper(self: Any, *args: Any, **options: Any) -> Any:
        """既定値を補って元のメソッドを呼び出し、必要に応じて後処理を実行する。"""
        # 位置引数は、個数が可変の `*args` で受け取る分を除いて引数名と対応付ける。
        positional_options = dict(zip(positional_names, args))
        # 利用者が位置引数・キーワード引数・別名のいずれかで指定した項目を除き、既定値を補完する。
        # `plt.imshow` などは省略された引数にも None を渡すため、キーワード引数の None は未指定とみなす。
        for param_name, default_value in defaults.items():
            aliases = {
                alias for group in PARAMETER_ALIASES if param_name in group for alias in group
            } - {param_name}
            if (
                param_name in positional_options
                or options.get(param_name) is not None
                or aliases & options.keys()
            ):
                continue
            resolved_value = (
                default_value(positional_options | options)
                if callable(default_value)
                else default_value
            )
            if resolved_value is not None:
                options[param_name] = resolved_value

        # 元のメソッドを実行し、後処理関数が代替値を返した場合はそちらを採用する。
        result = original(self, *args, **options)
        replacement = after(self, result) if after else None
        return result if replacement is None else replacement

    setattr(owner, method_name, wrapper)
