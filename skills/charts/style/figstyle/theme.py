"""色とテーマの定義および `matplotlib.rcParams` による既定の見た目を設定するモジュール。

このモジュールを読み込むと、`standard` テーマが即座に適用され、PGF (LuaLaTeX) バックエンドと
figstyle 共通の組版・配色設定が有効になる。
"""

from collections.abc import Iterable
from typing import Any

import matplotlib
import numpy as np
from matplotlib import colors, cycler

# ======== 色とテーマの定義 ========
# テーマごとの配色および矢尻形状の定義。
# 各キーの意味は次のとおりである。
#   grays     gray-50 から gray-900 までの 10 段階の 16 進色コード
#   hues      各色相の 4 段階 (light・mid・main・deep) の 16 進色コード
#   cycle     色指定を省略した複数系列に順番に割り当てる色名
#   sequence  カラーマップ `sequential` が等間隔に通過する 11 色の 16 進色コード
#   head      `parts.arrow` が使用する matplotlib の arrowstyle 文字列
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
        # `blue-deep` から `green-mid` を経て `yellow` へ、中間で色が濁らないよう調整した 11 色。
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
        # 赤は悪化や警戒を示す特別な用途に温存するため、自動系列配色には含めない。
        "cycle": ("blue", "blue-mid", "amber", "green", "gray-300"),
        "sequence": "0D2B52 193C6A 234F76 2E6380 3B778A 508C93 669F9C 7DB2A4 9BC4A4 C2D09C EDD696",
        "head": "-|>,head_length=0.8,head_width=0.33",
    },
}

# 現在有効なテーマの灰色 (キーは 50〜900 の 10 段階) と色相 (キーは色名、値は 4 段階のタプル)。
# `from figstyle import GRAYS, HUES` で取り込んだ参照先にも変更が反映されるよう、
# `use` は辞書オブジェクト自体を差し替えず中身のみを更新する。
GRAYS: dict[int, str] = {}
HUES: dict[str, tuple[str, ...]] = {}

# 現在有効なテーマの設定辞書 (`THEMES` の値のコピー)。`parts.arrow` などが参照する。
current: dict[str, Any] = {}


def _codes(hex_list: str) -> tuple[str, ...]:
    """空白区切りの 6 桁 16 進色コード列 `hex_list` を分割し、先頭に `#` を付けたタプルで返す。"""
    return tuple(f"#{code}" for code in hex_list.split())


def _color_names() -> dict[str, str]:
    """現在有効なテーマにおける色名から `#RRGGBB` 文字列への対応辞書を返す。"""
    named_colors = {f"gray-{step}": value for step, value in GRAYS.items()}
    for hue, shades in HUES.items():
        for shade_name, value in zip(("light", "mid", "main", "deep"), shades):
            named_colors[f"{hue}-{shade_name}"] = value
        named_colors[hue] = named_colors[f"{hue}-main"]

    # matplotlib 標準の色名 (`red` や `"k"` など) も figstyle の配色へ統一して上書きする。
    return named_colors | {
        "gray": GRAYS[600],
        "grey": GRAYS[600],
        "orange": named_colors["amber"],
        "black": GRAYS[900],
        "k": GRAYS[900],
        "b": named_colors["blue"],
        "r": named_colors["red"],
        "g": named_colors["green"],
        "y": named_colors["yellow"],
    }


def _to_linear(rgb: np.ndarray) -> np.ndarray:
    """0〜1 の sRGB 配列 `rgb` を、IEC 61966-2-1 規格に従って光の強度に比例する線形 RGB へ変換して返す。"""
    return np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)


def blend(steps: Iterable[str], at: Iterable[float]) -> list[np.ndarray]:
    """色列 `steps` の間を、知覚的な変化が均一な OKLab 色空間で 256 段階に補間して返す。

    `at` は `steps` の各色を配置する位置 (0〜1 の昇順) で、`steps` と同じ長さを持つ必要がある。
    戻り値は長さ 256 のリストであり、各要素は 0〜1 の範囲に収まる sRGB 3 要素配列である。
    """
    # Björn Ottosson による OKLab の公式変換行列 (https://bottosson.github.io/posts/oklab/)。
    to_lms = np.array(
        [
            [0.41222, 0.53633, 0.05145],
            [0.21190, 0.68070, 0.10740],
            [0.08830, 0.28172, 0.62998],
        ]
    )
    to_oklab = np.array(
        [
            [0.21045, 0.79362, -0.00407],
            [1.97800, -2.42859, 0.45059],
            [0.02590, 0.78277, -0.80868],
        ]
    )

    # 入力色を線形 RGB → LMS → OKLab へ変換し、L・a・b の 3 成分をそれぞれ線形補間する。
    linear_rgb = _to_linear(np.array([colors.to_rgb(step) for step in steps]))
    oklab = np.cbrt(linear_rgb @ to_lms.T) @ to_oklab.T
    interpolated_oklab = np.transpose(
        [np.interp(np.linspace(0, 1, 256), at, channel) for channel in oklab.T]
    )

    # OKLab から逆変換して線形 RGB へ戻し、sRGB の色域外を [0, 1] へ丸めてから
    # IEC 61966-2-1 規格の sRGB ガンマ符号化を適用する。
    restored_linear = np.clip(
        (interpolated_oklab @ np.linalg.inv(to_oklab).T) ** 3 @ np.linalg.inv(to_lms).T, 0, 1
    )
    return list(
        np.where(
            restored_linear <= 0.0031308,
            12.92 * restored_linear,
            1.055 * restored_linear ** (1 / 2.4) - 0.055,
        )
    )


