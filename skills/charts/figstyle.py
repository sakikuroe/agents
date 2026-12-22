"""figstyle: 共通のデザインでグラフを描くための matplotlib の設定と、小さな部品。

import するだけで、以後の matplotlib の既定の見た目が変わる。色は、どの命令でも名前で指定できる。

    blue, red, amber, yellow, green, purple, rose    主役に使う色
    blue-light, blue-mid, blue-main, blue-deep       同じ色の 4 段階 (淡い順)。blue と blue-main は同じ
    gray-50 から gray-900                            土台の灰色

面の色で値を表すときの colormap は 3 つある。

    sequential    青から緑を経て黄へ明るくなる (既定)
    alert         淡い黄から濃い赤へ、警戒すべき値ほど濃くなる
    diverging     0 を境に、青と赤に分かれる

use("business") と書くと、以後の色が business テーマのものに替わる。名前と使い方は変わらない。
"""

import datetime
import functools
import re

import matplotlib
import numpy as np
from matplotlib import category, colors, cycler, dates, patches, units
from matplotlib.axes import Axes
from matplotlib.axis import Axis, YAxis
from matplotlib.figure import FigureBase
from matplotlib.gridspec import GridSpecBase
from matplotlib.markers import MarkerStyle
from matplotlib.scale import LinearScale
from matplotlib.text import Annotation, Text
from matplotlib.ticker import AutoLocator, ScalarFormatter
from matplotlib.transforms import Bbox, IdentityTransform, TransformedBbox

# ======== 色 ========
# テーマごとの色。grays は灰色、hues は色ごとの 4 段階 (淡 light・中 mid・主 main・濃 deep)、cycle は系列に使う順、
# sequence は colormap の sequential が等間隔に通る色、head は arrow の矢尻の形
THEMES = {
    "standard": dict(
        grays="F6F7F9 EAEEF2 D5DCE4 C3CCD6 858E9A 676A70 4F5257 373B42 2A2B2E 1C1B19",
        hues=dict(blue="E3F1FB 92C4E6 2374AB 1D618F", red="FEEEED F7B7B8 CB3A3D 97292B", amber="FFF2E5 FCCA99 F49938 8A491A",
                  yellow="FFF8DE FAE194 F5CD53 7C5D19", green="E7F8F0 96DBBD 218660 146246",
                  purple="F4F0FD CFBDF3 7F59C1 5E3F96", rose="FCEFF5 F4B6D3 C64086 912A62"),
        cycle=("blue", "red", "amber", "green", "purple"),
        # sequence は、blue-deep から green-mid を経て yellow へ、濁った色を通らないように埋めたもの
        sequence="1D618F 2370A3 3583AF 4E99B4 66AFB8 7EC5BB 95D7B9 AADBA7 C2D98E DBD472 F5CD53", head="->,head_length=0.5,head_width=0.5"),
    "business": dict(
        grays="F7F7F7 EDEEEF DADBDD C9CBCD 8B8D90 696A6B 515253 3A3B3C 2A2B2C 1B1B1B",
        hues=dict(blue="E7EDF6 7D9CC5 1A3D6C 0D2B52", red="F8E9E7 DC938D AE2E2C 7F201F", amber="F9EEE0 E6C08D C98E3D 71481D",
                  yellow="FAF3DF EDD696 DDB95E 6F571E", green="E6F2ED 89BDA8 216650 134737",
                  purple="EEEBF4 B1A0CA 5B407F 422C5F", rose="F7EAEE D99BB2 993961 702646"),
        cycle=("blue", "blue-mid", "amber", "green", "gray-300"),  # 赤は、悪化や危険を示すときのために空けておく
        sequence="0D2B52 193C6A 234F76 2E6380 3B778A 508C93 669F9C 7DB2A4 9BC4A4 C2D09C EDD696", head="-|>,head_length=0.8,head_width=0.33"),
}
GRAYS, HUES, _theme = {}, {}, {}  # 今のテーマの色と設定。use が中身を入れ替える


