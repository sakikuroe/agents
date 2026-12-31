"""figstyle で描画できる色・グラフ・文字書式の一覧カタログを生成するスクリプト。

各グラフに使用する数値は、すべて数式または固定シードの乱数から生成した見本用のデータである。

グラフを書くときの手本を兼ねており、見せ方の決まりをコメントに記す。色の選び方は「色見本」の見出しの
直下に、すべてのグラフに共通する決まりは「グラフ見本」の見出しの直下に、種類ごとの決まりは各グラフの
箇所にある。
"""

from itertools import count

import matplotlib.pyplot as plt
import numpy as np
from figstyle import GRAYS, HUES
from matplotlib.axes import Axes
from matplotlib.dates import MonthLocator, num2date
from matplotlib.transforms import Affine2D

# 座標系はキャンバス左上を原点とする 1/72 インチ (1bp) 単位で統一する。
# 横幅 1080bp は左右余白各 40bp、3 列 (各 304bp)、列間 2 か所 (各 44bp) の合計に一致する。
# 縦幅 3020bp は最下段のキャプション位置 (y = 2990bp) に下余白 30bp を加えた値である。
CANVAS_WIDTH = 1080
CANVAS_HEIGHT = 3020
# 3 列グリッドの左余白、1 列の幅、および列どうしの間隔 (bp)。
MARGIN_LEFT = 40
COLUMN_WIDTH = 304
COLUMN_GAP = 44

fig = plt.figure(figsize=(CANVAS_WIDTH / 72, CANVAS_HEIGHT / 72), layout="none")
rng = np.random.default_rng(0)
sample_counter = count()

# 左上原点の bp 座標を `fig.text` へそのまま渡すための座標変換。matplotlib の figure 座標は左下原点かつ
# [0, 1] 正規化のため、寸法で割って上下を反転する。
from_top_left = (
    Affine2D().scale(1 / CANVAS_WIDTH, -1 / CANVAS_HEIGHT).translate(0, 1) + fig.transFigure
)
# 関数名や引数指定を示す等幅テキストの書式。
code_style = {
    "transform": from_top_left,
    "fontsize": 11,
    "color": "gray-800",
    "family": "monospace",
}
# 点や線に添える文字の書式。`annotate` の 3 番目の引数で、2 番目に渡した点からずらす量を (横, 縦) の bp で渡す。
#     点の右上へ置く場合:    (4, 4) と ha="left", va="bottom"
#     点の真上へ置く場合:    (0, 4) と ha="center", va="bottom"
#     線の右端へ置く場合:    (10, 0) と va="center"
#     縦線の上端へ置く場合:  (0, 6) と ha="center", va="bottom"。点は (x, 1) とし、
#                            xycoords=ax.get_xaxis_transform() を加える
# 渡した点が軸の範囲の外にあると、文字は警告なしに消える。`xlim` で線の途中までを見せる場合は、範囲に入る
# 最後の点を渡す。
note_style = {"textcoords": "offset points", "fontsize": 11}
# 縦軸の名前を、軸の上端から 14bp 上へ横書きで置くための書式。`ylabel` は使わない。
# 使う側で渡す横方向の位置は、名前の左端を目盛りの数字の左端にそろえる値で、最も長い数字の桁数で決まる。
#     線と点のグラフ:              1 桁 -21、2 桁 -28、3 桁 -35、`15,000` のような 5 桁 -52
#     縦棒グラフとヒストグラム:    上の値より 10 だけ 0 に近い値
#     目盛りの数字を消したグラフ:  0
# 小数点や負の符号があるとさらに広がるため、描画した画像で左端を見比べて調整する。
name_style = {"xycoords": "axes fraction", **note_style}
# 点を白く縁取り、軸の端でも欠けないようにする書式。`plot` で点を付ける線にだけ渡す。
ring_style = {"markeredgecolor": "white", "markeredgewidth": 0.75, "clip_on": False}
# 矢印の書式。`annotate("", 終点, 始点, arrowprops=...)` に、色と `linewidth` を加えて渡す。
# 矢尻の大きさ `mutation_scale` は `linewidth` が 2 の場合の値で、細い矢印では 7 にする。
arrow_style = {
    "arrowstyle": "->,head_length=0.5,head_width=0.5",
    "mutation_scale": 9,
    "shrinkA": 0,
    "shrinkB": 0,
    "capstyle": "round",
    "joinstyle": "round",
}


def axes(x: float, y: float, width: float, height: float) -> Axes:
    """左上原点の bp 座標 `(x, y)` と寸法 `(width, height)` で新しい `Axes` を配置して返す。"""
    # matplotlib の figure 座標は左下原点かつ [0, 1] 正規化のため、y 軸を反転して比率へ換算する。
    return fig.add_axes(
        (
            x / CANVAS_WIDTH,
            1 - (y + height) / CANVAS_HEIGHT,
            width / CANVAS_WIDTH,
            height / CANVAS_HEIGHT,
        )
    )


