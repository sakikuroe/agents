"""色とテーマの定義および `matplotlib.rcParams` による既定の見た目を設定するモジュール。

このモジュールを読み込むと、`standard` テーマが即座に適用され、PGF (LuaLaTeX) バックエンドと
figstyle 共通の組版・配色設定が有効になる。
"""

import matplotlib
from matplotlib import colors, cycler

# ======== 色とテーマの定義 ========
# テーマごとの配色の定義。
# 各キーの意味は次のとおりである。
#   grays     gray-100 から gray-900 までの 9 段階の 16 進色コード
#   hues      各色相の 4 段階 (light・mid・main・deep) の 16 進色コード
#   cycle     色指定を省略した複数系列に順番に割り当てる色名
#   sequence  カラーマップ `sequential` が等間隔に通過する 11 色の 16 進色コード
#
# 灰色の明度 (OKLCH の L を 0〜100 で表した値) は、白から 3.5、4.5、5.5 と、差を 1 ずつ広げて下げる。順に 96.5、92、
# 86.5、80、72.5、64、54.5、44、32.5 とする。重ねて使う淡い面は細かく選べ、線と文字に使う濃い側は、はっきり分かれる。
#
# 各色相の明度は、灰色の段か、隣り合う 2 段の中間から選ぶ。`standard` の blue・red・green・purple・rose は、次の条件を
# 満たす最も明るい段とする。
#   light  94.4  `gray-100` の面に重ねても、見分けられる
#   mid    86.5  light に重ねた細い帯が見える
#   main   54.5  面に載せた白い文字が読める (明暗比 4.5 以上)
#   deep   49.4  light に載せた文字として読める (明暗比 4.5 以上)
# amber と yellow は、暗くすると茶色に見えるため、main を最も鮮やかに出る段 (76.4 と 86.5) とし、黒い文字を載せる。
# `business` は、落ち着いた印象にするため、上の 5 色の mid と main を半段、deep を 1 段暗くする。
#
# 鮮やかさ (OKLCH の C) は、main では画面に出せる最大の 88% (`business` は 75%) とし、0.16 (`business` は 0.12) を上限と
# する。ほかの段は、白と黒で 0 になる正弦曲線 sin(πL/100) に比例して弱める。
THEMES = {
    "standard": {
        "grays": "F2F3F5 E2E5E9 CED3DA B7BEC8 9EA7B3 828D9B 66717F 495461 2C3540",
        "hues": {
            "blue": "E1EEF9 B8D7EF 2377AB 1D6895",
            "red": "FDE6E5 FAC3BF BB3F42 AA2D33",
            "amber": "FDE8D7 FAC79B F59A37 744615",
            "yellow": "FEF3D5 FCE39C F9CE44 635015",
            "green": "E2F1E9 BADCCA 25835D 1F7251",
            "purple": "EFE9FD D8CAF9 7E55BF 7045AF",
            "rose": "FDE5EE F7C1D6 B33F76 A22D68",
        },
        "cycle": ("blue", "red", "amber", "green", "purple"),
        # `blue-main` から青緑と黄緑を経て `yellow-mid` へ進む 11 色。値の大小を明るさの順で読み取れるよう、
        # 明度を単調に上げる。中間は濁って見えないよう、明度を等間隔よりも高くする。
        "sequence": "2377AB 2F8AB5 3E9CBC 4FADC0 63BCC1 79C9BE 90D4B7 A9DDAE C4E3A2 E1E49A FCE39C",
    },
    "business": {
        "grays": "F3F3F4 E4E4E6 D2D2D4 BCBEC0 A4A6A9 8A8C90 6E7074 515256 333437",
        "hues": {
            "blue": "E4EDFA B0CBF0 3161A4 1B4379",
            "red": "FAE7E5 EDBAB4 9A413C 742421",
            "amber": "FAEAD6 F1CC9E E1A555 6B4C22",
            "yellow": "FCF3DC F8E3AD F2CF71 625023",
            "green": "E4EFEB B2D1C4 2F6F59 1F4D3D",
            "purple": "EFE9F9 CFC0EA 6F4E9A 4F3174",
            "rose": "F9E7EC EAB9C9 954062 6F2344",
        },
        # 赤は悪化や警戒を示す特別な用途に温存するため、自動系列配色には含めない。
        "cycle": ("blue", "gray-600", "amber", "green", "purple"),
        # `standard` と同じ方針で定めた 11 色。濃く落ち着いた配色に合わせ、青い端は `blue-deep` とする。
        "sequence": "1B4379 265C8D 32759D 418CA9 53A1B0 68B5B4 81C5B3 9CD3AE BBDCA7 DCE1A4 F8E3AD",
    },
}

