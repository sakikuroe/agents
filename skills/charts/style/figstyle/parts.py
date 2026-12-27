"""書き手が呼ぶ部品。線の名前、マスの値、表、構成比の輪、点に添える文字、矢印、平面。

長さと文字の大きさの単位は、断りがなければ 1/72 インチ。
"""

from collections.abc import Callable, Iterable
from typing import Any

import numpy as np
from matplotlib import colors, patches, patheffects
from matplotlib.artist import Artist
from matplotlib.axes import Axes
from matplotlib.backend_bases import RendererBase
from matplotlib.collections import QuadMesh
from matplotlib.lines import Line2D
from matplotlib.text import Annotation, Text
from matplotlib.transforms import IdentityTransform

from .theme import GRAYS, HUES, blend, current, text_on_fill


# ======== 部品に共通の道具 ========
def _ink(color: Any) -> str:
    """その色の線や面に添える文字の色。白い地の上で読みやすいように、同じ色の濃い段階を使う。

    テーマにない色と灰色には、gray-600 を使う。
    """
    code = colors.to_hex(color).upper()
    for steps in HUES.values():
        if code in steps:
            return steps[3]
    return GRAYS[600]


class _Placed(Annotation):
    """描く直前に place を呼び、軸の範囲と図の大きさが決まってから置き場所を決める文字。

    place は、文字の xy (指す点) と xyann (指す点からのずれ) を書き換える関数。
    """

    def __init__(self, text: str, place: Callable[[], None], **options: Any) -> None:
        """位置を仮に決めて、文字を作る。options は、matplotlib の Annotation に渡す。"""
        super().__init__(
            text,
            (0, 0),
            xytext=(0, 0),
            textcoords="offset points",
            fontsize=11,
            annotation_clip=False,
            clip_on=False,
            **{"va": "center", **options},
        )
        # これがないと、対数の軸で範囲の外と見なされ、余白が取られない。
        self.set_transform(IdentityTransform())
        self.place = place

    def update_positions(self, renderer: RendererBase) -> None:
        """置き場所を決めてから、元の処理をする。"""
        self.place()
        super().update_positions(renderer)


def _spread(positions: Iterable[float], gap: float) -> np.ndarray:
    """positions の間隔が gap より狭いところだけを、なるべく動かさずに広げる。結果の並びは、positions と同じ。"""
    order = np.argsort(positions)
    spaced = np.array(positions, float)[order]

    # 足りない分を、隣り合う 2 つに半分ずつ分けて動かす。動かすと別の隣に近づくので、足りるまで繰り返す。
    for _ in range(200):
        lack = np.clip(gap - np.diff(spaced), 0, None)
        if not lack.any():
            break
        spaced[:-1] -= lack / 2
        spaced[1:] += lack / 2

    # order は「小さい順の何番目に、元のどれが来たか」なので、もう一度並べ替えると、元の並びに戻る。
    return spaced[np.argsort(order)]


# ======== 線の名前 ========
def name_lines(ax: Axes, gap: float = 10) -> list[Annotation]:
    """plot や axhline、axvline に label で付けた名前を、凡例の代わりに、それぞれの線の端に書く。

    名前は線の右に置き、縦に引いた axvline では上に置く。端が近い線どうしは名前を上下にずらし、細い線でつなぐ。
    色の付いた線が 1 本だけなら、主役として名前を太字にする。

    gap は、線の右端と名前の間の空き。戻り値は書いた名前で、右に置いたもの、上に置いたものの順に並ぶ。
    """
    # label を付けていない線には、matplotlib が、_ で始まる名前を付けている。
    named = [line for line in ax.get_lines() if not line.get_label().startswith("_")]
    rising = [line for line in named if getattr(line, "_end", "") == "top"]
    others = [line for line in named if line not in rising]
    return _name_right(ax, others, gap) + [_name_top(ax, line) for line in rising]


