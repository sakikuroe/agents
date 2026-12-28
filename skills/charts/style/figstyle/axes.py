"""軸の範囲・目盛り・軸線・軸ラベル・タイトルの既定挙動を設定するモジュール。

このモジュールを読み込むだけで、matplotlib の線形軸・カテゴリ軸・日付軸・タイトル配置の
挙動が figstyle の規約に合わせて切り替わる。長さの単位は断りがない限り 1/72 インチ (1bp) で
あり、画素単位が必要な箇所では `dpi / 72` を掛けて換算する。
"""

import datetime
import functools
import re
from collections.abc import Callable
from typing import Any

import matplotlib
import numpy as np
from matplotlib import category, dates, units
from matplotlib.axes import Axes
from matplotlib.axis import Axis, YAxis
from matplotlib.gridspec import GridSpecBase
from matplotlib.scale import LinearScale
from matplotlib.ticker import AutoLocator, ScalarFormatter
from matplotlib.transforms import Bbox

from ._patch import customize
from .theme import GRAYS


class _Ticks(AutoLocator):
    """数値軸の目盛り配置器。目盛り数を最大 6 個に抑え、軸の両端を切りのよい目盛り値へ広げる。"""

    def _raw_ticks(self, low: float, high: float) -> np.ndarray:
        """`low` から `high` までを覆う切りのよい目盛り位置を昇順の配列で返す。"""
        # 軸の長さに応じた推奨間隔数を 2〜5 区間 (目盛り数 3〜6 個) に収めて過密を防ぐ。
        self._nbins = int(np.clip(self.axis.get_tick_space(), 2, 5)) if self.axis else 5
        return super()._raw_ticks(low, high)

    def view_limits(self, low: float, high: float) -> tuple[float, float]:
        """データ範囲 (`low`, `high`) から軸の表示範囲 `(下限, 上限)` を決定して返す。"""
        low, high = super().view_limits(low, high)
        # 棒グラフのカテゴリ軸やヒートマップなど、marks.py が `_exact` に記録した軸は範囲を拡張しない。
        if self.axis.axis_name in getattr(self.axis.axes, "_exact", ""):
            return low, high
        ticks = self._raw_ticks(low, high)
        return ticks[0], ticks[-1]


class _Numbers(ScalarFormatter):
    """数値軸の目盛り文字列整形器。軸上に絶対値 10,000 以上の目盛りがある場合に 3 桁区切りを行う。"""

    def __call__(self, value: float, pos: int | None = None) -> str:
        """目盛り値 `value` を表示用文字列へ変換して返す。

        3 桁区切りの有無は軸全体の目盛り最大絶対値で統一判定するため、同じ軸上にある 10,000 未満の
        数値にも同じ規則を適用する。`pos` は目盛り位置の連番または None である。
        """
        text = super().__call__(value, pos)
        if np.max(np.abs(self.locs), initial=0) >= 10000:
            # 最初に現れる連続数字 (整数部) のみをカンマ区切りにし、小数部には手を加えない。
            text = re.sub(r"\d+", lambda digits: f"{int(digits[0]):,}", text, count=1)
        return text


