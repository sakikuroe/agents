"""線・棒・面・凡例・カラーバーの既定値と描画後処理を設定するモジュール。

このモジュールを読み込むだけで、matplotlib の各描画メソッドの挙動が figstyle の規約に合わせて
切り替わる。他モジュールとの連携のため、対象のオブジェクトへ次の内部属性を記録する。

    ax._exact         範囲をデータ端へ一致させる軸名 ("x"・"y"・"xy")。axes.py が参照する
    ax._ground        棒グラフの値軸名と `(根元の枠線, 0 の基準線)` の対応辞書。axes.py が参照する
    line._end         端から端まで引く基準線に名前を添える側 ("right" または "top")。parts.py が参照する
    bars._written     棒グラフへ値ラベルを描画済みかを示す真偽値
"""

import re
from collections.abc import Callable, Iterable
from typing import Any

import numpy as np
from matplotlib import category, rcParams
from matplotlib.axes import Axes
from matplotlib.collections import PathCollection
from matplotlib.colorbar import Colorbar
from matplotlib.colors import Normalize
from matplotlib.container import BarContainer
from matplotlib.figure import FigureBase
from matplotlib.lines import Line2D
from matplotlib.markers import MarkerStyle
from matplotlib.text import Annotation
from matplotlib.transforms import Bbox, TransformedBbox

from ._patch import customize
from .theme import text_on_fill


# ======== 棒 ========
def _stand_bars(ax: Axes, bars: BarContainer) -> None:
    """棒グラフの軸を整え、棒が 0 の基準線から直接伸びる見た目に調整する。

    カテゴリ軸の範囲拡張を無効化し、値軸の枠線を非表示にして値軸方向のみ目盛り線を表示する。
    """
    # 棒の向きに応じて、値軸・カテゴリ軸・根元の枠線・値軸の枠線を対応付ける。
    if bars.orientation == "vertical":
        value_axis, category_axis, base_spine, value_spine = "y", "x", "bottom", "left"
        low, high = ax.dataLim.intervaly
        ax.set_xmargin(0.03)
    else:
        value_axis, category_axis, base_spine, value_spine = "x", "y", "left", "bottom"
        low, high = ax.dataLim.intervalx
        ax.set_ymargin(0.03)
    ax._exact = category_axis
    ax.spines[base_spine].set_position(("outward", 0))
    ax.spines[value_spine].set_visible(False)

    # データが 0 をまたぐ場合に備え、0 の位置に基準線を用意して `_ground` へ記録する。
    # 枠線と基準線のどちらを表示するかは、軸範囲確定後に axes.py の `_mark_zero` が切り替える。
    if low <= 0 <= high and not hasattr(ax, "_ground"):
        draw_zero_line = ax.axhline if value_axis == "y" else ax.axvline
        zero_line = draw_zero_line(0, color="gray-600", linewidth=0.75, linestyle="-", zorder=2.5)
        ax._ground = {value_axis: (ax.spines[base_spine], zero_line)}

    # 目盛り線を消し、値軸方向のグリッドのみを有効化する。
    ax.tick_params(length=0)
    ax.grid(False)
    ax.grid(True, axis=value_axis)


def _is_stacked(options: dict[str, Any]) -> bool:
    """`bar` / `barh` のキーワード引数辞書 `options` から、積み上げ棒グラフであるかを判定して返す。

    棒の開始位置 (`bottom` または横棒時の `x`) に 0 以外の値が含まれていれば積み上げとみなす。
    """
    # `barh` は内部で `bar` を呼び出し、棒の開始位置を `x` で渡す。
    start_positions = (
        options.get("x") if options.get("orientation") == "horizontal" else options.get("bottom")
    )
    return start_positions is not None and bool(np.any(start_positions))


def _write_values(
    ax: Axes,
    bars: BarContainer,
    labels: Any = None,
    *,
    original: Callable[..., list[Annotation]] = Axes.bar_label,
    **options: Any,
) -> list[Annotation]:
    """棒グラフへ値ラベルを描画し、生成された `Annotation` のリストを返す。

    `label_type="center"` で棒の内部へ描画する場合は、各棒の塗り色に応じて文字色を白または濃灰へ
    自動調整する。`labels` が省略されており軸上の全棒系列へ値を書き終えた場合は、重複情報を
    省くため値軸の目盛り数値とグリッドを非表示にする。
    """
    # 棒の外側へ書く場合は、背後のグリッド線が文字を横切らないよう白い下地を敷く。
    is_centered = options.get("label_type") == "center"
    options = {"fontsize": 11, "padding": 0 if is_centered else 3, **options}
    if not is_centered:
        options.setdefault("bbox", {"facecolor": "white", "pad": 0})
    annotations = original(ax, bars, labels, **options)

    # 棒の中央に書く文字で色が未指定の場合は、各棒の輝度に合わせて判読しやすい文字色を選ぶ。
    if is_centered and "color" not in options:
        for annotation, bar in zip(annotations, bars):
            annotation.set_color(text_on_fill(bar.get_facecolor()))

    # 利用者が `labels` を渡した場合は任意の語句の可能性があるため、記号置換も値軸消去も行わない。
    if labels is None:
        for annotation in annotations:
            # 数値先頭の ASCII ハイフンをタイポグラフィ上のマイナス記号 (U+2212) へ置換する。
            annotation.set_text(re.sub(r"^-(?=\d)", "\N{MINUS SIGN}", annotation.get_text()))
        bars._written = True
        if all(getattr(container, "_written", False) for container in ax.containers):
            value_axis = "y" if bars.orientation == "vertical" else "x"
            ax.grid(False)
            ax.tick_params(axis=value_axis, labelleft=False, labelbottom=False)
    return annotations


