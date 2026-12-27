"""色とテーマ、rcParams で決まる見た目。読み込むと、matplotlib の既定の設定が変わる。"""

from collections.abc import Iterable
from typing import Any

import matplotlib
import numpy as np
from matplotlib import colors, cycler

# ======== 色 ========
# テーマごとの色。grays は灰色、hues は色ごとの 4 段階 (淡 light・中 mid・主 main・濃 deep)、cycle は系列に使う順、
# sequence は colormap の sequential が等間隔に通る色、head は arrow の矢尻の形
THEMES = {
    "standard": {
        "grays": "F6F7F9 EAEEF2 D5DCE4 C3CCD6 858E9A 676A70 4F5257 373B42 2A2B2E 1C1B19",
        "hues": {
            "blue": "E3F1FB 92C4E6 2374AB 1D618F",
            "red": "FEEEED F7B7B8 CB3A3D 97292B",
            "amber": "FFF2E5 FCCA99 F49938 8A491A",
            "yellow": "FFF8DE FAE194 F5CD53 7C5D19",
            "green": "E7F8F0 96DBBD 218660 146246",
            "purple": "F4F0FD CFBDF3 7F59C1 5E3F96",
            "rose": "FCEFF5 F4B6D3 C64086 912A62",
        },
        "cycle": ("blue", "red", "amber", "green", "purple"),
        # sequence は、blue-deep から green-mid を経て yellow へ、濁った色を通らないように埋めたもの
        "sequence": "1D618F 2370A3 3583AF 4E99B4 66AFB8 7EC5BB 95D7B9 AADBA7 C2D98E DBD472 F5CD53",
        "head": "->,head_length=0.5,head_width=0.5",
    },
    "business": {
        "grays": "F7F7F7 EDEEEF DADBDD C9CBCD 8B8D90 696A6B 515253 3A3B3C 2A2B2C 1B1B1B",
        "hues": {
            "blue": "E7EDF6 7D9CC5 1A3D6C 0D2B52",
            "red": "F8E9E7 DC938D AE2E2C 7F201F",
            "amber": "F9EEE0 E6C08D C98E3D 71481D",
            "yellow": "FAF3DF EDD696 DDB95E 6F571E",
            "green": "E6F2ED 89BDA8 216650 134737",
            "purple": "EEEBF4 B1A0CA 5B407F 422C5F",
            "rose": "F7EAEE D99BB2 993961 702646",
        },
        # 赤は、悪化や危険を示すときのために空けておく
        "cycle": ("blue", "blue-mid", "amber", "green", "gray-300"),
        "sequence": "0D2B52 193C6A 234F76 2E6380 3B778A 508C93 669F9C 7DB2A4 9BC4A4 C2D09C EDD696",
        "head": "-|>,head_length=0.8,head_width=0.33",
    },
}

# 今のテーマの灰色と色。書き手が import した辞書にも新しい色が入るように、use は、中身だけを書き換える
GRAYS: dict[int, str] = {}
HUES: dict[str, tuple[str, ...]] = {}

# 今のテーマの設定 (THEMES の値の 1 つ)
current: dict[str, Any] = {}


def use(theme: str = "standard") -> None:
    """テーマを選ぶ。色は描くときに決まるので、プログラムの最初に 1 回だけ呼ぶ。

    知らないテーマなら、ValueError を送出する。
    """
    if theme not in THEMES:
        raise ValueError(f"unknown theme {theme!r} (choose from {', '.join(THEMES)})")
    current.update(THEMES[theme])
    steps = (50, 100, 200, 300, 400, 500, 600, 700, 800, 900)
    GRAYS.update(zip(steps, _codes(current["grays"])))
    HUES.update({hue: _codes(codes) for hue, codes in current["hues"].items()})

    # 1 つずつ登録する。まとめて update すると、matplotlib が覚えている古い色が残る。
    names = _color_names()
    for name, value in names.items():
        colors.get_named_colors_mapping()[name] = value

    _register_colormaps()
    # legend.labelcolor だけは、色の名前を受け付けない。
    matplotlib.rcParams["legend.labelcolor"] = GRAYS[700]
    matplotlib.rcParams["axes.prop_cycle"] = cycler(
        color=[names[name] for name in current["cycle"]]
    )


