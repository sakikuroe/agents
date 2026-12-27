"""軸の範囲と目盛り、軸の線、軸の名前、題名。読み込むと、matplotlib の動きが変わる。"""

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

# 長さの単位は、どれも 1/72 インチ。画素で指定する所では、dpi / 72 を掛けて直す。


class _Ticks(AutoLocator):
    """数の軸の目盛り。6 つまでに絞り、軸の両端が切りのよい目盛りで終わるように範囲を広げる。"""

    def _raw_ticks(self, low: float, high: float) -> np.ndarray:
        """low から high までを含む、切りのよい目盛りの位置を、小さい順に返す。"""
        # 目盛りの間の数は、軸の長さに合わせて 2 から 5 にする。
        self._nbins = int(np.clip(self.axis.get_tick_space(), 2, 5)) if self.axis else 5
        return super()._raw_ticks(low, high)

    def view_limits(self, low: float, high: float) -> tuple[float, float]:
        """データの範囲から、軸の範囲 (下限, 上限) を決める。"""
        low, high = super().view_limits(low, high)
        # 棒の並ぶ軸や、面で埋める図の軸は、広げずに、データの範囲に合わせる (marks.py が _exact に記録する)。
        if self.axis.axis_name in getattr(self.axis.axes, "_exact", ""):
            return low, high
        ticks = self._raw_ticks(low, high)
        return ticks[0], ticks[-1]


class _Numbers(ScalarFormatter):
    """数の軸の数字。1 万以上になる軸では、3 桁ごとに区切る。"""

    def __call__(self, value: float, pos: int | None = None) -> str:
        """目盛りの値を文字にする。区切るかどうかは軸全体で決めるので、1 万より小さい数字も一緒に区切る。"""
        text = super().__call__(value, pos)
        if np.max(np.abs(self.locs), initial=0) >= 10000:
            # 最初に現れる数字の並びが、整数の部分。小数点より後ろは区切らない。
            text = re.sub(r"\d+", lambda digits: f"{int(digits[0]):,}", text, count=1)
        return text


class _Dates(dates.DateFormatter):
    """日付の軸の数字。年のような大きい単位は、左端と、変わったところの 2 行目にだけ書く。"""

    def __init__(self) -> None:
        """元のクラスに必要な書式を、仮に渡す。実際の書式は format_ticks で決める。"""
        super().__init__("%Y")

    def format_ticks(self, values: list[float]) -> list[str]:
        """軸の目盛りの値を、まとめて文字にする。すべてが年の始まりなら、年だけを 1 行で書く。"""
        year, month, day, hour = (
            matplotlib.rcParams[f"date.autoformatter.{unit}"]
            for unit in ("year", "month", "day", "hour")
        )
        moments = [dates.num2date(value) for value in values]

        # 1 行目に書く細かい単位と、2 行目に書く大きい単位を、最も細かい目盛りに合わせて選ぶ。
        if any((moment.hour, moment.minute) != (0, 0) for moment in moments):
            fine, coarse = hour, f"{month} {day}"
        elif any(moment.day != 1 for moment in moments):
            fine, coarse = day, f"{year} {month}"
        elif any(moment.month != 1 for moment in moments):
            fine, coarse = month, year
        else:
            fine, coarse = year, ""
        heads = [moment.strftime(coarse) if coarse else "" for moment in moments]

        # 大きい単位が左隣と同じなら省く。そのときも、1 行目の高さがそろうように、2 行目は空のまま残す。
        labels = []
        for moment, head, last in zip(moments, heads, ["", *heads]):
            second = f"\n{head if head != last else ''}" if coarse else ""
            labels.append(moment.strftime(fine) + second)
        return labels


class _DateConverter(dates.DateConverter):
    """日付のデータを描いた軸に、目盛りの位置と数字を与える。"""

    def axisinfo(self, unit: Any, axis: Axis) -> units.AxisInfo:
        """元の設定のうち、目盛りの数を 3 から 7 に、数字を _Dates に替えたものを返す。"""
        info = super().axisinfo(unit, axis)
        info.majloc, info.majfmt = dates.AutoDateLocator(tz=unit, minticks=3, maxticks=7), _Dates()
        # 月の目盛りの間隔 (か月) は、四半期の区切りに合うものだけにする。
        info.majloc.intervald[dates.MONTHLY] = [1, 2, 3, 6]
        return info