def _name_right(ax: Axes, lines: list[Line2D], gap: float) -> list[Annotation]:
    """線の名前を、線の右端の右に書く。"""
    inks = [_ink(line.get_color()) for line in lines]
    colored = [ink for ink in inks if ink != GRAYS[600]]
    names = []

    def place() -> None:
        """名前どうしの間隔を 14 以上にする。線の端からずれた名前だけ、線の端とつなぐ。"""
        ends = [_last_point(line) for line in lines]
        heights = ax.transData.transform(ends)[:, 1] * 72 / ax.get_figure(root=True).dpi
        for name, end, shift in zip(names, ends, _spread(heights, 14) - heights):
            name.xy, name.xyann = end, (gap, shift)
            name.arrow_patch.set_visible(abs(shift) > 1)

    for line, ink in zip(lines, inks):
        is_main = len(lines) > 1 and colored == [ink]
        leader = {
            "arrowstyle": "-",
            "color": line.get_color(),
            "linewidth": 0.75,
            "shrinkA": 1,
            "shrinkB": 2,
            "relpos": (0, 0.5),
        }
        name = _Placed(
            line.get_label(),
            place,
            color=ink,
            arrowprops=leader,
            weight="bold" if is_main else "normal",
        )
        names.append(ax.add_artist(name))
    return names


def _name_top(ax: Axes, line: Line2D) -> Annotation:
    """縦に引いた線の名前を、線の上に書く。"""

    def place() -> None:
        """名前を、線の上端から 6 だけ上に置く。"""
        name.xy, name.xyann = _last_point(line), (0, 6)

    ink = _ink(line.get_color())
    name = _Placed(line.get_label(), place, color=ink, ha="center", va="baseline")
    return ax.add_artist(name)


def _last_point(line: Line2D) -> Any:
    """線の点のうち、軸の範囲に入っている最後のもの。axhline と axvline では、軸の端。

    範囲に入っている点がなければ、最後の点を返す。
    """
    end = getattr(line, "_end", None)
    if end == "right":
        return line.axes.get_xlim()[1], line.get_ydata()[0]
    if end == "top":
        return line.get_xdata()[0], line.axes.get_ylim()[1]

    # 範囲の端にある点が、計算の誤差で外れないように、範囲の大きさの 1e-9 倍だけ余裕を持たせる。
    points, view = line.get_xydata(), line.axes.viewLim
    slack = 1e-9 * np.abs(view.size)
    inside = np.all((points >= view.min - slack) & (points <= view.max + slack), axis=1)
    return points[inside][-1] if inside.any() else points[-1]


# ======== マスの値 ========
def cell_label(cells: QuadMesh, form: Any = "{:.0f}") -> list[Text]:
    """pcolormesh で描いた表の、それぞれのマスに値を書く。文字は、マスの色に合わせて白か黒にする。

    form は、値の書式。値の代わりに言葉を書くときは、form に、マスと同じ並びの文字の表を渡す。戻り値は書いた文字で、
    表の行ごとに並ぶ。
    """
    values = cells.get_array()
    if isinstance(form, str):
        words = [form.format(value) for value in values.flat]
    else:
        words = np.ravel(form)

    # 向かい合う 2 つの角の真ん中が、マスの中心。
    corners = cells.get_coordinates()
    middles = (corners[:-1, :-1] + corners[1:, 1:]) / 2

    texts = []
    for (at, value), word in zip(np.ndenumerate(values), words):
        ink = text_on_fill(cells.to_rgba(value))
        x, y = middles[at]
        texts.append(cells.axes.text(x, y, word, ha="center", va="center", fontsize=11, color=ink))
    return texts