def sample(
    caption: str, left: float = 36, right: float = 0, top: float = 44, height: float = 170
) -> Axes:
    """3 列グリッドの次のマスに見本用の `Axes` を作成し、上部に書き方 `caption` を添えて返す。

    `left`・`right`・`top` は目盛り数値や線端ラベル用にマス内から確保する余白 (bp)、`height` は
    グラフ本体の高さ (bp) である。呼び出すたびに内部カウンターが進み、左上から右方向へ順に並ぶ。
    """
    cell_index = next(sample_counter)
    # グラフ見本領域は y = 300bp から始まり、1 行の高さ 290bp で 3 列ごとに折り返す。
    origin_x = MARGIN_LEFT + (COLUMN_WIDTH + COLUMN_GAP) * (cell_index % 3)
    origin_y = 300 + 290 * (cell_index // 3)
    fig.text(origin_x, origin_y, caption, **code_style)
    return axes(origin_x + left, origin_y + top, COLUMN_WIDTH - left - right, height)


def month_label(value: float, position: int) -> str:
    """月を表示し、左端と 1 月にだけ 2 行目へ年を付けた目盛りの文字列を返す。"""
    day = num2date(value)
    return f"{day.month} 月\n" + (f"{day.year} 年" if position == 0 or day.month == 1 else "")


# ======== 色見本 ========
# 色の選び方:
#   - 結論の主役となる系列がある場合は、主役にだけ色を付け、比較対象は灰色の濃淡で描き分ける。
#     値を書き添えるのも主役だけでよい。
#   - 対等な系列を比較する場合は、色を指定しなければ、青、赤、琥珀、緑、紫の順に自動で色が付く。
#   - 複数の図に登場する系列は、どの図でも同じ色になるよう、色を名前で指定する。
#   - 面の色で値を表す場合は、値の意味に合わせてカラーマップを選ぶ。
#         `sequential`    大小のみを表す値 (既定。大きい値ほど明るい)
#         `sequential_r`  大小のみを表し、谷底など小さい側を見せる値 (小さい値ほど明るい)
#         `diverging`     正と負のように、中心から 2 方向に分かれる値
#         `alert`         遅延の日数のように、大きいほど警戒を促す値
#   - 面の上に重ねる線や点は、面の色に紛れないよう `gray-800` にする。

# 左余白 40bp に段階名ラベル幅 46bp を足した x = 86bp を左端とし、右端 x = 1040bp までの幅 954bp へ
# 隙間 6bp を加えた 960bp を 7 色相で等分する。
SWATCH_LEFT = MARGIN_LEFT + 46
SWATCH_STEP = 960 / 7

fig.text(MARGIN_LEFT, 48, "色", fontsize=16, weight="bold", transform=from_top_left)
for hue_index, hue_name in enumerate(HUES):
    fig.text(SWATCH_LEFT + SWATCH_STEP * hue_index, 76, hue_name, **code_style)
    ax = axes(SWATCH_LEFT + SWATCH_STEP * hue_index, 84, SWATCH_STEP - 6, 72)
    ax.imshow(
        np.arange(4)[:, None],
        aspect="auto",
        cmap=plt.matplotlib.colors.ListedColormap(HUES[hue_name]),
    )
    ax.axis("off")
for shade_index, shade_name in enumerate(("light", "mid", "main", "deep")):
    fig.text(MARGIN_LEFT, 97 + 18 * shade_index, shade_name, **code_style)
for start_col, col_span, caption, cmap in (
    (0, 3, "", plt.matplotlib.colors.ListedColormap(list(GRAYS.values()))),
    *(
        (3 + 4 / 3 * cmap_index, 4 / 3, f'cmap="{cmap_name}"', cmap_name)
        for cmap_index, cmap_name in enumerate(("sequential", "alert", "diverging"))
    ),
):
    ax = axes(SWATCH_LEFT + SWATCH_STEP * start_col, 172, SWATCH_STEP * col_span - 6, 28)
    ax.imshow([np.linspace(-1, 1, 256 if caption else len(GRAYS))], aspect="auto", cmap=cmap)
    ax.axis("off")
    fig.text(SWATCH_LEFT + SWATCH_STEP * start_col, 216, caption, **code_style)
fig.text(MARGIN_LEFT, 190, "gray", **code_style)
for gray_index, gray_step in enumerate(GRAYS):
    fig.text(
        SWATCH_LEFT + (SWATCH_STEP * 3 - 6) / len(GRAYS) * (gray_index + 0.5),
        216,
        gray_step,
        ha="center",
        **code_style,
    )

# ======== グラフ見本 ========
fig.text(MARGIN_LEFT, 264, "グラフ", fontsize=16, weight="bold", transform=from_top_left)

# すべてのグラフに共通する決まり:
#   - 値は書き写さず、ファイルから読み込むか、式で計算する。データが更新されても描き直すだけで済む。
#     理論値や説明用に作成した値の場合は、測定値と誤解されないよう、その旨をキャプションに書く。
#   - グラフの中の文字は、軸の名前と単位、系列の名前、注目させたい値にとどめる。
#   - 系列の名前は、凡例と見比べずに済むよう、線の右端や点のそばに `annotate` で書く。
#     `legend` は、積み上げた棒のように、そばに名前を書く場所がない場合にのみ使用する。
#   - 線や点に添える文字は、`blue` の線には `blue-deep` のように、同じ色の最も濃い段階で書く。灰色の線や
#     点には `gray-800` を使う。色を付けた主役が 1 つだけの場合は、主役の名前を太字にする。
#   - 縦に並ぶ名前は、重ならないように上下へずらし、中心の間隔を 14bp 以上空ける。元の位置から離れて
#     対応が分かりにくい場合は、ドーナツグラフと同じように `arrowprops` で細い線を引いて結ぶ。
#   - 面の上に書く文字は、濃い色の上では白、淡い色の上では `gray-900` にする。濃い色は、`amber` と `yellow`
#     を除く基本色、すべての `-deep`、`gray-700` 以上である。`gray-600` の上は、白も `gray-900` も読みにくいため、
#     文字を書かない。
#   - 比較する対象は、同じ軸の上に置くか、目盛りをそろえて隣に並べる。単位の異なる 2 つの量は、左右
#     2 本の縦軸で重ねると線の交点に意味があるように見えるため、上下に分けて横軸をそろえる。
#   - 棒は長さで量を表すため、軸を必ず 0 から始める。線や点の軸は、変化の形を見せる場合は値のある
#     範囲とし、0 と比べた大きさを見せる場合は 0 から始める。
#   - 破線は、目標、予測、理論値のように、測定値ではないものに使用する。
#   - 数値の軸の範囲は、両端が目盛りに一致するようにし、目盛りは 3〜6 個を目安とする。
#   - 10,000 以上の目盛りは、`ax.yaxis.set_major_formatter("{x:,.0f}")` で 3 桁ごとに区切る。
#   - 縦軸の名前か凡例がグラフの上にある場合、題は `ax.set_title("題", pad=32)` で名前より上に置く。
#     横に並べたグラフでは、すべて同じ `pad` にする。
#   - 複数行の文字には `linespacing=1.2` を指定する。
#   - 文字の大きさは `figsize` を変えても変化しない。縮小して読めなくなるのを防ぐため、`figsize` (既定は
#     4.8 × 3.2 インチ、122 × 81 mm) を実際に載せる大きさに合わせる。論文の 1 段のように狭い場所では、
#     載せる大きさの 1.4 倍程度までにする。スライドには、小さめの `figsize` で作成して拡大する。
# 線と点のグラフに共通する決まり:
#   - 軸の線を `set_position(("outward", 6))` でグラフから 6bp 離す。
#   - 正負の両方がある軸では、0 の目盛り線を `gray-400` で濃くする。

# 折れ線と信頼帯: 雑音を含む勾配降下の 30 試行について平均と標準偏差を描画する。帯には縁の線を付けない。
# 線、帯、名前の色をそろえるため、色を名前で指定する。`business` では赤が注意を表すため、赤は使わない。
ax = sample("plot, fill_between", right=56)
for series_color, learning_rate in (("blue", 0.02), ("green", 0.1), ("amber", 0.5)):
    positions = np.full((61, 30), 3.0)
    for step in range(60):
        positions[step + 1] = positions[step] - learning_rate * (
            positions[step] + rng.normal(0, 1, 30)
        )
    distances = np.abs(positions)
    mean_distance, std_distance = distances.mean(1), distances.std(1)
    ax.fill_between(
        range(61),
        mean_distance - std_distance,
        mean_distance + std_distance,
        color=series_color,
        alpha=0.15,
        linewidth=0,
    )
    ax.plot(mean_distance, color=series_color)
    ax.annotate(
        rf"$\eta = {learning_rate}$",
        (60, mean_distance[-1]),
        (10, 0),
        va="center",
        color=f"{series_color}-deep",
        **note_style,
    )
ax.set(xlabel="更新の回数", ylim=(0, 3), xticks=range(0, 61, 20), yticks=range(4))
ax.annotate("谷底までの距離", (0, 1), (-21, 14), **name_style)
ax.spines[["left", "bottom"]].set_position(("outward", 6))

# 片対数折れ線: 主役の手法 A のみを青で強調し、各点へモデル規模の注記を添える。
# 手法 B と C は右端の高さが近いため、名前を 5bp ずつ上下へずらす。
ax = sample("semilogx")
for color, marker, method_name, name_shift, param_counts, asymptote in (
    ("gray-400", "D", "手法 D", 0, (25, 45, 60), 80.5),
    ("gray-600", "^", "手法 C", -5, (22, 86, 300), 84),
    ("gray-700", "s", "手法 B", 5, (12, 30, 88, 300), 85.5),
    ("blue", "o", "手法 A", 0, (8, 22, 60, 150), 88),
):
    param_array = np.array(param_counts)
    accuracy = asymptote - 24 * param_array**-0.45 * {"D": 1, "^": 0.8, "s": 1.4, "o": 1}[marker]
    is_main = color == "blue"
    ax.semilogx(
        param_array,
        accuracy,
        marker=marker,
        color=color,
        linewidth=2.25 if is_main else 1.5,
        markersize=7 if is_main else 6,
        **ring_style,
    )
    ax.annotate(
        method_name,
        (param_array[-1], accuracy[-1]),
        (10, name_shift),
        va="center",
        color="blue-deep" if is_main else "gray-800",
        weight="bold" if is_main else "normal",
        **note_style,
    )
    if is_main:
        for point, size_label in zip(zip(param_array, accuracy), ("S", "M", "L", "XL")):
            ax.annotate(
                size_label, point, (-4, 4), ha="right", va="bottom", color="blue-deep", **note_style
            )
ax.set(
    xlabel="モデルの大きさ",
    xlim=(4, 1000),
    ylim=(72, 88),
    yticks=range(72, 89, 4),
)
ax.set_xticks([10, 100, 1000], ["10M", "100M", "1B"])
ax.annotate("正解率 (%)", (0, 1), (-28, 14), **name_style)
ax.spines[["left", "bottom"]].set_position(("outward", 6))

# 時系列と予測区間・目標線: 実績を実線、予測を破線と背景帯で区別する。
# 目標や節目の線 (`axhline`・`axvline`) と、期間や範囲の帯 (`axvspan`・`axhspan`) は、同じ書式で描く。
ax = sample("plot, axhline, axvspan", right=32)
months = np.arange("2024-04", "2025-10", dtype="datetime64[M]")
users = 12 + 46 / (1 + np.exp(-(np.arange(18) - 8) / 2.6)) + 1.5 * np.sin(np.arange(18) * 1.7)
ax.axvspan(months[12], months[-1], facecolor="gray-100", linewidth=0, zorder=0.4)
ax.annotate("予測", (months[12], 80), (6, -6), va="top", color="gray-800", **note_style)
ax.plot(months[:13], users[:13], color="blue")
ax.plot(months[12:], users[12:], "--", color="blue")
ax.axhline(50, color="gray-700", linewidth=1, linestyle="--", zorder=1.5)
ax.annotate("目標", (months[-1], 50), (10, 0), va="center", color="gray-800", **note_style)
ax.set(ylim=(0, 80), yticks=range(0, 81, 20))
ax.xaxis.set_major_locator(MonthLocator((1, 4, 7, 10)))
ax.xaxis.set_major_formatter(month_label)
ax.annotate("利用者 (万人)", (0, 1), (-28, 14), **name_style)
ax.spines[["left", "bottom"]].set_position(("outward", 6))

# 集合縦棒グラフ: 先頭グループの棒内部に手法名を入れ、主役のみ棒の上に値を表示する。
ax = sample("grouped_bar, bar_label", left=30)
grouped = ax.grouped_bar(
    {
        "以前の版": [91, 71, 48],
        "手法 C": [93, 75, 52],
        "手法 B": [93, 76, 54],
        "手法 A": [95, 78, 57],
    },
    tick_labels=["データ 1", "データ 2", "データ 3"],
    colors=["gray-300", "gray-400", "gray-500", "blue"],
    group_spacing=0.8,
    bar_spacing=0.06,
)
for bars, text_color in zip(grouped.bar_containers, ("gray-900", "gray-900", "gray-900", "white")):
    ax.bar_label(
        bars,
        [bars.get_label(), "", ""],
        label_type="center",
        rotation=90,
        fontsize=11,
        color=text_color,
    )
# 値を書かない棒があり目盛り線を残すため、文字の背後に白い下地を敷いて線が重ならないようにする。
ax.bar_label(
    bars,
    fontsize=11,
    padding=3,
    color="blue",
    weight="bold",
    bbox={"facecolor": "white", "pad": 0},
)
ax.set(xlim=(-0.5, 2.5), ylim=(0, 100), yticks=range(0, 101, 20))
ax.spines["left"].set_visible(False)
ax.tick_params(length=0)
ax.annotate("正解率 (%)", (0, 1), (-25, 14), **name_style)

# 割合バー付き横棒グラフ: 100% の背景トラックに実測バーを重ねて右端へ比率を並べる。
# 横棒グラフは、`ylim` の上下を逆にして項目を上から順に並べ、0 の位置に縦線を引く。背景トラックのない
# 通常の横棒は `height=0.5` とし、値を書かない場合は `ax.grid(True, axis="x")` で縦の目盛り線を引く。
ax = sample("barh, bar_label", left=66, right=40)
categories, percentages = (
    ["目盛り", "文字", "色", "凡例", "余白", "その他"],
    [62, 48, 41, 29, 24, 8],
)
background_bars = ax.barh(categories, 100, height=0.2, color="gray-200")
ax.barh(categories, percentages, height=0.2, color=[*["blue"] * 5, "gray-600"])
ax.bar_label(
    background_bars,
    [f"{value}%" for value in percentages],
    fontsize=11,
    padding=8,
    weight="bold",
)
ax.axvline(0, color="gray-800", linewidth=0.75, zorder=2.5, clip_on=False)
ax.set(xlim=(0, 100), ylim=(5.5, -0.5), xticks=[])
ax.spines[["left", "bottom"]].set_visible(False)
ax.tick_params(length=0)
ax.grid(False)

# 正負の縦棒グラフ: 増加を青、減少を赤で塗り分ける。
# すべての棒に値を書くため、重複する値の軸の数字と目盛り線を消す。値を書かない場合は両方とも残す。
# 正の値だけの場合は、0 の線を引く代わりに軸の下の線 (`bottom`) を残す。
ax = sample("bar, bar_label", left=0)
yoy_changes = np.array([6, 9, 4, -3, -7, -2, 5, 11])
bars = ax.bar(
    [f"{month} 月" for month in range(1, 9)],
    yoy_changes,
    width=0.5,
    color=np.where(yoy_changes < 0, "red", "blue"),
)
# 負の値の先頭は、ハイフンではなく本物のマイナス記号 (U+2212) で書く。
ax.bar_label(bars, fontsize=11, padding=3, fmt=lambda value: f"{value:+.0f}".replace("-", "−"))
ax.axhline(0, color="gray-800", linewidth=0.75, zorder=2.5)
ax.set(xlim=(-0.5, 7.5), ylim=(-10, 15))
ax.spines[["left", "bottom"]].set_visible(False)
ax.tick_params(length=0, labelleft=False)
ax.grid(False)
ax.annotate("前の年との差 (%)", (0, 1), (0, 14), **name_style)

# 積み上げ縦棒グラフ: 各内訳を棒中央へ、合計を最上段の上へ書き、年平均成長率を矢印で示す。
# 棒の境目には白い線を入れる。
ax = sample("bar, bar_label, annotate, legend", left=0)
years = np.arange(2021, 2026)
cumulative_sales = np.zeros(5)
sales_segments = {
    "新規": ("blue", "white", 14, 1.32),
    "継続": ("blue-mid", "gray-900", 46, 1.08),
    "その他": ("gray-300", "gray-900", 12, 1.02),
}
for segment_name, (color, text_color, initial_sales, growth_rate) in reversed(
    sales_segments.items()
):
    segment_sales = np.round(initial_sales * growth_rate ** np.arange(5))
    bars = ax.bar(
        years,
        segment_sales,
        width=0.5,
        bottom=cumulative_sales,
        color=color,
        edgecolor="white",
        linewidth=1,
        label=segment_name,
    )
    ax.bar_label(bars, label_type="center", fontsize=11, color=text_color)
    cumulative_sales += segment_sales
# 最後に描画した最上段の棒を基準にして、棒の上端へ各年の合計値を配置する。
ax.bar_label(
    bars, [f"{total:.0f}" for total in cumulative_sales], fontsize=11, padding=3, weight="bold"
)
ax.annotate(
    "",
    (2025, cumulative_sales[-1] + 22),
    (2021, cumulative_sales[0] + 22),
    arrowprops={**arrow_style, "color": "gray-700", "linewidth": 1.25, "mutation_scale": 7},
)
ax.annotate(
    f"年平均 {(cumulative_sales[-1] / cumulative_sales[0]) ** (1 / 4) - 1:+.0%}",
    (2023, cumulative_sales[[0, -1]].mean() + 22),
    (-3, 3),
    ha="right",
    va="bottom",
    color="gray-800",
    **note_style,
)
ax.set(xlim=(2020.5, 2025.5), ylim=(0, 160), xticks=years)
ax.spines["left"].set_visible(False)
ax.tick_params(length=0, labelleft=False)
ax.grid(False)
ax.annotate("売上 (億円)", (0, 1), (0, 14), **name_style)
ax.legend(ncols=99, loc="lower right", bbox_to_anchor=(1, 1))

# ウォーターフォール図: 前年からの増減要因を累積の開始・終了高さで表現し、補助線でつなぐ。
ax = sample("bar, hlines, bar_label", left=0)
profit_factors = {"前年": 82, "数量": 24, "単価": 15, "原価": -18, "経費": -12}
cumulative_ends = np.cumsum(list(profit_factors.values()))
bar_bottoms = np.array([0, *cumulative_ends[:-1], 0])
bar_tops = np.append(cumulative_ends, cumulative_ends[-1])
bars = ax.bar(
    [*profit_factors, "今年"],
    bar_tops - bar_bottoms,
    width=0.5,
    bottom=bar_bottoms,
    color=["gray-500", *np.where(bar_tops < bar_bottoms, "red", "blue-mid")[1:-1], "blue"],
    edgecolor="white",
    linewidth=1,
)
ax.hlines(
    bar_tops[:-1], np.arange(5), np.arange(1, 6), color="gray-600", linewidth=0.75, zorder=0.5
)
# 開始高さが 0 でない中間要因のみ符号付き (`+`/`−`) で増減額を表示する。
change_labels = ax.bar_label(
    bars,
    [
        f"{top - bottom:{'+' if bottom else ''}.0f}".replace("-", "−")
        for bottom, top in zip(bar_bottoms, bar_tops)
    ],
    label_type="center",
    fontsize=11,
    color="gray-900",
)
# 濃い赤と青の棒に書く文字は、読みやすいよう白にする。
plt.setp(change_labels[3:], color="white")
ax.set(xlim=(-0.5, 5.5), ylim=(0, 125), yticks=[])
ax.spines["left"].set_visible(False)
ax.tick_params(length=0)
ax.annotate("営業利益 (億円)", (0, 1), (0, 14), **name_style)

# 100% 帯グラフ (横積み上げ棒グラフ): 年度ごとの構成比推移を示す。
ax = sample("barh, bar_label, legend", left=50)
survey_answers = {
    "毎日": ("blue", "white", [24, 33, 45]),
    "ときどき": ("blue-mid", "gray-900", [41, 39, 34]),
    "使わない": ("gray-300", "gray-900", [35, 28, 21]),
}
cumulative_shares = np.zeros(3)
for answer_label, (color, text_color, shares) in survey_answers.items():
    bars = ax.barh(
        ["2023 年", "2024 年", "2025 年"],
        shares,
        height=0.5,
        left=cumulative_shares,
        color=color,
        edgecolor="white",
        linewidth=1,
        label=answer_label,
    )
    ax.bar_label(bars, fmt="{:.0f}%", label_type="center", fontsize=11, color=text_color)
    cumulative_shares += shares
ax.axvline(0, color="gray-800", linewidth=0.75, zorder=2.5, clip_on=False)
ax.set(xlim=(0, 100), ylim=(2.5, -0.5))
ax.spines[["left", "bottom"]].set_visible(False)
ax.tick_params(length=0, labelbottom=False)
ax.grid(False)
ax.legend(ncols=99, loc="lower right", bbox_to_anchor=(1, 1))

# ドーナツグラフ: 主役「計算」だけに色を付けて割合を中央へ大きく書き、残りの名前は外側から線で結ぶ。
# 12 時の位置から時計回りに並べる。名前の高さ `name_y` は、輪の中心を 0、外側の半径を 1 とした値である。扇形の
# 中央の高さの 1.1 倍を目安とし、隣の名前と 0.18 以上離す。扇形の中央が輪の右側にある場合は、名前も右側に
# 置き、横の位置を 1.25、`ha` を "left"、`relpos` を (0, 0.5) にする。
# 主役以外の色は、背景に紛れないよう `gray-300` までとする。扇形の境目に白い線が入るため、同じ色が続いてもよい。
ax = sample("pie, annotate", left=90, top=32, height=182)
time_shares = {"計算": 56, "通信": 20, "読み込み": 15, "記録": 6, "その他": 3}
wedges, _ = ax.pie(
    time_shares.values(),
    startangle=90,
    counterclock=False,
    colors=["blue", "gray-600", "gray-400", "gray-300", "gray-300"],
    wedgeprops={"width": 0.32, "edgecolor": "white", "linewidth": 1.5},
)
ax.set(xlim=(-1, 1), ylim=(-1, 1))
ax.text(0, -0.03, f"{time_shares['計算']}%", ha="center", fontsize=28, weight="bold", color="blue")
ax.text(0, -0.13, "計算", ha="center", va="top")
for wedge, name, name_y in zip(wedges[1:], [*time_shares][1:], (-0.59, 0.57, 0.99, 1.17)):
    # 引き出し線は、文字から水平に出し、扇形の中央の向き `wedge_angle` (度) に合わせて折る。
    wedge_angle = (wedge.theta1 + wedge.theta2) / 2
    ax.annotate(
        f"{name} {time_shares[name]}%",
        (np.cos(np.radians(wedge_angle)), np.sin(np.radians(wedge_angle))),
        (-1.25, name_y),
        ha="right",
        va="center",
        fontsize=11,
        color="gray-800",
        arrowprops={
            "arrowstyle": "-",
            "color": "gray-700",
            "linewidth": 0.75,
            "connectionstyle": f"angle,angleA=0,angleB={wedge_angle}",
            "relpos": (1, 0.5),
            "shrinkA": 2,
            "shrinkB": 0,
        },
    )

# ダンベルチャート: 変更前後の応答時間の短縮幅を水平線分で結んで比較する。
# 項目名を縦に並べる点のグラフは、横棒と同じく上から順に並べ、縦軸の線と目盛りを消して縦の目盛り線を引く。
ax = sample("hlines, plot", left=66)
screens = ["検索", "一覧", "詳細", "会計", "履歴"]
before_sec = [8.2, 6.1, 4.8, 7.4, 3.2]
after_sec = [3.1, 2.6, 3.9, 2.2, 2.4]
ax.hlines(screens, before_sec, after_sec, color="gray-400", linewidth=2)
ax.plot(before_sec, screens, "o", color="gray-600", markersize=9, **ring_style)
ax.annotate(
    "変更前",
    (before_sec[0], -0.5),
    (0, 4),
    ha="center",
    va="bottom",
    color="gray-800",
    **note_style,
)
ax.plot(after_sec, screens, "o", color="blue", markersize=9, **ring_style)
ax.annotate(
    "変更後",
    (after_sec[0], -0.5),
    (0, 4),
    ha="center",
    va="bottom",
    color="blue-deep",
    **note_style,
)
ax.set(xlabel="応答時間 (秒)", xlim=(0, 10), ylim=(4.5, -0.5), xticks=range(0, 11, 2))
ax.spines["left"].set_visible(False)
ax.spines["bottom"].set_position(("outward", 6))
ax.tick_params(axis="y", length=0)
ax.grid(False)
ax.grid(True, axis="x")

# ヒストグラム: サイコロ 4 個の和の分布を描き、20 以上の領域を青で強調する。
# 棒の境目に白い線を入れ、縦軸の線と目盛りを消す。横軸は数値なので、目盛りを残す。
ax = sample("hist")
dice_sums = rng.integers(1, 7, (3000, 4)).sum(1)
_, bin_edges, bars = ax.hist(
    dice_sums, bins=np.arange(3.5, 25.5), color="gray-400", edgecolor="white", linewidth=1
)
for bin_left, bar in zip(bin_edges, bars):
    if bin_left > 19:
        bar.set_facecolor("blue")
ax.text(
    25,
    250,
    f"20 以上は {np.mean(dice_sums >= 20):.1%}",
    ha="right",
    va="center",
    fontsize=11,
    color="blue-deep",
)
ax.set(
    xlabel="サイコロ 4 個の和",
    xlim=(3, 25),
    ylim=(0, 400),
    xticks=range(4, 25, 4),
    yticks=range(0, 401, 100),
)
ax.spines["left"].set_visible(False)
ax.tick_params(axis="y", length=0)
ax.annotate("回数", (0, 1), (-25, 14), **name_style)

# 箱ひげ図: 3 条件の分布比較。
ax = sample("boxplot")
ax.boxplot(
    [rng.normal(mean_val, std_val, 80) for mean_val, std_val in ((5, 1), (6, 1.6), (8, 0.8))],
    tick_labels=["条件 1", "条件 2", "条件 3"],
    widths=0.4,
)
ax.set(ylim=(0, 12.5), yticks=np.arange(0, 12.6, 2.5))
ax.tick_params(axis="x", length=0)
ax.annotate("値", (0, 1), (-38, 14), **name_style)
ax.spines[["left", "bottom"]].set_position(("outward", 6))

# 誤差棒付き点プロット: 95% 信頼区間が 0 をまたがない有意な項目のみを青で強調する。
ax = sample("errorbar", left=78)
for factor_name, effect_size, half_width in (
    ("文字の大きさ", 0.42, 0.13),
    ("行間", 0.27, 0.12),
    ("配色", 0.08, 0.15),
    ("余白", 0.19, 0.11),
    ("書体", -0.06, 0.14),
):
    ax.errorbar(
        effect_size,
        factor_name,
        xerr=half_width,
        fmt="o",
        color="blue" if effect_size > half_width else "gray-600",
        markersize=8,
        elinewidth=1.5,
        markeredgecolor="white",
        markeredgewidth=0.75,
    )
ax.axvline(0, color="gray-400", linewidth=0.75, zorder=0.5)
ax.set(
    xlabel="読む速さへの効果 (95% 信頼区間)",
    xlim=(-0.2, 0.6),
    ylim=(4.5, -0.5),
    xticks=[-0.2, 0, 0.2, 0.4, 0.6],
)
ax.spines["left"].set_visible(False)
ax.spines["bottom"].set_position(("outward", 6))
ax.tick_params(axis="y", length=0)
ax.grid(False)
ax.grid(True, axis="x")

# 散布図: 2 つの正規分布クラスタを描画し、群名を近傍へ配置する。目盛り線は縦横の両方に引く。
ax = sample("scatter")
point_style = {"alpha": 0.85, "edgecolors": "white", "linewidths": 0.75, "clip_on": False}
ax.scatter(*rng.normal((-1, -0.6), 0.6, (60, 2)).T, color="blue", **point_style)
ax.text(-2.4, 0.9, "群 1", ha="center", va="center", fontsize=11, color="blue-deep")
ax.scatter(*rng.normal((1.2, 0.8), 0.6, (60, 2)).T, color="red", **point_style)
ax.text(2.4, -0.4, "群 2", ha="center", va="center", fontsize=11, color="red-deep")
ax.axhline(0, color="gray-400", linewidth=0.75, zorder=0.5)
ax.axvline(0, color="gray-400", linewidth=0.75, zorder=0.5)
ax.grid(True)
ax.set(xlabel="$x_1$", xlim=(-3, 3), ylim=(-3, 3), xticks=range(-3, 4), yticks=range(-3, 4))
ax.annotate("$x_2$", (0, 1), (-27, 14), **name_style)
ax.spines[["left", "bottom"]].set_position(("outward", 6))

# 減衰振動の曲線と包絡線: 1 周期後のピーク点と包絡線の数式へ注記を添える。
ax = sample("plot, annotate")
time_values = np.linspace(0, 6, 200)
ax.plot(time_values, np.exp(-0.4 * time_values), "--", color="gray-600")
ax.plot(time_values, np.exp(-0.4 * time_values) * np.cos(3 * time_values), color="blue")
first_peak = (2 * np.pi / 3, np.exp(-0.8 * np.pi / 3))
ax.plot(*first_peak, "o", color="blue", markersize=7, **ring_style)
ax.annotate("1 周期後", first_peak, (5, 5), va="bottom", color="blue-deep", **note_style)
ax.annotate(
    r"$e^{-0.4t}$", (0.7, np.exp(-0.28)), (2, 2), va="bottom", color="gray-800", **note_style
)
ax.axhline(0, color="gray-400", linewidth=0.75, zorder=0.5)
ax.set(xlabel="時間 $t$", ylim=(-1, 1), xticks=range(0, 7, 2), yticks=np.arange(-1, 1.1, 0.5))
ax.annotate("ずれ", (0, 1), (-37, 14), **name_style)
ax.spines[["left", "bottom"]].set_position(("outward", 6))

# 線形変換の平面図: 単位円の像と行列の 2 つの列ベクトルを矢印で示す。
# 図形やベクトルを描く平面は、縦横の縮尺をそろえ、枠と目盛りの代わりに原点を通る線を薄く引く。
ax = sample('set(aspect="equal"), annotate', top=20, height=204)
ax.set(xlim=(-1.5, 1.5), ylim=(-1.5, 1.5), aspect="equal", xticks=[], yticks=[])
ax.spines[:].set_visible(False)
ax.axhline(0, color="gray-400", linewidth=0.75, zorder=0.5)
ax.axvline(0, color="gray-400", linewidth=0.75, zorder=0.5)
circle_angles = np.linspace(0, 2 * np.pi, 200)
transform_matrix = np.array([[1.1, 0.5], [0.1, 0.7]])
ax.plot(np.cos(circle_angles), np.sin(circle_angles), color="gray-400")
ax.plot(*transform_matrix @ [np.cos(circle_angles), np.sin(circle_angles)], color="gray-600")
vector_a1, vector_a2 = transform_matrix.T
ax.annotate("", vector_a1, (0, 0), arrowprops={**arrow_style, "color": "blue", "linewidth": 2})
ax.annotate(
    r"$\bm{a}_1$", vector_a1 / 2, (0, -4), ha="center", va="top", color="blue-deep", **note_style
)
ax.annotate("", vector_a2, (0, 0), arrowprops={**arrow_style, "color": "red", "linewidth": 2})
ax.annotate(
    r"$\bm{a}_2$", vector_a2 / 2, (-4, 0), ha="right", va="center", color="red-deep", **note_style
)

# 等高線図と最適化軌跡: 楕円状の谷を `sequential_r` で塗り分け、ジグザグの収束経路を重ねる。
# 面の色で値を表すグラフ (`contourf`・`pcolormesh`・`imshow`) は、軸の線、目盛り、目盛り線をすべて消す。
ax = sample("contourf, contour")
grid_x, grid_y = np.meshgrid(np.linspace(-3, 3, 200), np.linspace(-2, 2, 200))
surface_z = np.sqrt(grid_x**2 + 6 * grid_y**2)
contour_levels = np.linspace(0, 5.8, 10)
ax.contourf(grid_x, grid_y, surface_z, contour_levels, cmap="sequential_r")
ax.contour(grid_x, grid_y, surface_z, contour_levels, colors="white", linewidths=0.75)
trajectory = [np.array([-2.7, 1.3])]
for _ in range(14):
    trajectory.append(trajectory[-1] * (1 - 0.15 * np.array([1, 11])))
ax.plot(*np.transpose(trajectory), "o-", color="gray-800", **ring_style)
ax.set(xlabel="$w_1$", xticks=range(-2, 3, 2), yticks=range(-2, 3))
ax.spines[:].set_visible(False)
ax.tick_params(length=0, pad=8)
ax.grid(False)
ax.annotate("$w_2$", (0, 1), (-21, 14), **name_style)

# 相関行列のヒートマップ: `diverging` カラーマップとカラーバーを組み合わせて示す。
# `diverging` では、0 が中心の色になるよう、`vmin` と `vmax` を 0 から等しい幅にする。
ax = sample("pcolormesh, colorbar", left=52, right=76)
factor_samples = rng.normal(size=(8, 2)) @ rng.normal(size=(2, 400)) + rng.normal(size=(8, 400))
corr_mesh = ax.pcolormesh(
    np.corrcoef(factor_samples),
    cmap="diverging",
    vmin=-1,
    vmax=1,
    edgecolors="white",
    linewidth=1,
)
ax.set(
    aspect="equal",
    xticks=np.arange(8) + 0.5,
    yticks=np.arange(8) + 0.5,
    xticklabels=range(1, 9),
    yticklabels=range(1, 9),
)
ax.invert_yaxis()
ax.spines[:].set_visible(False)
ax.tick_params(length=0, pad=8)
ax.grid(False)
colorbar = fig.colorbar(corr_mesh, cax=ax.inset_axes((1.04, 0, 0.04, 1)), ticks=[-1, 0, 1])
colorbar.outline.set_visible(False)
colorbar.ax.tick_params(length=0)
colorbar.ax.annotate("相関", (0, 1), (0, 14), **name_style)

# 数値入りヒートマップ: 時間帯と曜日別の混雑度を各マスへ直接書き込む。
# 値を読み取れるため、カラーバーは付けない。文字の色は、マスの塗り色の赤、緑、青 (各 0〜1) の合計が 1.5 より
# 小さければ白にする。この境目は、どのテーマとカラーマップでも使える。
ax = sample("pcolormesh, text", left=20)
hours, weekdays = np.arange(9, 19, 2), np.arange(5)
visitors = (
    70 * np.exp(-(((hours - 12.5) / 3) ** 2)) * (1 + 0.35 * np.cos(weekdays * 1.4))[:, None] + 8
)
visitor_mesh = ax.pcolormesh(
    [f"{hour} 時" for hour in hours],
    list("月火水木金"),
    visitors,
    edgecolors="white",
    linewidth=1,
)
# 列と行に名前を渡すと、マスの中心の座標は 0、1、2 の順になる。
for (row, column), value in np.ndenumerate(visitors):
    ax.text(
        column,
        row,
        f"{value:.0f}",
        ha="center",
        va="center",
        fontsize=11,
        color="white" if sum(visitor_mesh.to_rgba(value)[:3]) < 1.5 else "gray-900",
    )
ax.invert_yaxis()
ax.spines[:].set_visible(False)
ax.tick_params(length=0, pad=8)
ax.grid(False)

# リスクマトリクス: `alert` カラーマップを用い、数値の代わりに項目名をマスへ書く。
ax = sample('pcolormesh, text, cmap="alert"', left=56)
severity_levels = ["低", "中", "高"]
risk_items = [
    ["", "書式の乱れ", "回答の遅れ"],
    ["軽い誤記", "", "誤った回答"],
    ["設備の故障", "委託先の停止", "情報の漏洩"],
]
risk_scores = np.outer([1, 2, 3], [1, 2, 3])
risk_mesh = ax.pcolormesh(
    severity_levels, severity_levels, risk_scores, cmap="alert", edgecolors="white", linewidth=1
)
for (row, column), score in np.ndenumerate(risk_scores):
    ax.text(
        column,
        row,
        risk_items[row][column],
        ha="center",
        va="center",
        fontsize=11,
        color="white" if sum(risk_mesh.to_rgba(score)[:3]) < 1.5 else "gray-900",
    )
ax.set(xlabel="起こりやすさ")
ax.spines[:].set_visible(False)
ax.tick_params(length=0, pad=8)
ax.grid(False)
ax.annotate("影響の大きさ", (0, 1), (-19, 14), **name_style)

# 表と横棒グラフ: 正確な値を表で示し、比べたい値だけを同じ行の棒で見せる。
# 1 行の高さを 1 として、本文の i 行目を y = i、見出しを y = -1 に置く。1 行は 35bp 前後の高さにする。名前の列は
# 左、数値の列は右にそろえ、列の横の位置は、描画した画像で文字の幅に合わせて調整する。棒が不要なら
# `inset_axes` 以降を省く。合計の行を加える場合は、太字にして上の線を `gray-400` にする。
fig.text(MARGIN_LEFT, 300 + 290 * 7, "text, hlines, inset_axes, barh", **code_style)
ax = axes(MARGIN_LEFT, 300 + 290 * 7 + 24, CANVAS_WIDTH - 2 * MARGIN_LEFT, 210)
table_header = ["問い合わせの種類", "件数", "平均の対応時間 (分)", "解決した割合"]
table_rows = [
    ["料金", "1,240", "6.2", 92],
    ["配送", "980", "8.5", 88],
    ["返品", "610", "14.8", 61],
    ["会員登録", "430", "4.1", 95],
    ["その他", "270", "9.7", 83],
]
for column, (x, align) in enumerate(((10, "left"), (300, "right"), (500, "right"))):
    ax.text(x, -1, table_header[column], ha=align, va="center_baseline", fontsize=11, weight="bold")
    for row, cells in enumerate(table_rows):
        ax.text(x, row, cells[column], ha=align, va="center_baseline", fontsize=11)
ax.text(560, -1, table_header[3], va="center_baseline", fontsize=11, weight="bold")
# 線は、上下の端を `gray-900`、見出しの下を `gray-700`、本文の行の間を `gray-300` とする。
line_colors = ["gray-900", "gray-700", *["gray-300"] * 4, "gray-900"]
ax.hlines(np.arange(-1.5, 5), 0, 1000, color=line_colors, linewidth=0.75, clip_on=False)
ax.set(xlim=(0, 1000), ylim=(4.5, -1.5))
ax.axis("off")
bar_ax = ax.inset_axes((0.56, 0, 0.38, 1), sharey=ax)
resolved_rates = [cells[3] for cells in table_rows]
bars = bar_ax.barh(
    range(5),
    resolved_rates,
    height=0.4,
    color=np.where(np.array(resolved_rates) < 70, "red", "gray-400"),
)
bar_ax.bar_label(bars, fmt="{:.0f}%", fontsize=11, padding=6)
# 棒の始まりをそろえて見せる 0 の線は、見出しの下から最後の行の下まで引く。
bar_ax.vlines(0, -0.5, 4.5, color="gray-800", linewidth=0.75, zorder=2.5, clip_on=False)
bar_ax.set(xlim=(0, 100))
bar_ax.axis("off")

# スモールマルチプル: 5 地域を共有軸で横並び表示し、各パネルで自地域のみを最前面の青で強調する。
# 結論の主役が 1 つの地域の場合は、その地域のパネルだけを青にし、ほかのパネルの自地域は `gray-800` にする。
fig.text(MARGIN_LEFT, 300 + 290 * 8, "subplots(sharex=True, sharey=True)", **code_style)
top_ratio = 1 - (300 + 290 * 8 + 60) / CANVAS_HEIGHT
bottom_ratio = 1 - (300 + 290 * 8 + 60 + 108) / CANVAS_HEIGHT
subplot_grid = fig.add_gridspec(
    1,
    5,
    left=(MARGIN_LEFT + 36) / CANVAS_WIDTH,
    right=1 - MARGIN_LEFT / CANVAS_WIDTH,
    top=top_ratio,
    bottom=bottom_ratio,
    wspace=0.16,
)
adoption_rates = {"地域 A": 0.35, "地域 B": 0.16, "地域 C": 0.09, "地域 D": 0.22, "地域 E": 0.05}
for ax, focus_region in zip(subplot_grid.subplots(sharex=True, sharey=True), adoption_rates):
    # 主役の線が背後の灰色線に隠れないよう、主役を最後にソートして描画する。
    for region_name, rate in sorted(
        adoption_rates.items(), key=lambda item: item[0] == focus_region
    ):
        ax.plot(
            100 * (1 - np.exp(-rate * np.arange(21))),
            color="blue" if region_name == focus_region else "gray-400",
            linewidth=2.25 if region_name == focus_region else 1,
        )
    ax.set_title(focus_region, pad=32)
    ax.set(ylim=(0, 100), xticks=range(0, 21, 5), yticks=range(0, 101, 25))
    ax.spines[["left", "bottom"]].set_position(("outward", 6))
# 縦軸の数字は左端のグラフにだけ付くため、残りの 4 つでは縦軸の線と目盛りも消す。
for inner_ax in fig.axes[-4:]:
    inner_ax.spines["left"].set_visible(False)
    inner_ax.tick_params(axis="y", length=0)
fig.axes[-5].annotate("普及率 (%)", (0, 1), (-35, 14), **name_style)
ax.set_xlabel("週")

# ======== 文字と数式の見本 ========
fig.text(MARGIN_LEFT, 2902, "文字と数式", fontsize=16, weight="bold", transform=from_top_left)
for x_pos, style_caption, text_options in (
    (40, "suptitle", {"fontsize": 16, "weight": "bold"}),
    (150, "title", {"weight": "bold"}),
    (230, "text", {}),
    (300, "label", {"fontsize": 11, "color": "gray-800"}),
):
    fig.text(x_pos, 2948, "名前", transform=from_top_left, **text_options)
    fig.text(x_pos, 2990, style_caption, **code_style)
for x_pos, latex_expr, math_caption in (
    (430, r"\begin{bmatrix} 1 & 2 \\ 3 & 4 \end{bmatrix}", "bmatrix"),
    (570, r"\mathcal{L}(\bm{w}) = \frac{1}{n} \sum_{i=1}^{n} \ell_i", "mathcal, bm"),
    (
        830,
        r"\bm{w} - \eta\, \underbrace{\nabla \mathcal{L}(\bm{w})}_{\text{勾配}}",
        "underbrace, text",
    ),
):
    fig.text(x_pos, 2944, f"${latex_expr}$", fontsize=16, va="center", transform=from_top_left)
    fig.text(x_pos, 2990, math_caption, **code_style)