def use(theme="standard"):
    """テーマを選ぶ。色は描くときに決まるので、プログラムの最初に 1 回だけ呼ぶ。"""
    if theme not in THEMES:
        raise ValueError(f"unknown theme {theme!r} (choose from {', '.join(THEMES)})")
    _theme.update(THEMES[theme])
    GRAYS.update(zip((50, 100, 200, 300, 400, 500, 600, 700, 800, 900), _codes(_theme["grays"])))
    HUES.update({hue: _codes(steps) for hue, steps in _theme["hues"].items()})
    names = {f"gray-{step}": value for step, value in GRAYS.items()}
    for hue, steps in HUES.items():
        names |= {f"{hue}-{step}": value for step, value in zip(("light", "mid", "main", "deep"), steps)}
        names[hue] = steps[2]
    # matplotlib がもともと持つ名前 (red や "k" など) も、このデザインの色に置き換える
    names |= {"gray": GRAYS[600], "grey": GRAYS[600], "orange": names["amber"], "black": GRAYS[900], "k": GRAYS[900],
              "b": names["blue"], "r": names["red"], "g": names["green"], "y": names["yellow"]}
    for name, value in names.items():  # まとめて update すると、matplotlib が覚えている古い色が残る
        colors.get_named_colors_mapping()[name] = value

    light, mid, main, deep = range(4)
    alert = HUES["yellow"][light], HUES["amber"][mid], HUES["amber"][main], HUES["red"][main], HUES["red"][deep]
    for name, steps in {"sequential": _blend(_codes(_theme["sequence"]), np.linspace(0, 1, 11)), "alert": _blend(alert, (0, 0.2, 0.45, 0.8, 1)),
                        "diverging": (*HUES["blue"][:light:-1], GRAYS[50], *HUES["red"][mid:])}.items():
        shades = colors.LinearSegmentedColormap.from_list(name, steps)
        for shade in (shades, shades.reversed()):  # 名前の後ろに _r を付けると、向きが逆になる
            matplotlib.colormaps.unregister(shade.name)
            matplotlib.colormaps.register(shade)
    matplotlib.rcParams["legend.labelcolor"] = GRAYS[700]  # この設定だけは、色の名前を受け付けない
    matplotlib.rcParams["axes.prop_cycle"] = cycler(color=[names[name] for name in _theme["cycle"]])


def _codes(text) -> tuple:
    return tuple(f"#{code}" for code in text.split())


def _blend(steps, at) -> list:
    """steps の色の間を、見た目の変わり方が一定になる色空間 (OKLab) で埋める。at は steps の各色を置く位置。"""
    to_cone = np.array([[0.41222, 0.53633, 0.05145], [0.21190, 0.68070, 0.10740], [0.08830, 0.28172, 0.62998]])
    to_lab = np.array([[0.21045, 0.79362, -0.00407], [1.97800, -2.42859, 0.45059], [0.02590, 0.78277, -0.80868]])
    rgb = np.array([colors.to_rgb(step) for step in steps])
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    lab = np.cbrt(linear @ to_cone.T) @ to_lab.T
    lab = np.transpose([np.interp(np.linspace(0, 1, 256), at, channel) for channel in lab.T])
    linear = np.clip((lab @ np.linalg.inv(to_lab).T) ** 3 @ np.linalg.inv(to_cone).T, 0, 1)
    return list(np.where(linear <= 0.0031308, 12.92 * linear, 1.055 * linear ** (1 / 2.4) - 0.055))


use()