def _register_colormaps() -> None:
    """現在のテーマ色から `sequential`・`alert`・`diverging` とその反転版を生成し、matplotlib へ登録する。"""
    light, mid, main, deep = range(4)
    alert_colors = (
        HUES["yellow"][light],
        HUES["amber"][mid],
        HUES["amber"][main],
        HUES["red"][main],
        HUES["red"][deep],
    )
    colormaps = {
        "sequential": blend(_codes(current["sequence"]), np.linspace(0, 1, 11)),
        "alert": blend(alert_colors, (0, 0.2, 0.45, 0.8, 1)),
        # 青の濃い側 (light を除く)、中央の gray-50、赤の淡い側 (light を除く) の順に並べる。
        "diverging": (*HUES["blue"][:light:-1], GRAYS[50], *HUES["red"][mid:]),
    }
    for cmap_name, cmap_stops in colormaps.items():
        cmap = colors.LinearSegmentedColormap.from_list(cmap_name, cmap_stops)
        # 反転版 (`<name>_r`) も同時に登録し、既存の同名カラーマップがあれば置き換える。
        for variant in (cmap, cmap.reversed()):
            matplotlib.colormaps.unregister(variant.name)
            matplotlib.colormaps.register(variant)


def use(theme: str = "standard") -> None:
    """配色テーマを `theme` へ切り替える。

    色は描画時に解決されるため、プログラム冒頭で 1 回呼び出せば以降のすべての図へ反映される。
    副作用として `GRAYS`・`HUES`・`current`、matplotlib の名前付き色マップ、カラーマップ、
    および `rcParams` の配色設定を更新する。`THEMES` に存在しない名前を渡した場合は `ValueError` を送出する。
    """
    # テーマ名の妥当性を確認し、モジュール内の共有辞書をインプレースで更新する。
    if theme not in THEMES:
        raise ValueError(f"unknown theme {theme!r} (choose from {', '.join(THEMES)})")
    current.update(THEMES[theme])
    gray_steps = (50, 100, 200, 300, 400, 500, 600, 700, 800, 900)
    GRAYS.update(zip(gray_steps, _codes(current["grays"])))
    HUES.update({hue: _codes(codes) for hue, codes in current["hues"].items()})

    # matplotlib 側の内部キャッシュを確実に無効化するため、update ではなく 1 件ずつ代入する。
    named_colors = _color_names()
    for name, value in named_colors.items():
        colors.get_named_colors_mapping()[name] = value

    # カラーマップと rcParams のテーマ依存項目を更新する。
    _register_colormaps()
    # `legend.labelcolor` はカスタム色名を受け付けないため、16 進色コードを直接設定する。
    matplotlib.rcParams["legend.labelcolor"] = GRAYS[700]
    matplotlib.rcParams["axes.prop_cycle"] = cycler(
        color=[named_colors[name] for name in current["cycle"]]
    )


def text_on_fill(color: Any) -> str:
    """塗り色 `color` の上で十分なコントラストが得られる文字色 (`gray-900` または `"white"`) を返す。"""
    # 線形 RGB へ ITU-R BT.709 (sRGB) の相対輝度係数を掛けて面の明るさ (0〜1) を算出し、0.25 を境に選ぶ。
    luminance = _to_linear(np.array(colors.to_rgb(color))) @ (0.2126, 0.7152, 0.0722)
    return GRAYS[900] if luminance > 0.25 else "white"


# 読み込み時の初期テーマとして `standard` を適用する。
use()