# ======== 表 ========
def table(
    ax: Axes,
    rows: Iterable[Iterable[str]],
    header: Iterable[str] = (),
    align: str = "",
    total: bool = False,
    highlight: dict[tuple[int, int], str] | None = None,
) -> list[list[Text]]:
    """グラフと並べる表を、ax の場所に書く。上から i 番目の行の中心が y = i、見出しの行の中心が y = -1 になる。

    align は列ごとの寄せ方で、"lrr" のように書く。省くと、1 列目が左寄せ、ほかの列が右寄せになる。total が真なら、
    最後の行を合計として書く。highlight は目立たせるマスで、{(行, 列): 色} の形で渡す。

    ax がほかのグラフと y 軸を共有していれば、行の高さはグラフの目盛りに合い、行の線はグラフまで通る。共有して
    いなければ、行の高さは 35 になり、入りきらないときだけ詰まる。戻り値は書いた文字で、行ごとに並ぶ。
    """
    rows, header, highlight = [list(row) for row in rows], list(header), highlight or {}
    align = align or "l" + "r" * (len(rows[0]) - 1)
    last = len(rows) - 1
    top, bottom = -1.5 if header else -0.5, last + 0.5
    together = ax.get_shared_y_axes().get_siblings(ax)
    ax.set_axis_off()
    ax.set(xlim=(0, 1), ylim=(bottom, top))
    if len(together) > 1:
        # 行の線がグラフの点や棒の奥を通るように、表を先に描き、グラフの白い地を消す。
        ax.set_zorder(-1)
        for other in together:
            other.patch.set_visible(False)

    def write(word: str, row: int, column: int, size: float, bold: bool, drop: float) -> Text:
        """マスの端から 9.8 だけ内側に文字を書く。drop は、行の中心から文字の基準線までの長さ。"""
        side = align[column]
        return ax.annotate(
            word,
            (0, row),
            xytext=({"l": 9.8, "c": 0, "r": -9.8}[side], -drop),
            textcoords="offset points",
            ha={"l": "left", "c": "center", "r": "right"}[side],
            fontsize=size,
            weight="bold" if bold else "normal",
            color="gray-900",
            annotation_clip=False,
            in_layout=False,
        )

    texts = [
        [
            write(word, i, j, 11, (i, j) in highlight or (total and i == last), 4)
            for j, word in enumerate(row)
        ]
        for i, row in enumerate(rows)
    ]
    # 見出しは字の間を少し広げ、行数が違うときは下の行をそろえる。
    spacing = r"\addfontfeatures{LetterSpace=3}"
    extra = max((word.count("\n") for word in header), default=0)
    names = [
        write(spacing + word.replace("\n", "\n" + spacing), -1, j, 10, True, 3.6 + 6 * extra)
        for j, word in enumerate(header)
    ]

    shades = dict.fromkeys(range(1, last + 1), 200)
    if total:
        shades[last] = 300
    if header:
        shades[0] = 500
    shades = {row - 0.5: shade for row, shade in shades.items()} | {top: 900, bottom: 900}
    options = {"linewidth": 0.75, "clip_on": False, "in_layout": False, "zorder": 1}
    lines = [
        ax.add_artist(Line2D([], [], color=GRAYS[shade], **options))
        for shade in shades.values()
    ]
    areas = {
        (i, j): ax.add_patch(
            patches.Rectangle((0, i - 0.5), 1, 1, facecolor=color, linewidth=0, clip_on=False)
        )
        for (i, j), color in highlight.items()
    }

    def place(renderer: RendererBase) -> None:
        """軸の大きさと文字の幅から、列の幅を決める。軸の幅が余るときは、どの列も同じ割合で広げる。"""
        unit = ax.get_figure(root=True).dpi / 72
        columns = zip(*texts, *([names] if names else []))
        widths = [
            max(text.get_window_extent(renderer).width for text in column) + 2 * 9.8 * unit
            for column in columns
        ]
        edges = np.cumsum([0, *widths]) / min(sum(widths), ax.bbox.width)
        for row in [*texts, names]:
            for j, text in enumerate(row):
                share = {"l": 0, "c": 0.5, "r": 1}[align[j]]
                text.xy = edges[j] + share * (edges[j + 1] - edges[j]), text.xy[1]
        for (_, j), area in areas.items():
            area.set(x=edges[j], width=edges[j + 1] - edges[j])

        if len(together) == 1:
            height = ax.bbox.height / unit
            ax.set_ylim(top + max(bottom - top, height / 35), top)
        ends = [(other.bbox.x0, other.bbox.x1) for other in together]
        left = (min(start for start, _ in ends) - ax.bbox.x0) / ax.bbox.width
        right = (max(end for _, end in ends) - ax.bbox.x0) / ax.bbox.width
        for line, y in zip(lines, shades):
            line.set_data([left, max(right, edges[-1])], [y, y])

    ax.add_artist(_BeforeDrawing(place))
    return texts