# ======== 既定の見た目 ========
# 長さと文字の大きさの単位は、どれも 1/72 インチ。色は、テーマを替えても付いてくるように、名前で書く
matplotlib.use("pgf")
matplotlib.rcParams.update({
    "figure.figsize": (4.8, 3.2), "figure.constrained_layout.use": True,
    "figure.constrained_layout.h_pad": 6 / 72, "figure.constrained_layout.w_pad": 6 / 72,
    "figure.constrained_layout.wspace": 0.06, "figure.constrained_layout.hspace": 0.06,
    "font.family": "sans-serif", "font.sans-serif": ["Tsubura Sans R00"], "font.size": 13, "text.color": "gray-900",
    "axes.titlesize": 13, "axes.titleweight": "bold", "axes.titlelocation": "left", "axes.titlepad": 12,
    "figure.titlesize": 16, "figure.titleweight": "bold",
    "axes.labelsize": 11, "axes.labelcolor": "gray-900", "axes.labelpad": 6,
    "xtick.labelsize": 11, "ytick.labelsize": 11, "xtick.labelcolor": "gray-700", "ytick.labelcolor": "gray-700",
    "xtick.color": "gray-600", "ytick.color": "gray-600", "xtick.major.width": 0.75, "ytick.major.width": 0.75,
    "xtick.major.size": 4, "ytick.major.size": 4, "xtick.minor.size": 2, "ytick.minor.size": 2,
    "xtick.major.pad": 4, "ytick.major.pad": 4,
    "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "gray-600", "axes.linewidth": 0.75,
    "axes.grid": True, "axes.grid.axis": "y", "axes.axisbelow": True, "grid.color": "gray-100", "grid.linewidth": 0.75,
    "xaxis.labellocation": "right", "axes.xmargin": 0, "axes.ymargin": 0, "axes.formatter.useoffset": False, "axes.formatter.limits": (-12, 12),
    "date.autoformatter.year": "%Y 年", "date.autoformatter.month": "%-m 月", "date.autoformatter.day": "%-d 日",
    "date.autoformatter.hour": "%-H:%M",
    "lines.linewidth": 1.75, "lines.markersize": 6, "lines.solid_capstyle": "round", "lines.solid_joinstyle": "round",
    "lines.dash_capstyle": "butt", "lines.dashed_pattern": (3, 3), "lines.scale_dashes": True,
    "hatch.color": "gray-400", "errorbar.capsize": 0,
    "patch.linewidth": 0, "patch.facecolor": "blue-light",
    "boxplot.patchartist": True, "boxplot.showcaps": False, "boxplot.boxprops.linewidth": 0,
    "boxplot.whiskerprops.color": "gray-400", "boxplot.whiskerprops.linewidth": 1,
    "boxplot.medianprops.color": "blue", "boxplot.medianprops.linewidth": 2,
    "boxplot.flierprops.markerfacecolor": "gray-400", "boxplot.flierprops.markeredgecolor": "none",
    "boxplot.flierprops.markersize": 4,
    "legend.frameon": False, "legend.fontsize": 11, "legend.borderpad": 0,
    "legend.borderaxespad": 1, "legend.handlelength": 1, "legend.handleheight": 0.8, "legend.handletextpad": 0.5,
    "legend.columnspacing": 1.4,
    "image.cmap": "sequential", "savefig.facecolor": "white", "figure.dpi": 300, "savefig.dpi": "figure", "figure.max_open_warning": 0,
    "pgf.texsystem": "lualatex", "pgf.rcfonts": False,
    "pgf.preamble": r"""
\usepackage[match]{luatexja-fontspec}
% 斜体の書体はないので、傾けて作る
\setmainfont{Tsubura Sans R00}[
  ItalicFont=Tsubura Sans R00, ItalicFeatures={FakeSlant=0.2},
  BoldItalicFont=Tsubura Sans R00 Bold, BoldItalicFeatures={FakeSlant=0.2}]
\setsansfont{Tsubura Sans R00}[
  ItalicFont=Tsubura Sans R00, ItalicFeatures={FakeSlant=0.2},
  BoldItalicFont=Tsubura Sans R00 Bold, BoldItalicFeatures={FakeSlant=0.2}]
\setmonofont{Tsubura Mono R20}
% 和文を欧文と同じ大きさにし、字幅は書体の値をそのまま使う
\setmainjfont{Tsubura Sans R00}[Scale=1, YokoFeatures={JFM=prop}, BoldFeatures={YokoFeatures={JFM=prop}}]
\setsansjfont{Tsubura Sans R00}[Scale=1, YokoFeatures={JFM=prop}, BoldFeatures={YokoFeatures={JFM=prop}}]
\setmonojfont{Tsubura Mono R20}[Scale=1, YokoFeatures={JFM=prop}, BoldFeatures={YokoFeatures={JFM=prop}}]
\ltjsetparameter{kanjiskip=0pt, xkanjiskip=0pt}
% 数式は Noto Sans Math。花文字と太字だけは Lete Sans Math から取る
% mathtools は先に読み込む。後から読み込むと、\underbrace などの横向きの括弧が崩れる
\usepackage{mathtools}
\usepackage{cellspace}
\usepackage[mathrm=sym]{unicode-math}
\setmathfont{Noto Sans Math}[Scale=1.017]
\setmathfont{LeteSansMath.otf}[Scale=1.077, range={scr, bfscr, bfup, bfit}]
\setmathfont{LeteSansMath.otf}[Scale=1.077, range={cal, bfcal}, StylisticSet=1]  % 飾りの少ない字形
\newcommand{\bm}[1]{\symbfit{#1}}
\makeatletter
% 行列・cases・array・tabular の余白。em はその場の字の大きさなので、字の大きさや行送りが違っても同じ見た目になる
% 行の高さは、1.44 字と「中身 + 上下 0.2 字ずつ」の大きいほう。括弧は中身と同じ長さか、それより長くする
\renewcommand{\arraystretch}{\fpeval{1.44*\strip@pt\dimexpr1em\relax/\strip@pt\dimexpr\ht\strutbox+\dp\strutbox\relax}}
\setlength{\delimitershortfall}{0pt}
% amsmath の行列と cases の定義を、上下の余白を足す cellspace の列 (S) を使うものに替える。
% 括弧の内側には、行列では列の間の半分 (\arraycolsep)、cases では 0.2 字の空きをとる
\newcommand{\fig@cellspace}{\cellspacetoplimit0.2em\cellspacebottomlimit0.2em\let\@ifnextchar\new@ifnextchar}
\def\env@matrix{\fig@cellspace\array{*\c@MaxMatrixCols{>{$}Sc<{$}}}}
\def\endmatrix{\endarray}
\def\env@cases{\fig@cellspace\left\lbrace\array{@{\hskip0.2em}>{$}Sl<{$}@{\quad}>{$}Sl<{$}@{}}}
\makeatother
% 複数行の式の行の間に足す空き (標準の文字の大きさ 11 の 0.5 字)
\setlength{\jot}{5.5bp}
\frenchspacing
""",
})


# rcParams では決められない既定値は、命令を包んで与える。書き手が指定した値があれば、そちらを使う
def _wrap(owner, name, after=None, place=None, **defaults):
    """命令に既定値を足す。after は描いた後に行う仕上げで、値を返すと命令の結果がそれに置き換わる。

    place は、最初の既定値を名前なしで渡せる位置。既定値が関数なら、書き手の指定を渡して値を決める。
    """
    original = getattr(owner, name)

    @functools.wraps(original)
    def draw(self, *args, **options):
        given = list(defaults)[:1] if place and len(args) >= place else []
        for key, value in defaults.items():
            # 別の名前で指定されていることもある
            short = {"linewidth": "lw", "linestyle": "ls", "edgecolor": "ec", "facecolor": "color"}.get(key)
            if key not in given and short not in options:
                options.setdefault(key, value(options) if callable(value) else value)
        result = original(self, *args, **options)
        changed = after(self, result) if after else None
        return result if changed is None else changed

    setattr(owner, name, draw)