# ======== 既定の見た目 ========
# 長さと文字サイズの単位は断りがない限り 1/72 インチ (1bp)。
# 色には `use()` でのテーマ切替が自動追従するよう、16 進コードではなく色名を使用する。
matplotlib.use("pgf")
matplotlib.rcParams.update(
    {
        # 4.8 x 3.2 インチ (122 x 81 mm) の幅は、論文の 1 段 (幅 85 mm) の約 1.4 倍にあたる。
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
% Tsubura Sans には斜体書体が存在しないため、立体を 0.2 傾けて擬似斜体とする。
\setmainfont{Tsubura Sans R00}[
  ItalicFont=Tsubura Sans R00, ItalicFeatures={FakeSlant=0.2},
  BoldItalicFont=Tsubura Sans R00 Bold, BoldItalicFeatures={FakeSlant=0.2}]
\setsansfont{Tsubura Sans R00}[
  ItalicFont=Tsubura Sans R00, ItalicFeatures={FakeSlant=0.2},
  BoldItalicFont=Tsubura Sans R00 Bold, BoldItalicFeatures={FakeSlant=0.2}]
\setmonofont{Tsubura Mono R20}
% 和文の拡大率を欧文と同じ 1 にそろえ、プロポーショナル JFM で書体本来の字幅を使用する。
\setmainjfont{Tsubura Sans R00}[Scale=1, YokoFeatures={JFM=prop}, BoldFeatures={YokoFeatures={JFM=prop}}]
\setsansjfont{Tsubura Sans R00}[Scale=1, YokoFeatures={JFM=prop}, BoldFeatures={YokoFeatures={JFM=prop}}]
\setmonojfont{Tsubura Mono R20}[Scale=1, YokoFeatures={JFM=prop}, BoldFeatures={YokoFeatures={JFM=prop}}]
\ltjsetparameter{kanjiskip=0pt, xkanjiskip=0pt}
% 数式には Noto Sans Math を用い、花文字と太字のみ Lete Sans Math から取得する。
% mathtools は unicode-math より先に読み込む必要がある (後から読み込むと \underbrace などの横向き括弧が崩れる)。
\usepackage{mathtools}
\usepackage{cellspace}
\usepackage[mathrm=sym]{unicode-math}
% 数式フォントの添字専用字形は小さい文字でも読めるよう線が太いが、図中の文字は大きいため
% script-features と sscript-features を空にして通常字形を用いる。
% ただしプライム記号 (′ など) のみ通常字形を縮小すると小さくなりすぎるため、
% Lua のフォント機能で常に添字用字形 (ssty1) へ置換する。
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
% 倍率 1.017・1.077 は本文書体の小文字高さへ数式書体を合わせる値である (Lete はメトリクス登録値が実寸と異なり自動整合しない)。
\setmathfont{Noto Sans Math}[Scale=1.017, script-features={}, sscript-features={}, RawFeature={+prim}]
\setmathfont{LeteSansMath.otf}[Scale=1.077, range={scr, bfscr, bfup, bfit}, script-features={}, sscript-features={}]
% StylisticSet=1 により装飾の少ないカリグラフィ字形を選択する。
\setmathfont{LeteSansMath.otf}[Scale=1.077, range={cal, bfcal}, StylisticSet=1, script-features={}, sscript-features={}]
\newcommand{\bm}[1]{\symbfit{#1}}
\makeatletter
% 行列・cases・array・tabular の行高と括弧寸法を em 基準で設定し、文字サイズによらず見た目を統一する。
% 行高は 1.44em と「内容の高さ + 上下各 0.2em」の大きいほうとし、括弧は内容を完全に覆う長さとする。
\renewcommand{\arraystretch}{\fpeval{1.44*\strip@pt\dimexpr1em\relax/\strip@pt\dimexpr\ht\strutbox+\dp\strutbox\relax}}
\setlength{\delimitershortfall}{0pt}
% amsmath の行列環境と cases 環境を、上下余白を自動確保する cellspace 列 (S) を使う定義へ差し替える。
% 括弧内側の横余白は、行列では \arraycolsep、cases では 0.2em とする。
\newcommand{\fig@cellspace}{\cellspacetoplimit0.2em\cellspacebottomlimit0.2em\let\@ifnextchar\new@ifnextchar}
\def\env@matrix{\fig@cellspace\array{*\c@MaxMatrixCols{>{$}Sc<{$}}}}
\def\endmatrix{\endarray}
\def\env@cases{\fig@cellspace\left\lbrace\array{@{\hskip0.2em}>{$}Sl<{$}@{\quad}>{$}Sl<{$}@{}}}
\makeatother
% 複数行の数式における行間の追加空き (目盛り・注記の標準サイズ 11bp の 0.5 倍)。
\setlength{\jot}{5.5bp}
\frenchspacing
""",
    }
)