class _Dates(dates.DateFormatter):
    """日付軸の目盛り文字列整形器。年などの上位単位を左端および変化点のみの 2 行目に表示する。"""

    def __init__(self) -> None:
        """基底クラス初期化用の仮書式を設定する。実際の書式は `format_ticks` で決定する。"""
        super().__init__("%Y")

    def format_ticks(self, values: list[float]) -> list[str]:
        """matplotlib の日付数値リスト `values` を、各目盛りの表示文字列リストへ変換して返す。

        すべての目盛りが年の先頭 (1 月 1 日 0 時 0 分) である場合は、年のみを 1 行で表示する。
        """
        year_fmt, month_fmt, day_fmt, hour_fmt = (
            matplotlib.rcParams[f"date.autoformatter.{unit}"]
            for unit in ("year", "month", "day", "hour")
        )
        datetimes = [dates.num2date(value) for value in values]

        # 目盛り列の中で最も細かい時刻成分に応じて、1 行目の下位単位と 2 行目の上位単位を決める。
        if any((moment.hour, moment.minute) != (0, 0) for moment in datetimes):
            fine_fmt, coarse_fmt = hour_fmt, f"{month_fmt} {day_fmt}"
        elif any(moment.day != 1 for moment in datetimes):
            fine_fmt, coarse_fmt = day_fmt, f"{year_fmt} {month_fmt}"
        elif any(moment.month != 1 for moment in datetimes):
            fine_fmt, coarse_fmt = month_fmt, year_fmt
        else:
            fine_fmt, coarse_fmt = year_fmt, ""
        coarse_labels = [moment.strftime(coarse_fmt) if coarse_fmt else "" for moment in datetimes]

        # 上位単位が左隣と同一なら表記を省くが、1 行目の縦位置をそろえるため空の 2 行目を残す。
        labels = []
        for moment, coarse_label, prev_coarse_label in zip(
            datetimes, coarse_labels, ["", *coarse_labels]
        ):
            second_line = (
                f"\n{coarse_label if coarse_label != prev_coarse_label else ''}"
                if coarse_fmt
                else ""
            )
            labels.append(moment.strftime(fine_fmt) + second_line)
        return labels


class _DateConverter(dates.DateConverter):
    """日付型のデータを描画する軸に対し、目盛り配置器と整形器を供給するコンバーター。"""

    def axisinfo(self, unit: Any, axis: Axis) -> units.AxisInfo:
        """基底クラスの `AxisInfo` に対し、目盛り数を 3〜7 個、整形器を `_Dates` へ差し替えて返す。"""
        info = super().axisinfo(unit, axis)
        info.majloc, info.majfmt = dates.AutoDateLocator(tz=unit, minticks=3, maxticks=7), _Dates()
        # 月単位の間隔 (か月) を四半期と整合する 1・2・3・6 に限定する。
        info.majloc.intervald[dates.MONTHLY] = [1, 2, 3, 6]
        return info


def _number_axis(
    scale: LinearScale,
    axis: Axis,
    original: Callable[..., Any] = LinearScale.set_default_locators_and_formatters,
) -> None:
    """線形数値軸に `_Ticks` と `_Numbers` を既定の目盛り配置器・整形器として設定する。"""
    original(scale, axis)
    axis.set_major_locator(_Ticks())
    axis.set_major_formatter(_Numbers())


def _name_axis(
    data: Any,
    axis: Axis,
    original: Callable[..., Any] = category.StrCategoryConverter.default_units,
) -> Any:
    """文字列カテゴリ軸の目盛り線を非表示にし、縦軸の場合は定義順に上から並ぶよう反転させる。

    元の `StrCategoryConverter.default_units` の戻り値をそのまま返す。
    """
    # データを描画するたびに呼び出されるため、単位が未設定の初回のみ軸スタイルを構成する。
    if axis.units is None:
        axis.set_tick_params(length=0)
        if axis.axis_name == "y":
            axis.set_inverted(True)
            axis.axes.spines.left.set_visible(False)
            axis.axes.grid(False)
            axis.axes.grid(True, axis="x")
    return original(data, axis)


def _name_limits(_: Any, low: float, high: float) -> tuple[float, float]:
    """カテゴリ軸の各項目へ均等な幅 1 を割り当てた表示範囲 `(下限, 上限)` を返す。

    0 始まりの n 番目の項目は `[n - 0.5, n + 0.5]` を占めるよう、両端を最も近い半整数へそろえる。
    """
    return np.floor(low + 0.5) - 0.5, np.ceil(high - 0.5) + 0.5


# 線形軸・カテゴリ軸・日付軸の既定ハンドラーを figstyle 仕様へ差し替える。
LinearScale.set_default_locators_and_formatters = _number_axis
category.StrCategoryConverter.default_units = staticmethod(_name_axis)
category.StrCategoryLocator.view_limits = _name_limits
for _date_type in (datetime.date, datetime.datetime, np.datetime64):
    units.registry[_date_type] = _DateConverter()


def _detach_axes(ax: Axes, _: Any) -> None:
    """直交座標の軸線をデータ領域から 6bp 外側へ離し、軸の角が値 0 のデータ点に見えるのを防ぐ。"""
    if ax.name == "rectilinear":
        ax.spines[["left", "bottom"]].set_position(("outward", 6))