def _number_axis(
    scale: LinearScale,
    axis: Axis,
    original: Callable[..., Any] = LinearScale.set_default_locators_and_formatters,
) -> None:
    """数の軸の目盛りに、_Ticks と _Numbers を使う。"""
    original(scale, axis)
    axis.set_major_locator(_Ticks())
    axis.set_major_formatter(_Numbers())


def _name_axis(
    data: Any,
    axis: Axis,
    original: Callable[..., Any] = category.StrCategoryConverter.default_units,
) -> Any:
    """名前の並ぶ軸。目盛りの線を省き、縦に並べるときは、書いた順に上から置く。"""
    # データを描くたびに呼ばれるので、初めの 1 回だけ設定する。
    if axis.units is None:
        axis.set_tick_params(length=0)
        if axis.axis_name == "y":
            axis.set_inverted(True)
            axis.axes.spines.left.set_visible(False)
            axis.axes.grid(False)
            axis.axes.grid(True, axis="x")
    return original(data, axis)


def _name_limits(_: Any, low: float, high: float) -> tuple[float, float]:
    """名前 1 つに、どれも同じ幅を割り当てる。n 番目 (0 から数える) の名前の幅は、n - 0.5 から n + 0.5 まで。"""
    return np.floor(low + 0.5) - 0.5, np.ceil(high - 0.5) + 0.5


LinearScale.set_default_locators_and_formatters = _number_axis
category.StrCategoryConverter.default_units = staticmethod(_name_axis)
category.StrCategoryLocator.view_limits = _name_limits
for _type in (datetime.date, datetime.datetime, np.datetime64):
    units.registry[_type] = _DateConverter()


def _detach_axes(ax: Axes, _: Any) -> None:
    """軸の線をデータから少し離す。軸の角が、値 0 の点に見えるのを防げる。"""
    if ax.name == "rectilinear":
        ax.spines[["left", "bottom"]].set_position(("outward", 6))


def _mark_zero(axis: Axis, ticks: list[Any]) -> None:
    """正と負にまたがる軸では、0 の目盛り線を少し濃くする。棒グラフなら、枠の端ではなく 0 の位置に線を引く。"""
    low, high = sorted(axis.get_view_interval())
    has_both_signs = low < 0 < high

    # 棒グラフでは、marks.py が _ground に記録した、枠の線と 0 の線のうち、どちらかだけを見せる。
    ground = getattr(axis.axes, "_ground", {}).get(axis.axis_name)
    if ground:
        edge, line = ground
        edge.set_visible(not has_both_signs)
        line.set_visible(has_both_signs)

    # 同じ目盛りが別の値に使い回されるので、元の色を _plain に覚えておき、0 でなくなったら戻す。
    for tick in ticks:
        plain = tick.__dict__.setdefault("_plain", tick.gridline.get_color())
        tick.gridline.set_color(GRAYS[300] if tick.get_loc() == 0 and has_both_signs else plain)


def _raise_name(axis: Axis, _: Any) -> None:
    """縦の軸の名前を、軸の上に横書きで置く。首を傾けずに読め、軸の左に幅を取らない。

    左の軸では目盛りの数字の左端に、右の軸では数字の右端に、カラーバーでは帯の左端にそろえる。書き手が
    回転させた名前は、動かさない。
    """
    name, ax = axis.label, axis.axes
    if not name.get_text() or name.get_rotation():
        return

    # matplotlib が決めた横の位置は、数字の端から labelpad だけ外側にあるので、その分を戻す。
    unit = ax.get_figure(root=True).dpi / 72
    x = name.get_position()[0]
    if axis.label_position == "left":
        numbers = any(tick.label1.get_visible() for tick in axis.get_major_ticks())
        x = x + axis.labelpad * unit if numbers else ax.bbox.x0
    elif hasattr(ax, "_colorbar"):
        x = ax.bbox.x0
    else:
        x -= axis.labelpad * unit
        name.set_horizontalalignment("right")
    name.set_verticalalignment("baseline")
    # 横の位置は画素、縦の位置は枠の高さに対する割合で指定する。
    name.set_position((x, 1 + 14 * unit / ax.bbox.height))