def _color_names() -> dict[str, str]:
    """今のテーマの、色の名前と色コード。"""
    names = {f"gray-{step}": value for step, value in GRAYS.items()}
    for hue, steps in HUES.items():
        for step, value in zip(("light", "mid", "main", "deep"), steps):
            names[f"{hue}-{step}"] = value
        names[hue] = names[f"{hue}-main"]

    # matplotlib がもともと持つ名前 (red や "k" など) も、このデザインの色に置き換える。
    return names | {
        "gray": GRAYS[600],
        "grey": GRAYS[600],
        "orange": names["amber"],
        "black": GRAYS[900],
        "k": GRAYS[900],
        "b": names["blue"],
        "r": names["red"],
        "g": names["green"],
        "y": names["yellow"],
    }


def _register_colormaps() -> None:
    """今のテーマの色で colormap を作り、matplotlib に登録する。同じ名前のものがあれば、置き換える。"""
    light, mid, main, deep = range(4)
    alert = (
        HUES["yellow"][light],
        HUES["amber"][mid],
        HUES["amber"][main],
        HUES["red"][main],
        HUES["red"][deep],
    )
    colormaps = {
        "sequential": blend(_codes(current["sequence"]), np.linspace(0, 1, 11)),
        "alert": blend(alert, (0, 0.2, 0.45, 0.8, 1)),
        # 青の濃い順 (light を除く)、中央の灰色、赤の淡い順 (light を除く) に並べる。
        "diverging": (*HUES["blue"][:light:-1], GRAYS[50], *HUES["red"][mid:]),
    }
    for name, steps in colormaps.items():
        shades = colors.LinearSegmentedColormap.from_list(name, steps)
        # 名前の後ろに _r を付けると、向きが逆になる。
        for shade in (shades, shades.reversed()):
            matplotlib.colormaps.unregister(shade.name)
            matplotlib.colormaps.register(shade)


def _codes(text: str) -> tuple[str, ...]:
    """空白で区切った色コードを分け、それぞれの先頭に # を付ける。"""
    return tuple(f"#{code}" for code in text.split())


def text_on_fill(color: Any) -> str:
    """その色の面に重ねる文字の色。明るい面には gray-900、暗い面には白を使う。"""
    # 光の強さに、目の感度に合わせた重みを付けて、面の明るさ (0 から 1) を求める。
    lightness = _to_linear(np.array(colors.to_rgb(color))) @ (0.2126, 0.7152, 0.0722)
    return GRAYS[900] if lightness > 0.25 else "white"


def blend(steps: Iterable[str], at: Iterable[float]) -> list[np.ndarray]:
    """steps の色の間を、見た目の変わり方が一定になる色空間 (OKLab) で埋める。

    at は steps の各色を置く位置で、0 から 1 までの小さい順。戻り値は 256 個の色で、それぞれ RGB の 3 つの値 (0 から 1)。
    """
    # Björn Ottosson が公開している OKLab の変換行列 (https://bottosson.github.io/posts/oklab/)。
    to_cone = np.array(
        [
            [0.41222, 0.53633, 0.05145],
            [0.21190, 0.68070, 0.10740],
            [0.08830, 0.28172, 0.62998],
        ]
    )
    to_lab = np.array(
        [
            [0.21045, 0.79362, -0.00407],
            [1.97800, -2.42859, 0.45059],
            [0.02590, 0.78277, -0.80868],
        ]
    )

    # OKLab に直し、3 つの成分をそれぞれ直線で補間する。
    linear = _to_linear(np.array([colors.to_rgb(step) for step in steps]))
    lab = np.cbrt(linear @ to_cone.T) @ to_lab.T
    lab = np.transpose([np.interp(np.linspace(0, 1, 256), at, channel) for channel in lab.T])

    # 逆の順にたどって RGB に戻す。画面に出せない色は、0 から 1 の範囲に収める。
    linear = np.clip((lab @ np.linalg.inv(to_lab).T) ** 3 @ np.linalg.inv(to_cone).T, 0, 1)
    return list(np.where(linear <= 0.0031308, 12.92 * linear, 1.055 * linear ** (1 / 2.4) - 0.055))


def _to_linear(rgb: np.ndarray) -> np.ndarray:
    """sRGB の値 (0 から 1) を、光の強さに比例する値に直す。"""
    return np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)


use()