def _mark_zero(axis: Axis, ticks: list[Any]) -> None:
    """正負の両側にまたがる軸で 0 の目盛り線を強調し、棒グラフの基準線の表示を切り替える。"""
    # 軸範囲が 0 をまたぐかを判定し、棒グラフでは枠線と 0 基準線のどちらか一方のみを表示する。
    low, high = sorted(axis.get_view_interval())
    has_both_signs = low < 0 < high
    ground = getattr(axis.axes, "_ground", {}).get(axis.axis_name)
    if ground:
        edge_spine, zero_line = ground
        edge_spine.set_visible(not has_both_signs)
        zero_line.set_visible(has_both_signs)

    # matplotlib は同じ Tick インスタンスを別の値へ再利用するため、元の色を `_plain` に保存して復元する。
    for tick in ticks:
        original_color = tick.__dict__.setdefault("_plain", tick.gridline.get_color())
        tick.gridline.set_color(
            GRAYS[300] if tick.get_loc() == 0 and has_both_signs else original_color
        )


def _raise_name(axis: Axis, _: Any) -> None:
    """縦軸ラベルを軸の上端へ横書きで再配置する。

    左軸では目盛り数値の左端、右軸では右端、カラーバーでは帯の左端に横位置をそろえる。
    ラベルが空または利用者により回転が指定されている場合は位置を変更しない。
    """
    label_text, ax = axis.label, axis.axes
    if not label_text.get_text() or label_text.get_rotation():
        return

    # matplotlib が配置した x 座標は目盛り数値の端から labelpad 分外側にあるため、その分を戻す。
    px_per_pt = ax.get_figure(root=True).dpi / 72
    label_x = label_text.get_position()[0]
    if axis.label_position == "left":
        has_tick_labels = any(tick.label1.get_visible() for tick in axis.get_major_ticks())
        label_x = label_x + axis.labelpad * px_per_pt if has_tick_labels else ax.bbox.x0
    elif hasattr(ax, "_colorbar"):
        label_x = ax.bbox.x0
    else:
        label_x -= axis.labelpad * px_per_pt
        label_text.set_horizontalalignment("right")
    label_text.set_verticalalignment("baseline")
    # x は表示座標 (画素)、y は軸枠高さに対する比率で指定し、枠上端から 14bp 上へ配置する。
    label_text.set_position((label_x, 1 + 14 * px_per_pt / ax.bbox.height))


def _reserve_name(axis: Axis, box: Bbox | None) -> Bbox | None:
    """軸の上端へ移動した縦軸ラベルの描画範囲を含めた `Bbox` を返す。

    `box` は matplotlib が計算した軸のタイト境界である。ラベルが非表示・空・回転済みの場合は
    `box` をそのまま返す。
    """
    label_text = axis.label
    if (
        not (label_text.get_text() and label_text.get_visible() and axis.get_visible())
        or label_text.get_rotation()
    ):
        return box
    return Bbox.union([part for part in (box, label_text.get_window_extent()) if part])


def _raise_title(ax: Axes, _: Any) -> None:
    """グラフタイトルを横書きの縦軸ラベルや上側凡例より上へ持ち上げ、横並びグラフ間で高さをそろえる。

    タイトルが空の場合、または利用者が `y` を明示指定して自動配置が無効化されている場合は変更しない。
    """
    titles = [title for title in (ax.title, ax._left_title, ax._right_title) if title.get_text()]
    if not titles or ax._autotitlepos is False:
        return

    # 上端の y 座標差が 1px 未満の軸群を横並びの同じ段とみなし、いずれかに縦軸ラベルか上側凡例が
    # あれば、段全体のタイトルを一律 20bp 引き上げて高さをそろえる。
    row_axes = [other for other in ax.get_figure().axes if abs(other.bbox.y1 - ax.bbox.y1) < 1]
    has_horizontal_ylabel = any(
        other.yaxis.label.get_text() and not other.yaxis.label.get_rotation() for other in row_axes
    )
    has_top_legend = any(
        (legend := other.get_legend()) is not None and legend.get_window_extent().y0 > other.bbox.y1
        for other in row_axes
    )
    if has_horizontal_ylabel or has_top_legend:
        # タイトルの y 座標は軸枠高さに対する比率のため、20bp を画素換算して軸高さで割る。
        offset_y = 20 * ax.get_figure(root=True).dpi / 72 / ax.bbox.height
        for title in titles:
            x, y = title.get_position()
            title.set_position((x, y + offset_y))


