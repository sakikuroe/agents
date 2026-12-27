"""線、棒、面、凡例、カラーバー。読み込むと、matplotlib の命令の動きが変わる。

グラフや線に、後の処理で使う次の印を付ける。

    ax._exact         範囲をデータに合わせる軸の名前 ("x"、"y"、"xy")。axes.py が使う
    ax._ground        棒グラフの値の軸の名前と、棒の根元の (枠の線, 0 の線)。axes.py が使う
    line._end         端から端まで引いた線の、名前を書く側 ("right" か "top")。parts.py が使う
    bars._written     棒に値を書いたかどうか
"""

import functools
import re
from collections.abc import Callable, Iterable
from typing import Any

import numpy as np
from matplotlib import category, rcParams
from matplotlib.artist import Artist
from matplotlib.axes import Axes
from matplotlib.collections import PathCollection
from matplotlib.colorbar import Colorbar
from matplotlib.container import BarContainer, ErrorbarContainer
from matplotlib.figure import FigureBase
from matplotlib.lines import Line2D
from matplotlib.markers import MarkerStyle
from matplotlib.text import Annotation
from matplotlib.transforms import Bbox, TransformedBbox

from ._patch import customize
from .theme import text_on_fill


# ======== 棒 ========
def _stand_bars(ax: Axes, bars: BarContainer) -> None:
    """棒は 0 の線から直接伸ばす。値の軸は、数字と目盛り線だけにする。"""
    # value は値の軸、names は名前の並ぶ軸。base は棒の根元の枠、side は値の軸の枠。
    if bars.orientation == "vertical":
        value, names, base, side = "y", "x", "bottom", "left"
        low, high = ax.dataLim.intervaly
        ax.set_xmargin(0.03)
    else:
        value, names, base, side = "x", "y", "left", "bottom"
        low, high = ax.dataLim.intervalx
        ax.set_ymargin(0.03)
    ax._exact = names
    ax.spines[base].set_position(("outward", 0))
    ax.spines[side].set_visible(False)

    # 根元の枠と 0 の線のどちらを見せるかは、軸の範囲が決まってから、axes.py の _mark_zero が選ぶ。
    if low <= 0 <= high and not hasattr(ax, "_ground"):
        draw = ax.axhline if value == "y" else ax.axvline
        line = draw(0, color="gray-600", linewidth=0.75, linestyle="-", zorder=2.5)
        ax._ground = {value: (ax.spines[base], line)}

    ax.tick_params(length=0)
    ax.grid(False)
    ax.grid(True, axis=value)


def _is_stacked(options: dict[str, Any]) -> bool:
    """棒を積み上げるかどうか。根元の位置に 0 でないものがあれば、積み上げとみなす。"""
    # barh は、中で bar を呼び、根元の位置を x で渡す。
    horizontal = options.get("orientation") == "horizontal"
    start = options.get("x") if horizontal else options.get("bottom")
    return start is not None and bool(np.any(start))


def _bar_edge(options: dict[str, Any]) -> str | None:
    """積み上げた棒は、白い線で区切る。"""
    return "white" if _is_stacked(options) else None


def _bar_edge_width(options: dict[str, Any]) -> float | None:
    """積み上げた棒を区切る線の太さ。"""
    return 1 if _is_stacked(options) else None


def _hist_edge(options: dict[str, Any]) -> str | None:
    """ヒストグラムの棒は、白い線で区切る。輪郭だけを描く step では、白い線は背景と同じ色で見えないので、変えない。"""
    return None if options.get("histtype") == "step" else "white"


def _hist_edge_width(options: dict[str, Any]) -> float:
    """ヒストグラムの棒を区切る線の太さ。step では輪郭がグラフの線になるので、折れ線と同じ太さにする。"""
    return rcParams["lines.linewidth"] if options.get("histtype") == "step" else 1