def _space_lines(text, renderer, original=Text._get_layout):
    """2 行以上ある文字は、行送りを文字の大きさの 1.2 倍にする。"""
    if text._linespacing == "normal" and "\n" in text.get_text():
        text.set_linespacing(1.2)
    return original(text, renderer)


Text._get_layout = _space_lines


# ---- 軸 ----
class _Ticks(AutoLocator):
    """数の軸の目盛り。6 つまでに絞り、軸の両端が切りのよい目盛りで終わるように範囲を広げる。"""

    def _raw_ticks(self, low, high):
        self._nbins = int(np.clip(self.axis.get_tick_space(), 2, 5)) if self.axis else 5
        return super()._raw_ticks(low, high)

    def view_limits(self, low, high):
        low, high = super().view_limits(low, high)
        if self.axis.axis_name in getattr(self.axis.axes, "_exact", ""):  # 棒の並びや面は、データの範囲に合わせる
            return low, high
        return self._raw_ticks(low, high)[[0, -1]]


class _Numbers(ScalarFormatter):
    """数の軸の数字。1 万以上になる軸では、3 桁ごとに区切る。"""

    def __call__(self, value, pos=None):
        text = super().__call__(value, pos)
        if np.max(np.abs(self.locs), initial=0) >= 10000:
            text = re.sub(r"\d+", lambda digits: f"{int(digits[0]):,}", text, count=1)
        return text


class _Dates(dates.DateFormatter):
    """日付の軸の数字。年のような大きい単位は、左端と、変わったところの 2 行目にだけ書く。"""

    def __init__(self):
        super().__init__("%Y")

    def format_ticks(self, values):
        year, month, day, hour = (matplotlib.rcParams[f"date.autoformatter.{unit}"] for unit in ("year", "month", "day", "hour"))
        moments = [dates.num2date(value) for value in values]
        if any((moment.hour, moment.minute) != (0, 0) for moment in moments):
            fine, coarse = hour, f"{month} {day}"
        elif any(moment.day != 1 for moment in moments):
            fine, coarse = day, f"{year} {month}"
        elif any(moment.month != 1 for moment in moments):
            fine, coarse = month, year
        else:
            fine, coarse = year, ""
        heads = [moment.strftime(coarse) if coarse else "" for moment in moments]
        return [moment.strftime(fine) + (f"\n{head if head != last else ''}" if coarse else "")  # 1 行目の高さをそろえる
                for moment, head, last in zip(moments, heads, ["", *heads])]


class _DateConverter(dates.DateConverter):
    def axisinfo(self, unit, axis):
        info = super().axisinfo(unit, axis)
        info.majloc, info.majfmt = dates.AutoDateLocator(tz=unit, minticks=3, maxticks=7), _Dates()
        info.majloc.intervald[dates.MONTHLY] = [1, 2, 3, 6]  # 月は、四半期の区切りに合わせる
        return info


def _number_axis(_, axis, original=LinearScale.set_default_locators_and_formatters):
    original(_, axis)
    axis.set_major_locator(_Ticks())
    axis.set_major_formatter(_Numbers())


def _name_axis(data, axis, original=category.StrCategoryConverter.default_units):
    """名前の並ぶ軸。目盛りの線を省き、縦に並べるときは、書いた順に上から置く。"""
    if axis.units is None:
        axis.set_tick_params(length=0)
        if axis.axis_name == "y":
            axis.set_inverted(True)
            axis.axes.spines.left.set_visible(False)
            axis.axes.grid(False)
            axis.axes.grid(True, axis="x")
    return original(data, axis)


def _name_limits(_, low, high):
    """名前 1 つに、どれも同じ幅を割り当てる。"""
    return np.floor(low + 0.5) - 0.5, np.ceil(high - 0.5) + 0.5


LinearScale.set_default_locators_and_formatters = _number_axis
category.StrCategoryConverter.default_units = staticmethod(_name_axis)
category.StrCategoryLocator.view_limits = _name_limits
for _type in (datetime.date, datetime.datetime, np.datetime64):
    units.registry[_type] = _DateConverter()


def _detach_axes(ax, _):
    """軸の線をデータから少し離す。軸の角が、値 0 の点に見えるのを防げる。"""
    if ax.name == "rectilinear":
        ax.spines[["left", "bottom"]].set_position(("outward", 6))


def _mark_zero(axis, ticks):
    """正と負にまたがる軸では、0 の目盛り線を少し濃くする。棒グラフなら、枠の端ではなく 0 の位置に線を引く。"""
    low, high = sorted(axis.get_view_interval())
    ground = getattr(axis.axes, "_ground", {}).get(axis.axis_name)
    if ground:
        edge, line = ground
        edge.set_visible(not low < 0 < high)
        line.set_visible(low < 0 < high)
    for tick in ticks:
        plain = tick.__dict__.setdefault("_plain", tick.gridline.get_color())
        tick.gridline.set_color(GRAYS[300] if tick.get_loc() == 0 and low < 0 < high else plain)