# ======== 既定の見た目 ========
# 長さと文字の大きさの単位は、どれも 1/72 インチ。色は、テーマを替えても付いてくるように、名前で書く
matplotlib.use("pgf")
matplotlib.rcParams.update(
    {
        "figure.figsize": (4.8, 3.2),
        "figure.constrained_layout.use": True,
        "figure.constrained_layout.h_pad": 6 / 72,
        "figure.constrained_layout.w_pad": 6 / 72,
        "figure.constrained_layout.wspace": 0.06,
        "figure.constrained_layout.hspace": 0.06,
        "font.family": "sans-serif",
        "font.sans-serif": ["Tsubura Sans R00"],
        "font.size": 13,
        "text.color": "gray-900",
        "axes.titlesize": 13,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.titlepad": 12,
        "figure.titlesize": 16,
        "figure.titleweight": "bold",
        "axes.labelsize": 11,
        "axes.labelcolor": "gray-900",
        "axes.labelpad": 6,
        "xtick.labelsize": 11,
        "ytick.labelsize": 11,
        "xtick.labelcolor": "gray-700",
        "ytick.labelcolor": "gray-700",
        "xtick.color": "gray-600",
        "ytick.color": "gray-600",
        "xtick.major.width": 0.75,
        "ytick.major.width": 0.75,
        "xtick.major.size": 4,
        "ytick.major.size": 4,
        "xtick.minor.size": 2,
        "ytick.minor.size": 2,
        "xtick.major.pad": 4,
        "ytick.major.pad": 4,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.edgecolor": "gray-600",
        "axes.linewidth": 0.75,
        "axes.grid": True,
        "axes.grid.axis": "y",
        "axes.axisbelow": True,
        "grid.color": "gray-100",
        "grid.linewidth": 0.75,
        "xaxis.labellocation": "right",
        "axes.xmargin": 0,
        "axes.ymargin": 0,
        "axes.formatter.useoffset": False,
        "axes.formatter.limits": (-12, 12),
        "date.autoformatter.year": "%Y 年",
        "date.autoformatter.month": "%-m 月",
        "date.autoformatter.day": "%-d 日",
        "date.autoformatter.hour": "%-H:%M",
        "lines.linewidth": 1.75,
        "lines.markersize": 6,
        "lines.solid_capstyle": "round",
        "lines.solid_joinstyle": "round",
        "lines.dash_capstyle": "butt",
        "lines.dashed_pattern": (3, 3),
        "lines.scale_dashes": True,
        "hatch.color": "gray-400",
        "errorbar.capsize": 0,
        "patch.linewidth": 0,
        "patch.facecolor": "blue-light",
        "boxplot.patchartist": True,
        "boxplot.showcaps": False,
        "boxplot.boxprops.linewidth": 0,
        "boxplot.whiskerprops.color": "gray-400",
        "boxplot.whiskerprops.linewidth": 1,
        "boxplot.medianprops.color": "blue",
        "boxplot.medianprops.linewidth": 2,
        "boxplot.flierprops.markerfacecolor": "gray-400",
        "boxplot.flierprops.markeredgecolor": "none",
        "boxplot.flierprops.markersize": 4,
        "legend.frameon": False,
        "legend.fontsize": 11,
        "legend.borderpad": 0,
        "legend.borderaxespad": 1,
        "legend.handlelength": 1,
        "legend.handleheight": 0.8,
        "legend.handletextpad": 0.5,
        "legend.columnspacing": 1.4,
        "image.cmap": "sequential",
        "savefig.facecolor": "white",
        "figure.dpi": 300,
        "savefig.dpi": "figure",
        "figure.max_open_warning": 0,
        "pgf.texsystem": "lualatex",
        "pgf.rcfonts": False,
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
% 書体が持つ添え字用の字形は、小さい字でも読めるように線が太い。図の字は大きいので、添え字にも普通の字形を使う
% (script-features と sscript-features を空にする)。
% ただし、プライム (′ など) は、添え字用の字形だけが正しい大きさで描かれている。普通の字形は、上付きの位置に
% 持ち上げて縮めると小さくなりすぎる。そこで、プライムだけは、いつも添え字用の字形 (ssty1) で描く
\directlua{
  fonts.handlers.otf.addfeature{
    name = "prim",
    type = "substitution",
    data = {
      uni2032 = "uni2032.ssty1", uni2033 = "uni2033.ssty1", uni2034 = "uni2034.ssty1",
      uni2035 = "uni2035.ssty1", uni2036 = "uni2036.ssty1", uni2037 = "uni2037.ssty1",
      uni2057 = "uni2057.ssty1",
    },
  }
}
\setmathfont{Noto Sans Math}[Scale=1.017, script-features={}, sscript-features={}, RawFeature={+prim}]
\setmathfont{LeteSansMath.otf}[Scale=1.077, range={scr, bfscr, bfup, bfit}, script-features={}, sscript-features={}]
\setmathfont{LeteSansMath.otf}[Scale=1.077, range={cal, bfcal}, StylisticSet=1, script-features={}, sscript-features={}]  % 飾りの少ない字形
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
    }
)