class _BeforeDrawing(Artist):
    """軸の中のほかのものを描く直前に、act を呼ぶだけの、見えない部品。"""

    zorder = -1

    def __init__(self, act: Callable[[RendererBase], None]) -> None:
        """act は、描く道具を受け取る関数。"""
        super().__init__()
        self.act = act
        self.set_in_layout(False)

    def draw(self, renderer: RendererBase) -> None:
        """act を呼ぶ。"""
        self.act(renderer)


# ======== 構成比の輪 ========
def donut(
    ax: Axes, parts: dict[str, float], main: str, color: str = "blue", form: str = "{:.0%}"
) -> list[patches.Wedge]:
    """構成比を輪で表す。parts は名前と値の辞書で、12 時から時計回りに、書いた順に並べる。

    主役の main だけに色を付けて、割合を中央に大きく書く。残りは灰色にして、名前と割合を輪の外に書く。

    form は、割合 (0 から 1) の書式。戻り値は輪を作る扇形で、parts と同じ順に並ぶ。
    """
    share = {name: value / sum(parts.values()) for name, value in parts.items()}

    # 主役でないものは、gray-400 から gray-200 までを等間隔に分けた灰色にする。
    shades = blend((GRAYS[400], GRAYS[200]), (0, 1))
    grays = iter([shades[int(at)] for at in np.linspace(0, 255, len(parts) - 1)])
    wedges, _ = ax.pie(
        share.values(),
        startangle=90,
        counterclock=False,
        colors=[color if name == main else next(grays) for name in share],
        wedgeprops={"width": 0.32, "edgecolor": "white", "linewidth": 1.5},
    )
    ax.set(xlim=(-1, 1), ylim=(-1, 1))

    # 輪の中央に、主役の割合と、その下に名前を書く。
    ax.annotate(
        form.format(share[main]),
        (0, 0),
        xytext=(0, -3),
        textcoords="offset points",
        ha="center",
        va="baseline",
        fontsize=28,
        weight="bold",
        color=color,
    )
    ax.annotate(
        main,
        (0, 0),
        xytext=(0, -12),
        textcoords="offset points",
        ha="center",
        va="top",
        fontsize=13,
    )

    # 残りの名前は、輪の右と左に分け、それぞれ 1 列にそろえる。
    others = [
        (f"{name} {form.format(share[name])}", wedge)
        for name, wedge in zip(share, wedges)
        if name != main
    ]
    for side in (1, -1):
        group = [(text, wedge) for text, wedge in others if np.cos(_middle_angle(wedge)) * side > 0]
        _name_wedges(ax, group, side)
    return wedges


def _middle_angle(wedge: patches.Wedge) -> float:
    """扇形の中央の向き (ラジアン)。"""
    return np.radians(wedge.theta1 + wedge.theta2) / 2


def _name_wedges(ax: Axes, group: list[tuple[str, patches.Wedge]], side: int) -> None:
    """輪の片側に、扇形の名前を 1 列に並べ、扇形と線でつなぐ。

    group は書く文字と扇形の組。side は、右なら 1、左なら -1。輪の中心は原点で、外側の半径は 1。
    """
    names, leaders = [], []

    def place() -> None:
        """名前を、扇形の高さの近くに、間隔を 16 以上空けて置く。"""
        # 間隔を 1/72 インチで決めるために、輪の半径の長さ (unit) を掛け、広げた後で元に戻す。
        pixels = np.diff(ax.transData.transform([(0, 0), (0, 1)])[:, 1])[0]
        unit = pixels * 72 / ax.get_figure(root=True).dpi
        middles = np.array([1.1 * np.sin(_middle_angle(wedge)) for _, wedge in group])
        heights = _spread(middles * unit, 16) / unit

        # 線は、輪から外へ短く出て、名前の高さで水平に折れる。
        for (_, wedge), name, leader, y in zip(group, names, leaders, heights):
            angle, bend = _find_bend(wedge, y)
            leader.set_data(
                [np.cos(angle), bend * np.cos(angle), 1.2 * side],
                [np.sin(angle), bend * np.sin(angle), y],
            )
            name.xy, name.xyann = (1.2 * side, y), (4 * side, 0)

    for text, _ in group:
        # 線の、輪に触れる側の端にだけ、小さな丸を付ける。
        leaders += ax.plot(
            [],
            [],
            "o-",
            color="gray-500",
            linewidth=0.75,
            markersize=2.5,
            markevery=[0],
            markeredgewidth=0,
            clip_on=False,
            zorder=4,
        )
        align = "left" if side > 0 else "right"
        names.append(ax.add_artist(_Placed(text, place, color="gray-700", ha=align)))