# ======== 線と点 ========
class _Loose(TransformedBbox):
    """グラフ枠の四方を 5bp 外側へ拡張したクリップ領域。軸の端にある点の欠けを防ぐ。"""

    def __init__(self, ax: Axes) -> None:
        """`ax` の枠を基準とするクリップ領域を作成する。"""
        super().__init__(Bbox.unit(), ax.transAxes)
        # 1/72 インチ (1bp) あたりの画素数。
        self._px_per_pt = ax.get_figure(root=True).dpi / 72

    def get_points(self) -> np.ndarray:
        """左下と右上の 2 点の座標 (単位は画素) を、元の枠から 5bp ずつ外側へ広げて返す。"""
        # 行 0 が左下 `(x0, y0)`、行 1 が右上 `(x1, y1)` のため、左下を負方向・右上を正方向へずらす。
        return super().get_points() + np.array([[-5], [5]]) * self._px_per_pt


def _ring_markers(ax: Axes, lines: Iterable[Line2D]) -> None:
    """マーカーを持つ各折れ線について、クリップ領域を広げ、塗りつぶしマーカーへ白い縁取りを付与する。"""
    for line in lines:
        if line.get_marker() in ("None", "none", "", " ", None):
            continue
        line.set_clip_box(_Loose(ax))
        # 縁色が線色と異なる場合は利用者が明示的に縁色を指定しているため上書きしない。
        if (
            MarkerStyle(line.get_marker()).is_filled()
            and line.get_markeredgecolor() == line.get_color()
        ):
            line.set(markeredgecolor="white", markeredgewidth=0.75)


def _spread_points(ax: Axes, points: PathCollection) -> None:
    """散布図の点群に対しクリップ領域を広げ、数値軸どうしの散布図では縦横両方向のグリッドを表示する。"""
    points.set_clip_box(_Loose(ax))
    # カテゴリ軸を含む場合は棒グラフやドットプロットに準じて既定のグリッド設定を維持する。
    if not any(isinstance(axis.units, category.UnitData) for axis in (ax.xaxis, ax.yaxis)):
        ax.grid(True)


# ======== 面 ========
def _fill_frame(ax: Axes, _: Any) -> None:
    """ヒートマップや等高線図など面で埋めるグラフで、軸線・目盛り線・グリッドを非表示にする。"""
    ax._exact = "xy"
    ax.spines[["left", "bottom"]].set_position(("outward", 0))
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0, pad=8)
    ax.grid(False)


class _ZeroCentered(Normalize):
    """0 が配色の中央となるように、色を割り当てる値の範囲をデータから決める変換。"""

    def autoscale_None(self, A: Any) -> None:
        """データ `A` の絶対値の最大を範囲の両端とする。片端でも指定済みの場合は標準の処理に従う。"""
        is_unset = self.vmin is None and self.vmax is None
        super().autoscale_None(A)
        if is_unset and self.scaled():
            # 値がすべて 0 の場合は、範囲の幅が 0 になると端の色で塗られるため、両端を ±1 とする。
            bound = max(abs(self.vmin), abs(self.vmax)) or 1
            self.vmin, self.vmax = -bound, bound


def _center_diverging(options: dict[str, Any]) -> _ZeroCentered | None:
    """発散配色 `diverging` で範囲が未指定の場合に、0 を中央の色とする変換を返す。"""
    cmap = options.get("cmap")
    is_diverging = getattr(cmap, "name", cmap) in ("diverging", "diverging_r")
    has_range = options.get("vmin") is not None or options.get("vmax") is not None
    return _ZeroCentered() if is_diverging and not has_range else None