# 現在有効なテーマの灰色 (キーは 100〜900 の 9 段階) と色相 (キーは色名、値は 4 段階のタプル)。
# `from figstyle import GRAYS, HUES` で取り込んだ参照先にも変更が反映されるよう、
# `use` は辞書オブジェクト自体を差し替えず中身のみを更新する。
GRAYS: dict[int, str] = {}
HUES: dict[str, tuple[str, ...]] = {}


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
        "gray": GRAYS[800],
        "grey": GRAYS[800],
        "orange": named_colors["amber"],
        "black": GRAYS[900],
        "k": GRAYS[900],
        "b": named_colors["blue"],
        "r": named_colors["red"],
        "g": named_colors["green"],
        "y": named_colors["yellow"],
    }


def _register_colormaps(sequence: str) -> None:
    """現在のテーマ色から `sequential`・`alert`・`diverging` とその反転版を生成し、matplotlib へ登録する。

    `sequence` は、`sequential` が等間隔に通過する 11 色の 16 進色コードを空白で区切った文字列である。
    """
    light, mid, main, deep = range(4)
    alert_colors = (
        HUES["yellow"][light],
        HUES["amber"][mid],
        HUES["amber"][main],
        HUES["red"][main],
        HUES["red"][deep],
    )
    colormaps = {
        "sequential": _codes(sequence),
        # `alert` と `diverging` の数値は、各色を置く位置 (0〜1) である。値の差と明るさの差が揃うよう、
        # 隣り合う色の明度の差におおむね比例させる。
        "alert": list(zip((0, 0.2, 0.4, 0.85, 1), alert_colors)),
        # 青の濃い側 (light を除く)、中央の `gray-100`、赤の淡い側 (light を除く) の順に並べる。
        "diverging": list(
            zip(
                (0, 0.08, 0.4, 0.5, 0.6, 0.92, 1),
                (*HUES["blue"][:light:-1], GRAYS[100], *HUES["red"][mid:]),
            )
        ),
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
    副作用として `GRAYS`・`HUES`、matplotlib の名前付き色マップ、カラーマップ、
    および `rcParams` の配色設定を更新する。`THEMES` に存在しない名前を渡した場合は `ValueError` を送出する。
    """
    # テーマ名の妥当性を確認し、モジュール内の共有辞書をインプレースで更新する。
    if theme not in THEMES:
        raise ValueError(f"unknown theme {theme!r} (choose from {', '.join(THEMES)})")
    settings = THEMES[theme]
    GRAYS.update(zip(range(100, 1000, 100), _codes(settings["grays"])))
    HUES.update({hue: _codes(codes) for hue, codes in settings["hues"].items()})

    # matplotlib 側の内部キャッシュを確実に無効化するため、update ではなく 1 件ずつ代入する。
    named_colors = _color_names()
    for name, value in named_colors.items():
        colors.get_named_colors_mapping()[name] = value

    # カラーマップと rcParams のテーマ依存項目を更新する。
    _register_colormaps(settings["sequence"])
    # `legend.labelcolor` はカスタム色名を受け付けないため、16 進色コードを直接設定する。
    matplotlib.rcParams["legend.labelcolor"] = GRAYS[700]
    matplotlib.rcParams["axes.prop_cycle"] = cycler(
        color=[named_colors[name] for name in settings["cycle"]]
    )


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
        "xtick.labelcolor": "gray-800",
        "ytick.labelcolor": "gray-800",
        "xtick.color": "gray-800",
        "ytick.color": "gray-800",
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
        "axes.edgecolor": "gray-800",
        "axes.linewidth": 0.75,
        "axes.grid": True,
        "axes.grid.axis": "y",
        "axes.axisbelow": True,
        "grid.color": "gray-200",
        "grid.linewidth": 0.75,
        "xaxis.labellocation": "right",
        "axes.xmargin": 0,
        "axes.ymargin": 0,
        "axes.formatter.useoffset": False,
        "axes.formatter.limits": (-12, 12),
        "date.autoformatter.year": "%Y 年",
        # 何年・何月・何日の目盛りかが分かるよう、月には年を、日には月を、時刻には月日を添える。
        # 目盛りの多い軸で隣と重なるのを防ぐため、年と月日は 2 行目に書き、年は数字だけにする。
        "date.autoformatter.month": "%-m 月\n%Y",
        "date.autoformatter.day": "%-m/%-d",
        "date.autoformatter.hour": "%-H:%M\n%-m/%-d",
        "date.autoformatter.minute": "%-H:%M\n%-m/%-d",
        "lines.linewidth": 1.75,
        "lines.markersize": 6,
        "lines.solid_capstyle": "round",
        "lines.solid_joinstyle": "round",
        "lines.dash_capstyle": "butt",
        "lines.dashed_pattern": (3, 3),
        "lines.scale_dashes": True,
        "hatch.color": "gray-600",
        "errorbar.capsize": 0,
        "patch.linewidth": 0,
        "patch.facecolor": "blue-light",
        "boxplot.patchartist": True,
        "boxplot.showcaps": False,
        "boxplot.boxprops.linewidth": 0,
        "boxplot.whiskerprops.color": "gray-600",
        "boxplot.whiskerprops.linewidth": 1,
        "boxplot.medianprops.color": "blue",
        "boxplot.medianprops.linewidth": 2,
        "boxplot.flierprops.markerfacecolor": "gray-600",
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