def _write_values(original: Callable[..., list[Annotation]]) -> Callable[..., list[Annotation]]:
    """棒に値を書く。棒の中に書く文字は、棒の色に合わせて白か黒にする。

    どの棒にも値を書いたら、同じことを 2 度示さないように、値の軸の数字と目盛り線を消す。original は bar_label で、
    それを差し替える命令を返す。
    """

    @functools.wraps(original)
    def draw(ax: Axes, bars: BarContainer, labels: Any = None, **options: Any) -> list[Annotation]:
        """見た目の既定値を足して元の命令を呼び、文字の色と、値の軸を直す。"""
        inside = options.get("label_type") == "center"
        options = {"fontsize": 11, "padding": 0 if inside else 3, **options}
        # 棒の外に書くときは、目盛り線が文字を横切らないように、白い下地を敷く。
        if not inside:
            options.setdefault("bbox", {"facecolor": "white", "pad": 0})
        texts = original(ax, bars, labels, **options)

        if inside and "color" not in options:
            for text, bar in zip(texts, bars):
                text.set_color(text_on_fill(bar.get_facecolor()))

        # 書き手が labels で渡した文字は、値とは限らないので、そのまま書き、値の軸も残す。
        if labels is None:
            for text in texts:
                # 負の数の先頭のハイフンを、マイナスの記号に替える。
                text.set_text(re.sub(r"^-(?=\d)", "\N{MINUS SIGN}", text.get_text()))
            bars._written = True
            if all(getattr(group, "_written", False) for group in ax.containers):
                value = "y" if bars.orientation == "vertical" else "x"
                ax.grid(False)
                ax.tick_params(axis=value, labelleft=False, labelbottom=False)
        return texts

    return draw


def _restore_ticks(ax: Axes, _: Any) -> None:
    """ヒストグラムの横軸に、目盛りの線を引く。hist は中で bar を呼ぶので、_stand_bars が線を消している。"""
    ax.tick_params(axis="x", length=4)


def _hide_ticks(ax: Axes, _: Any) -> None:
    """箱ひげ図の、名前の並ぶ横軸の、目盛りの線を消す。"""
    ax.tick_params(axis="x", length=0)


# ======== 線と点 ========
class _Loose(TransformedBbox):
    """グラフの枠を少し広げた範囲。軸の端にある点が、半分に切れるのを防ぐ。"""

    def get_points(self) -> np.ndarray:
        """左下と右上の座標 (画素) を、枠より 5/72 インチずつ外側にして返す。unit は 1/72 インチの画素数。"""
        return super().get_points() + np.array([[-5], [5]]) * self.unit


def _loosen(ax: Axes, mark: Artist) -> None:
    """mark を、グラフの枠の少し外側まで描けるようにする。"""
    box = _Loose(Bbox.unit(), ax.transAxes)
    box.unit = ax.get_figure(root=True).dpi / 72
    mark.set_clip_box(box)


def _ring_markers(ax: Axes, lines: Iterable[Line2D]) -> None:
    """点を白く縁取り、線や隣の点から切り離す。"""
    for line in lines:
        if line.get_marker() in ("None", "none", "", " ", None):
            continue
        _loosen(ax, line)
        # 縁の色が線の色と違うときは、書き手が縁の色を選んでいるので、変えない。
        filled = MarkerStyle(line.get_marker()).is_filled()
        if filled and line.get_markeredgecolor() == line.get_color():
            line.set(markeredgecolor="white", markeredgewidth=0.75)


def _ring_errorbar(ax: Axes, bars: ErrorbarContainer) -> None:
    """errorbar の点も、plot の点と同じように縁取る。"""
    # 先頭の要素が、点をつなぐ線。点も線も描かないときは None になる。
    _ring_markers(ax, [line for line in bars[:1] if line])


def _spread_points(ax: Axes, points: PathCollection) -> None:
    """散布図では、縦と横のどちらの値も読めるように、両方の目盛り線を引く。名前の並ぶ軸があるときは、変えない。"""
    _loosen(ax, points)
    if not any(isinstance(axis.units, category.UnitData) for axis in (ax.xaxis, ax.yaxis)):
        ax.grid(True)