def _raise_name(axis, _):
    """縦の軸の名前を、軸の上に横書きで置く。首を傾けずに読め、軸の左に幅を取らない。"""
    name, ax = axis.label, axis.axes
    if name.get_text() and not name.get_rotation():
        unit = ax.get_figure(root=True).dpi / 72
        x = name.get_position()[0]  # ここまでの位置は、目盛りの数字の外側
        if axis.label_position == "left":
            numbers = any(tick.label1.get_visible() for tick in axis.get_major_ticks())
            x = x + axis.labelpad * unit if numbers else ax.bbox.x0
        elif hasattr(ax, "_colorbar"):
            x = ax.bbox.x0
        else:
            x -= axis.labelpad * unit
            name.set_horizontalalignment("right")
        name.set_verticalalignment("baseline")
        name.set_position((x, 1 + 14 * unit / ax.bbox.height))


def _reserve_name(axis, box):
    """軸の上に置いた名前の分も、余白を取る。"""
    if axis.label.get_text() and axis.label.get_visible() and axis.get_visible() and not axis.label.get_rotation():
        return Bbox.union([part for part in (box, axis.label.get_window_extent()) if part])


def _raise_title(ax, _):
    """題名を、縦の軸の名前や凡例より上に置く。横に並んだグラフの題名は、高さをそろえる。"""
    def has_head(other):
        name, legend = other.yaxis.label, other.get_legend()
        return (name.get_text() and not name.get_rotation()) or (legend and legend.get_window_extent().y0 > other.bbox.y1)

    titles = [title for title in (ax.title, ax._left_title, ax._right_title) if title.get_text()]
    row = [other for other in ax.get_figure().axes if abs(other.bbox.y1 - ax.bbox.y1) < 1]
    if titles and ax._autotitlepos is not False and any(map(has_head, row)):
        for title in titles:
            x, y = title.get_position()
            title.set_position((x, y + 20 * ax.get_figure(root=True).dpi / 72 / ax.bbox.height))


def _round_end(original):
    """範囲の片側だけを ylim=0 のように決めたら、もう片側は、データが収まる切りのよい目盛りまでにする。"""
    @functools.wraps(original)
    def draw(ax, low=None, high=None, **options):
        which = original.__name__[4]  # set_xlim と set_ylim
        axis, ends = getattr(ax, f"{which}axis"), {"x": ("left", "right"), "y": ("bottom", "top")}[which]
        given = [options.pop(end, value) for end, value in zip(ends, (low, high))]
        if np.iterable(given[0]):
            given = [*given[0]]
        if given.count(None) == 1 and axis._get_autoscale_on() and isinstance(axis.get_major_locator(), _Ticks):
            data = getattr(ax.dataLim, f"interval{which}")
            if np.isfinite(data).all():
                known = [limit if limit is not None else edge for limit, edge in zip(given, data)]
                rounded = axis.get_major_locator()._raw_ticks(*known)[[0, -1]]
                given = [limit if limit is not None else edge for limit, edge in zip(given, rounded)]
        return original(ax, *given, **options)

    return draw


def _share_axes(_, panels):
    """目盛りをそろえて並べたグラフでは、軸の線も、左端と下端のグラフにだけ引く。"""
    for ax in np.ravel(panels):
        for axis, side, shown in ((ax.yaxis, "left", "labelleft"), (ax.xaxis, "bottom", "labelbottom")):
            if not axis.get_tick_params().get(shown, True):
                ax.spines[side].set_visible(False)
                axis.set_tick_params(which="both", length=0)


_wrap(Axes, "__init__", after=_detach_axes)
_wrap(Axis, "_update_ticks", after=_mark_zero)
_wrap(Axes, "set_ylabel", rotation=0, y=lambda options: 0.5 if options["rotation"] else 1,
      ha=lambda options: "center" if options["rotation"] else "left",
      va=lambda options: "bottom" if options["rotation"] else "baseline")
_wrap(YAxis, "_update_label_position", after=_raise_name)
_wrap(YAxis, "get_tightbbox", after=_reserve_name)
_wrap(Axes, "_update_title_position", after=_raise_title)
_wrap(GridSpecBase, "subplots", after=_share_axes)
Axes.set_xlim, Axes.set_ylim = _round_end(Axes.set_xlim), _round_end(Axes.set_ylim)


# ---- 線、棒、面 ----
def _on(color) -> str:
    """その色の面に重ねる文字の色。"""
    rgb = np.array(colors.to_rgb(color))
    light = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4) @ (0.2126, 0.7152, 0.0722)
    return GRAYS[900] if light > 0.25 else "white"