def _reserve_name(axis: Axis, box: Bbox | None) -> Bbox | None:
    """軸の上に置いた名前の分も、余白を取る。box は、matplotlib が求めた軸の範囲。"""
    name = axis.label
    shown = name.get_text() and name.get_visible() and axis.get_visible()
    if not shown or name.get_rotation():
        return box
    return Bbox.union([part for part in (box, name.get_window_extent()) if part])


def _raise_title(ax: Axes, _: Any) -> None:
    """題名を、縦の軸の名前や凡例より上に置く。横に並んだグラフの題名は、高さをそろえる。

    書き手が高さを指定した題名は、動かさない。
    """
    titles = [title for title in (ax.title, ax._left_title, ax._right_title) if title.get_text()]
    if not titles or ax._autotitlepos is False:
        return

    # 上端のそろったグラフを、横に並んだグラフとみなす。1 つでも上に何かあれば、題名をそろえて上げる。
    row = [other for other in ax.get_figure().axes if abs(other.bbox.y1 - ax.bbox.y1) < 1]
    if any(_has_head(other) for other in row):
        raised = 20 * ax.get_figure(root=True).dpi / 72 / ax.bbox.height
        for title in titles:
            x, y = title.get_position()
            title.set_position((x, y + raised))


def _has_head(ax: Axes) -> bool:
    """グラフの上に、横書きの軸の名前か、凡例があるか。"""
    name, legend = ax.yaxis.label, ax.get_legend()
    if name.get_text() and not name.get_rotation():
        return True
    return legend is not None and legend.get_window_extent().y0 > ax.bbox.y1


def _round_end(original: Callable[..., Any]) -> Callable[..., Any]:
    """範囲の片側だけを ylim=0 のように決めたら、もう片側は、データが収まる切りのよい目盛りまでにする。

    original は set_xlim か set_ylim で、それを差し替える命令を返す。対数の軸のように _Ticks を使わない軸と、
    まだ何も描いていない軸では、元の動きのままにする。
    """

    @functools.wraps(original)
    def draw(ax: Axes, low: Any = None, high: Any = None, **options: Any) -> Any:
        """指定のない側を補って、元の命令を呼ぶ。"""
        which = original.__name__[4]  # set_xlim なら x、set_ylim なら y
        axis = getattr(ax, f"{which}axis")

        # 範囲は、2 つの値、(下限, 上限) の組、left や top のような端の名前の、どれでも指定できる。
        ends = {"x": ("left", "right"), "y": ("bottom", "top")}[which]
        given = [options.pop(end, value) for end, value in zip(ends, (low, high))]
        if np.iterable(given[0]):
            given = [*given[0]]

        # 指定のない側をデータの端で補って目盛りを求め、その端の目盛りを、指定のない側の範囲にする。
        locator, data = axis.get_major_locator(), getattr(ax.dataLim, f"interval{which}")
        one_side = given.count(None) == 1 and axis._get_autoscale_on()
        if one_side and isinstance(locator, _Ticks) and np.isfinite(data).all():
            ticks = locator._raw_ticks(*_fill(given, data))
            given = _fill(given, (ticks[0], ticks[-1]))
        return original(ax, *given, **options)

    return draw


def _fill(limits: list[Any], ends: Any) -> list[Any]:
    """範囲 (下限, 上限) のうち、None の側を、ends の同じ側の値で補う。"""
    return [end if limit is None else limit for limit, end in zip(limits, ends)]


def _share_axes(_: Any, panels: Any) -> None:
    """目盛りをそろえて並べたグラフでは、軸の線も、左端と下端のグラフにだけ引く。"""
    # それ以外のグラフでは、matplotlib が目盛りの数字を隠しているので、それを目印にする。
    for ax in np.ravel(panels):
        for axis, side, shown in (
            (ax.yaxis, "left", "labelleft"),
            (ax.xaxis, "bottom", "labelbottom"),
        ):
            if not axis.get_tick_params().get(shown, True):
                ax.spines[side].set_visible(False)
                axis.set_tick_params(which="both", length=0)


customize(Axes, "__init__", after=_detach_axes)
customize(Axis, "_update_ticks", after=_mark_zero)
# 書き手が rotation を指定した名前は、matplotlib の元の位置に置く。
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