def _find_bend(wedge: patches.Wedge, y: float) -> tuple[float, float]:
    """輪の中心からまっすぐ外へ出た線が、名前の高さ y で折れる点を選ぶ。

    戻り値は、線の向き (ラジアン) と、中心から折れる点までの距離。
    """
    # 扇形の両端の 1 割ずつを除いた、161 通りの向きを試す。
    angles = np.radians(np.linspace(wedge.theta1, wedge.theta2, 201)[20:-20])

    # それぞれの向きで、高さ y に届く距離を求める。0 で割らないように、水平に近い向きの分母は 1e-6 にする。
    rises = np.sin(angles)
    reach = y / np.where(np.abs(rises) > 1e-6, rises, 1e-6)

    # 距離が 1.1 に最も近い向きを選ぶ。差がほとんどなければ、扇形の中央に近い向きにする。
    best = np.argmin(np.abs(reach - 1.1) + 1e-3 * np.abs(angles - angles.mean()))
    return angles[best], np.clip(reach[best], 1.04, 1.3)


# ======== 文字、矢印、平面 ========
def label(
    ax: Axes,
    text: str,
    at: Any,
    side: str = "right",
    color: str = "gray-600",
    gap: float = 6,
    **options: Any,
) -> Annotation:
    """点 at のそばに文字を置く。side は文字を置く側で、"above left" のように 2 つ書くと斜めになる。

    gap は点と文字の間の空き。文字は、読みやすいように、指定した色の濃い段階で書く。options は、matplotlib の
    annotate に渡す。
    """
    x = ("right" in side) - ("left" in side)
    y = ("above" in side) - ("below" in side)
    return ax.annotate(
        text,
        at,
        xytext=(x * gap, y * gap),
        textcoords="offset points",
        fontsize=options.pop("fontsize", 11),
        color=_ink(color) if color in HUES else color,
        ha={1: "left", 0: "center", -1: "right"}[x],
        va={1: "bottom", 0: "center", -1: "top"}[y],
        **options,
    )


def arrow(
    ax: Axes,
    start: Any,
    end: Any,
    color: str = "gray-900",
    width: float = 2,
    halo: float = 0,
    **options: Any,
) -> patches.FancyArrowPatch:
    """start から end へ矢印を引く。座標は、どちらもグラフの目盛りで書く。

    width は線の太さで、矢尻の大きさも一緒に変わる。halo は矢印の両側に付ける白い縁の太さで、色の付いた面の上に
    引くときに使う。options は、matplotlib の FancyArrowPatch に渡す。
    """
    # 塗りつぶした矢尻 (-|>) は角を立て、線だけの矢尻 (->) は丸める。
    if "|" in current["head"]:
        ends = {"capstyle": "butt", "joinstyle": "miter"}
    else:
        ends = {"capstyle": "round", "joinstyle": "round"}
    if halo:
        edge = patheffects.withStroke(linewidth=width + 2 * halo, foreground="white")
        options["path_effects"] = [edge]
    return ax.add_patch(
        patches.FancyArrowPatch(
            start,
            end,
            arrowstyle=current["head"],
            mutation_scale=4 + 2.5 * width,
            color=color,
            linewidth=width,
            shrinkA=0,
            shrinkB=0,
            **ends,
            zorder=options.pop("zorder", 3),
            **options,
        )
    )


def plane(ax: Axes, radius: float) -> Axes:
    """ベクトルや図形を描くための平面にする。縦横の縮尺をそろえ、目盛りの代わりに原点を通る軸を引く。

    radius は、原点から上下左右の端までの長さを、グラフの目盛りで書いたもの。戻り値は、渡した ax。
    """
    ax.set(xlim=(-radius, radius), ylim=(-radius, radius), aspect="equal", xticks=[], yticks=[])
    ax.spines[:].set_visible(False)
    for draw in (ax.axhline, ax.axvline):
        draw(0, color="gray-300", linewidth=0.75, linestyle="-", zorder=0.5)
    return ax