def _stand_bars(ax, bars):
    """棒は 0 の線から直接伸ばす。値の軸は、数字と目盛り線だけにする。"""
    value = "y" if bars.orientation == "vertical" else "x"
    base, side, names = ("bottom", "left", "x") if value == "y" else ("left", "bottom", "y")
    low, high = ax.dataLim.intervaly if value == "y" else ax.dataLim.intervalx
    ax._exact = names
    (ax.set_xmargin if names == "x" else ax.set_ymargin)(0.03)
    ax.spines[base].set_position(("outward", 0))
    ax.spines[side].set_visible(False)
    if low <= 0 <= high and not hasattr(ax, "_ground"):  # どちらの線を見せるかは、範囲が決まってから _mark_zero が選ぶ
        draw = ax.axhline if value == "y" else ax.axvline
        line = draw(0, color="gray-600", linewidth=0.75, linestyle="-", zorder=2.5)
        ax._ground = {value: (ax.spines[base], line)}
    ax.tick_params(length=0)
    ax.grid(False)
    ax.grid(True, axis=value)


def _is_stacked(options):
    start = options.get("x") if options.get("orientation") == "horizontal" else options.get("bottom")
    return start is not None and np.any(start)


def _fill_frame(ax, _):
    """面で埋める図では、軸と目盛りの線を消し、数字だけを残す。"""
    ax._exact = "xy"
    ax.spines[["left", "bottom"]].set_position(("outward", 0))
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0, pad=8)
    ax.grid(False)


class _Loose(TransformedBbox):
    """グラフの枠を少し広げた範囲。軸の端にある点が、半分に切れるのを防ぐ。"""

    def get_points(self):
        return super().get_points() + np.array([[-5], [5]]) * self.unit


def _loosen(ax, mark):
    box = _Loose(Bbox.unit(), ax.transAxes)
    box.unit = ax.get_figure(root=True).dpi / 72
    mark.set_clip_box(box)


def _ring_markers(ax, lines):
    """点を白く縁取り、線や隣の点から切り離す。"""
    for line in lines:
        if line.get_marker() not in ("None", "none", "", " ", None):
            _loosen(ax, line)
            if MarkerStyle(line.get_marker()).is_filled() and line.get_markeredgecolor() == line.get_color():
                line.set(markeredgecolor="white", markeredgewidth=0.75)


def _spread_points(ax, points):
    """散布図では、縦と横のどちらの値も読めるように、両方の目盛り線を引く。"""
    _loosen(ax, points)
    if not any(isinstance(axis.units, category.UnitData) for axis in (ax.xaxis, ax.yaxis)):
        ax.grid(True)


def _write_values(original):
    """棒に値を書く。棒の中に書く文字は、棒の色に合わせて白か黒にする。

    どの棒にも値を書いたら、同じことを 2 度示さないように、値の軸の数字と目盛り線を消す。
    """
    @functools.wraps(original)
    def draw(ax, bars, labels=None, **options):
        inside = options.get("label_type") == "center"
        options = {"fontsize": 11, "padding": 0 if inside else 3, **options}
        if not inside:  # 目盛り線が文字を横切らないように、白い下地を敷く
            options.setdefault("bbox", dict(facecolor="white", pad=0))
        texts = original(ax, bars, labels, **options)
        if inside and "color" not in options:
            for text, bar in zip(texts, bars):
                text.set_color(_on(bar.get_facecolor()))
        if labels is None:
            for text in texts:
                text.set_text(re.sub(r"^-(?=\d)", "\N{MINUS SIGN}", text.get_text()))
            bars._written = True
            if all(getattr(group, "_written", False) for group in ax.containers):
                value = "y" if bars.orientation == "vertical" else "x"
                ax.grid(False)
                ax.tick_params(axis=value, labelleft=False, labelbottom=False)
        return texts

    return draw


def _beside(options):
    """カラーバーの置き場所。1 つのグラフに添えるときは、グラフと同じ高さにそろえる。"""
    if isinstance(options.get("ax"), Axes) and not {"location", "orientation"} & options.keys():
        return options["ax"].inset_axes((1.04, 0, 0.04, 1))


def _trim_colorbar(_, bar):
    bar.outline.set_visible(False)
    bar.ax.spines[["left", "bottom"]].set_position(("outward", 0))
    bar.ax.tick_params(length=0)


_wrap(Axes, "plot", after=_ring_markers)
_wrap(Axes, "errorbar", elinewidth=1.5, after=lambda ax, bars: _ring_markers(ax, [line for line in bars[:1] if line]))
_wrap(Axes, "scatter", linewidths=0.75, after=_spread_points,
      edgecolors=lambda options: "white" if MarkerStyle(options.get("marker") or "o").is_filled() else None)
_wrap(Axes, "fill_between", linewidth=0)
_wrap(Axes, "bar", place=3, width=0.5, after=_stand_bars,  # 積み上げた棒は、白い線で区切る
      edgecolor=lambda options: "white" if _is_stacked(options) else None,
      linewidth=lambda options: 1 if _is_stacked(options) else None)
_wrap(Axes, "barh", place=3, height=0.5)
_wrap(Axes, "grouped_bar", group_spacing=0.8, bar_spacing=0.06)
Axes.bar_label = _write_values(Axes.bar_label)
_wrap(Axes, "hist", edgecolor="white", linewidth=1, after=lambda ax, _: ax.tick_params(axis="x", length=4))
_wrap(Axes, "boxplot", widths=0.4, after=lambda ax, _: ax.tick_params(axis="x", length=0))
for _name in ("imshow", "pcolormesh", "contourf"):
    _wrap(Axes, _name, after=_fill_frame)