def _round_end(original: Callable[..., Any]) -> Callable[..., Any]:
    """`set_xlim` または `set_ylim` を包み、片端のみ指定された際にもう片端を切りのよい目盛りへ丸める。

    対数軸など `_Ticks` 以外の目盛り配置器を用いる軸や、データが未描画でデータ範囲が有限でない
    軸については元の動作を変更しない。
    """

    @functools.wraps(original)
    def wrapper(ax: Axes, low: Any = None, high: Any = None, **options: Any) -> Any:
        """未指定の片端をデータの端から求めた切りのよい目盛り値で補い、元のメソッドを呼び出す。"""
        # 関数名 `set_xlim` / `set_ylim` の 5 文字目から対象軸 ("x" または "y") を判別する。
        axis_name = original.__name__[4]
        axis = getattr(ax, f"{axis_name}axis")

        # 位置引数 2 つ、タプル 1 つ、またはキーワード引数 (left/right, bottom/top) を統一形式へ展開する。
        limit_keys = {"x": ("left", "right"), "y": ("bottom", "top")}[axis_name]
        limits = [options.pop(key, value) for key, value in zip(limit_keys, (low, high))]
        if np.iterable(limits[0]):
            limits = [*limits[0]]

        # 片側のみ指定されており自動スケーリング有効かつ `_Ticks` 使用中なら、欠けた側を仮にデータ端で
        # 埋めて目盛り候補を計算し、その外側端の目盛り値を採用する。
        locator = axis.get_major_locator()
        data_interval = getattr(ax.dataLim, f"interval{axis_name}")
        is_one_sided = limits.count(None) == 1 and axis._get_autoscale_on()
        if is_one_sided and isinstance(locator, _Ticks) and np.isfinite(data_interval).all():
            missing_index = limits.index(None)
            limits[missing_index] = data_interval[missing_index]
            ticks = locator._raw_ticks(*limits)
            limits[missing_index] = (ticks[0], ticks[-1])[missing_index]
        return original(ax, *limits, **options)

    return wrapper


def _share_axes(_: Any, panels: Any) -> None:
    """軸を共有して並べたサブプロット群で、目盛り数値が省略された内側パネルの軸線と目盛り線を非表示にする。"""
    # matplotlib が非表示にした目盛りラベル設定 (`labelleft` / `labelbottom`) を内側パネルの目印とする。
    for ax in np.ravel(panels):
        for axis, spine_name, label_flag in (
            (ax.yaxis, "left", "labelleft"),
            (ax.xaxis, "bottom", "labelbottom"),
        ):
            if not axis.get_tick_params().get(label_flag, True):
                ax.spines[spine_name].set_visible(False)
                axis.set_tick_params(which="both", length=0)


# Axes・Axis・GridSpecBase の各メソッドへ figstyle の軸配置ロジックを組み込む。
customize(Axes, "__init__", after=_detach_axes)
customize(Axis, "_update_ticks", after=_mark_zero)
# 縦軸ラベルは既定で横書き (rotation=0) として上端に配置し、利用者が回転を指定した場合のみ従来位置へ戻す。
customize(
    Axes,
    "set_ylabel",
    rotation=0,
    y=lambda options: 0.5 if options["rotation"] else 1,
    ha=lambda options: "center" if options["rotation"] else "left",
    va=lambda options: "bottom" if options["rotation"] else "baseline",
)
customize(YAxis, "_update_label_position", after=_raise_name)
customize(YAxis, "get_tightbbox", after=_reserve_name)
customize(Axes, "_update_title_position", after=_raise_title)
customize(GridSpecBase, "subplots", after=_share_axes)
Axes.set_xlim, Axes.set_ylim = _round_end(Axes.set_xlim), _round_end(Axes.set_ylim)