# ======== 凡例とカラーバー ========
def _beside(options: dict[str, Any]) -> Axes | None:
    """カラーバー配置用の `Axes` を返す。対象が単一の `Axes` で配置指定がない場合のみ生成する。

    複数の `Axes` に添える場合や、利用者が向き・位置・大きさ・間隔のいずれかを指定した場合は
    None を返し、matplotlib の既定配置へ委ねる。
    """
    # `cax` を渡すと matplotlib は大きさや間隔に関する引数を黙って無視するため、指定時は委ねる。
    layout_options = {
        "location",
        "orientation",
        "fraction",
        "shrink",
        "aspect",
        "pad",
        "anchor",
        "panchor",
    }
    if isinstance(options.get("ax"), Axes) and not layout_options & options.keys():
        # グラフ幅の 4% だけ右側へ空け、幅 4%・グラフと同一高さの軸を挿入する。
        return options["ax"].inset_axes((1.04, 0, 0.04, 1))
    return None


def _trim_colorbar(_: FigureBase, colorbar: Colorbar) -> None:
    """カラーバーの外枠と目盛り線を非表示にし、目盛り数値のみを残す。"""
    colorbar.outline.set_visible(False)
    colorbar.ax.spines[["left", "bottom"]].set_position(("outward", 0))
    colorbar.ax.tick_params(length=0)


# ======== メソッドの差し替え ========
customize(Axes, "plot", after=_ring_markers)
# `errorbar` の戻り値タプル先頭がデータ点を結ぶ Line2D (未描画時は None) である。
customize(
    Axes,
    "errorbar",
    elinewidth=1.5,
    after=lambda ax, container: _ring_markers(ax, [line for line in container[:1] if line]),
)
# 塗りつぶしマーカーには白い縁取りを付けるが、`x` や `+` など線のみのマーカーでは本体色となるため変更しない。
customize(
    Axes,
    "scatter",
    linewidths=0.75,
    edgecolors=lambda options: (
        "white" if MarkerStyle(options.get("marker") or "o").is_filled() else None
    ),
    after=_spread_points,
)
customize(Axes, "fill_between", linewidth=0)
# 積み上げ棒グラフでは棒どうしの境界を識別しやすいよう、白い境界線を引く。
customize(
    Axes,
    "bar",
    width=0.5,
    edgecolor=lambda options: "white" if _is_stacked(options) else None,
    linewidth=lambda options: 1 if _is_stacked(options) else None,
    after=_stand_bars,
)
customize(Axes, "barh", height=0.5)
customize(Axes, "grouped_bar", group_spacing=0.8, bar_spacing=0.06)
Axes.bar_label = _write_values
# ヒストグラムの棒は白い境界線で区切るが、輪郭線のみ描く `step` では白線が背景に紛れるため
# 線色を変更せず折れ線と同じ線幅を用いる。また `hist` 内部の `bar` 呼び出しで消された横軸目盛り線を復元する。
customize(
    Axes,
    "hist",
    edgecolor=lambda options: None if options.get("histtype") == "step" else "white",
    linewidth=lambda options: (
        rcParams["lines.linewidth"] if options.get("histtype") == "step" else 1
    ),
    after=lambda ax, _: ax.tick_params(axis="x", length=4),
)
# 箱ひげ図の横軸にはカテゴリ名が並ぶため目盛り線を非表示にする。
customize(Axes, "boxplot", widths=0.4, after=lambda ax, _: ax.tick_params(axis="x", length=0))
for _method_name in ("imshow", "pcolormesh", "contourf"):
    customize(Axes, _method_name, after=_fill_frame)
# 値を色で表すメソッドでは、発散配色の中央の色を 0 に合わせる。
for _method_name in (
    "contour",
    "contourf",
    "hexbin",
    "imshow",
    "pcolor",
    "pcolormesh",
    "scatter",
    "tricontour",
    "tricontourf",
    "tripcolor",
):
    customize(Axes, _method_name, norm=_center_diverging)

# 目標や節目を示す補助線は灰色の破線とし、`name_lines` がラベル位置を判別できるよう `_end` を付与する。
for _method_name, _label_side in {"axhline": "right", "axvline": "top"}.items():
    customize(
        Axes,
        _method_name,
        color="gray-500",
        linewidth=1,
        linestyle="--",
        zorder=1.5,
        after=lambda _, line, side=_label_side: setattr(line, "_end", side),
    )

# 期間や許容範囲を示す帯は背景の淡い灰色で描画する。
for _method_name in ("axhspan", "axvspan"):
    customize(Axes, _method_name, facecolor="gray-50", linewidth=0, zorder=0.4)

# 凡例はグラフ枠右上の直上へ横 1 行 (実質上限なしの 99 列) で配置する。利用者が別位置を指定した場合は合わせない。
customize(
    Axes,
    "legend",
    ncols=99,
    loc="lower right",
    bbox_to_anchor=lambda options: (1, 1) if options["loc"] == "lower right" else None,
)
customize(FigureBase, "colorbar", cax=_beside, aspect=28, pad=0.03, after=_trim_colorbar)