for _name, _end in {"axhline": "right", "axvline": "top"}.items():  # 目標や節目を示す線
    _wrap(Axes, _name, color="gray-500", linewidth=1, linestyle="--", zorder=1.5,
          after=functools.partial(lambda _, line, end: setattr(line, "_end", end), end=_end))
for _name in ("axhspan", "axvspan"):  # 期間や範囲を示す帯
    _wrap(Axes, _name, facecolor="gray-50", linewidth=0, zorder=0.4)
_wrap(Axes, "legend", ncols=99, loc="lower right",  # 凡例は、グラフの右上に 1 行で置く
      bbox_to_anchor=lambda options: (1, 1) if options["loc"] == "lower right" else None)
_wrap(FigureBase, "colorbar", place=2, cax=_beside, aspect=28, pad=0.03, after=_trim_colorbar)


# ======== 部品 ========
def _ink(color) -> str:
    """その色の線や面に添える文字の色。白い地の上で読みやすいように、同じ色の濃い段階を使う。"""
    for hue, steps in HUES.items():
        if colors.to_hex(color).upper() in steps:
            return steps[3]
    return GRAYS[600]


class _Placed(Annotation):
    """描く直前に place を呼び、軸の範囲と図の大きさが決まってから置き場所を決める文字。"""

    def __init__(self, text, place, **options):
        super().__init__(text, (0, 0), xytext=(0, 0), textcoords="offset points", fontsize=11,
                         annotation_clip=False, clip_on=False, **{"va": "center", **options})
        self.set_transform(IdentityTransform())  # ないと、対数の軸で範囲の外と見なされ、余白が取られない
        self.place = place

    def update_positions(self, renderer):
        self.place()
        super().update_positions(renderer)


def _spread(positions, gap):
    """positions の間隔が gap より狭いところだけを、なるべく動かさずに広げる。"""
    order = np.argsort(positions)
    spaced = np.array(positions, float)[order]
    for _ in range(200):
        lack = np.clip(gap - np.diff(spaced), 0, None)
        if not lack.any():
            break
        spaced[:-1] -= lack / 2
        spaced[1:] += lack / 2
    return spaced[np.argsort(order)]


def _last_point(line):
    """線の点のうち、軸の範囲に入っている最後のもの。axhline と axvline では、軸の端。"""
    if hasattr(line, "_end"):
        ends = (line.axes.get_xlim()[1], line.get_ydata()[0]), (line.get_xdata()[0], line.axes.get_ylim()[1])
        return ends[line._end == "top"]
    points, view = line.get_xydata(), line.axes.viewLim
    slack = 1e-9 * np.abs(view.size)
    inside = np.all((points >= view.min - slack) & (points <= view.max + slack), axis=1)
    return points[inside][-1] if inside.any() else points[-1]


def name_lines(ax, gap=10):
    """plot や axhline、axvline に label で付けた名前を、凡例の代わりに、それぞれの線の端に書く。

    名前は線の右に置き、縦に引いた axvline では上に置く。端が近い線どうしは名前を上下にずらし、細い線でつなぐ。色の付いた線が 1 本だけなら、主役として名前を太字にする。
    """
    lines = [line for line in ax.get_lines() if not line.get_label().startswith("_")]
    rising = [line for line in lines if getattr(line, "_end", "") == "top"]
    lines = [line for line in lines if line not in rising]
    inks = [_ink(line.get_color()) for line in lines]
    main = [ink for ink in inks if ink != GRAYS[600]] if len(lines) > 1 else []
    names = []

    def place():
        ends = [_last_point(line) for line in lines]
        heights = ax.transData.transform(ends)[:, 1] * 72 / ax.get_figure(root=True).dpi
        for name, end, shift in zip(names, ends, _spread(heights, 14) - heights):
            name.xy, name.xyann = end, (gap, shift)
            name.arrow_patch.set_visible(abs(shift) > 1)

    for line, ink in zip(lines, inks):
        leader = dict(arrowstyle="-", color=line.get_color(), linewidth=0.75, shrinkA=1, shrinkB=2, relpos=(0, 0.5))
        names.append(ax.add_artist(_Placed(line.get_label(), place, color=ink, arrowprops=leader,
                                           weight="bold" if main == [ink] else "normal")))
    for line in rising:
        def stand(line=line, order=len(names)):
            names[order].xy, names[order].xyann = _last_point(line), (0, 6)

        names.append(ax.add_artist(_Placed(line.get_label(), stand, color=_ink(line.get_color()), ha="center", va="baseline")))
    return names


def cell_label(cells, form="{:.0f}"):
    """pcolormesh で描いた表の、それぞれのマスに値を書く。文字は、マスの色に合わせて白か黒にする。

    値の代わりに言葉を書くときは、form に、マスと同じ並びの文字の表を渡す。
    """
    texts = [form.format(value) for value in cells.get_array().flat] if isinstance(form, str) else np.ravel(form)
    corners = cells.get_coordinates()
    middles = (corners[:-1, :-1] + corners[1:, 1:]) / 2
    return [cells.axes.text(*middles[at], text, ha="center", va="center", fontsize=11, color=_on(cells.to_rgba(value)))
            for (at, value), text in zip(np.ndenumerate(cells.get_array()), texts)]