def _point_edge(options: dict[str, Any]) -> str | None:
    """散布図の点を、白く縁取る。x や + のように線だけの点は、縁の色が点の色になるので、変えない。"""
    return "white" if MarkerStyle(options.get("marker") or "o").is_filled() else None


def _set_end(_: Axes, line: Line2D, *, end: str) -> None:
    """端から端まで引いた線に、名前を書く側を記録する。"""
    line._end = end


# ======== 面 ========
def _fill_frame(ax: Axes, _: Any) -> None:
    """面で埋める図では、軸と目盛りの線を消し、数字だけを残す。"""
    ax._exact = "xy"
    ax.spines[["left", "bottom"]].set_position(("outward", 0))
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0, pad=8)
    ax.grid(False)


# ======== 凡例とカラーバー ========
def _legend_anchor(options: dict[str, Any]) -> tuple[float, float] | None:
    """凡例の右下の角を、グラフの枠の右上の角に合わせる。書き手が別の場所を選んだら、何もしない。"""
    return (1, 1) if options["loc"] == "lower right" else None


def _beside(options: dict[str, Any]) -> Axes | None:
    """カラーバーの置き場所。1 つのグラフに添えるときは、グラフと同じ高さにそろえる。

    ほかのとき (複数のグラフに添える、書き手が向きや場所、大きさを選ぶ) は、None を返して matplotlib に任せる。
    """
    # 置き場所を渡すと、matplotlib は大きさや間隔の指定を黙って捨てるので、それらが指定されたときも任せる。
    chosen = {"location", "orientation", "fraction", "shrink", "aspect", "pad", "anchor", "panchor"}
    if isinstance(options.get("ax"), Axes) and not chosen & options.keys():
        # グラフの幅の 4% だけ右に空けて、幅 4% の帯を置く。
        return options["ax"].inset_axes((1.04, 0, 0.04, 1))
    return None


def _trim_colorbar(_: FigureBase, bar: Colorbar) -> None:
    """カラーバーの枠と目盛りの線を消し、数字だけを残す。"""
    bar.outline.set_visible(False)
    bar.ax.spines[["left", "bottom"]].set_position(("outward", 0))
    bar.ax.tick_params(length=0)


# ======== 命令の差し替え ========
customize(Axes, "plot", after=_ring_markers)
customize(Axes, "errorbar", elinewidth=1.5, after=_ring_errorbar)
customize(Axes, "scatter", linewidths=0.75, edgecolors=_point_edge, after=_spread_points)
customize(Axes, "fill_between", linewidth=0)
customize(
    Axes,
    "bar",
    place=3,
    width=0.5,
    edgecolor=_bar_edge,
    linewidth=_bar_edge_width,
    after=_stand_bars,
)
customize(Axes, "barh", place=3, height=0.5)
customize(Axes, "grouped_bar", group_spacing=0.8, bar_spacing=0.06)
Axes.bar_label = _write_values(Axes.bar_label)
customize(Axes, "hist", edgecolor=_hist_edge, linewidth=_hist_edge_width, after=_restore_ticks)
customize(Axes, "boxplot", widths=0.4, after=_hide_ticks)
for _name in ("imshow", "pcolormesh", "contourf"):
    customize(Axes, _name, after=_fill_frame)

# 目標や節目を示す線。
for _name, _end in {"axhline": "right", "axvline": "top"}.items():
    customize(
        Axes,
        _name,
        color="gray-500",
        linewidth=1,
        linestyle="--",
        zorder=1.5,
        after=functools.partial(_set_end, end=_end),
    )

# 期間や範囲を示す帯。
for _name in ("axhspan", "axvspan"):
    customize(Axes, _name, facecolor="gray-50", linewidth=0, zorder=0.4)

# 凡例は、グラフの右上に 1 行で置く。
customize(Axes, "legend", ncols=99, loc="lower right", bbox_to_anchor=_legend_anchor)
customize(FigureBase, "colorbar", place=2, cax=_beside, aspect=28, pad=0.03, after=_trim_colorbar)