def donut(ax, parts, main, color="blue", form="{:.0%}"):
    """構成比を輪で表す。parts は名前と値の辞書で、12 時から時計回りに、書いた順に並べる。

    主役の main だけに色を付けて、割合を中央に大きく書く。残りは灰色にして、名前と割合を輪の外に書く。
    """
    share = {name: value / sum(parts.values()) for name, value in parts.items()}
    shades = _blend((GRAYS[400], GRAYS[200]), (0, 1))
    grays = iter([shades[int(at)] for at in np.linspace(0, 255, len(parts) - 1)])
    wedges, _ = ax.pie(share.values(), startangle=90, counterclock=False,
                       colors=[color if name == main else next(grays) for name in share],
                       wedgeprops=dict(width=0.32, edgecolor="white", linewidth=1.5))
    ax.set(xlim=(-1, 1), ylim=(-1, 1))
    ax.annotate(form.format(share[main]), (0, 0), xytext=(0, -3), textcoords="offset points", ha="center", va="baseline",
                fontsize=28, weight="bold", color=color)
    ax.annotate(main, (0, 0), xytext=(0, -12), textcoords="offset points", ha="center", va="top", fontsize=13)

    others = [(name, wedge) for name, wedge in zip(share, wedges) if name != main]
    for side in (1, -1):  # 名前は、左右それぞれ 1 列にそろえる
        group = [(name, wedge) for name, wedge in others if np.cos(np.radians(wedge.theta1 + wedge.theta2) / 2) * side > 0]
        texts, leaders = [], []

        def place(group=group, texts=texts, leaders=leaders, side=side):
            unit = np.diff(ax.transData.transform([(0, 0), (0, 1)])[:, 1])[0] * 72 / ax.get_figure(root=True).dpi
            middles = [1.1 * np.sin(np.radians(wedge.theta1 + wedge.theta2) / 2) for _, wedge in group]
            for (_, wedge), text, leader, y in zip(group, texts, leaders, _spread(np.array(middles) * unit, 16) / unit):
                # 輪から外へ短く出て、水平に折れる線を引く。名前をずらしたときは、折れる高さが合うように出る位置を選ぶ
                angles = np.radians(np.linspace(wedge.theta1, wedge.theta2, 201)[20:-20])
                reach = y / np.where(np.abs(np.sin(angles)) > 1e-6, np.sin(angles), 1e-6)
                best = np.argmin(np.abs(reach - 1.1) + 1e-3 * np.abs(angles - angles.mean()))
                turn, out = angles[best], np.clip(reach[best], 1.04, 1.3)
                leader.set_data([np.cos(turn), out * np.cos(turn), 1.2 * side], [np.sin(turn), out * np.sin(turn), y])
                text.xy, text.xyann = (1.2 * side, y), (4 * side, 0)

        for name, _ in group:
            leaders += ax.plot([], [], "o-", color="gray-500", linewidth=0.75, markersize=2.5, markevery=[0],
                               markeredgewidth=0, clip_on=False, zorder=4)
            texts.append(ax.add_artist(_Placed(f"{name} {form.format(share[name])}", place, color="gray-700",
                                               ha="left" if side > 0 else "right")))
    return wedges


def label(ax, text, at, side="right", color="gray-600", gap=6, **options):
    """点 at のそばに文字を置く。side は文字を置く側で、"above left" のように 2 つ書くと斜めになる。

    gap は点と文字の間の空き。文字は、読みやすいように、指定した色の濃い段階で書く。
    """
    x = ("right" in side) - ("left" in side)
    y = ("above" in side) - ("below" in side)
    return ax.annotate(
        text, at, xytext=(x * gap, y * gap), textcoords="offset points", fontsize=options.pop("fontsize", 11),
        color=_ink(color) if color in HUES else color,
        ha={1: "left", 0: "center", -1: "right"}[x], va={1: "bottom", 0: "center", -1: "top"}[y], **options)


def arrow(ax, start, end, color="gray-900", width=2, **options):
    """start から end へ矢印を引く。座標は、どちらもグラフの目盛りで書く。"""
    head = 4 + 2.5 * width
    ends = dict(capstyle="butt", joinstyle="miter") if "|" in _theme["head"] else dict(capstyle="round", joinstyle="round")
    return ax.add_patch(patches.FancyArrowPatch(
        start, end, arrowstyle=_theme["head"], mutation_scale=head, color=color,
        linewidth=width, shrinkA=0, shrinkB=0, **ends, zorder=options.pop("zorder", 3), **options))


def plane(ax, radius):
    """ベクトルや図形を描くための平面にする。縦横の縮尺をそろえ、目盛りの代わりに原点を通る軸を引く。"""
    ax.set(xlim=(-radius, radius), ylim=(-radius, radius), aspect="equal", xticks=[], yticks=[])
    ax.spines[:].set_visible(False)
    for draw in (ax.axhline, ax.axvline):
        draw(0, color="gray-300", linewidth=0.75, linestyle="-", zorder=0.5)
    return ax
