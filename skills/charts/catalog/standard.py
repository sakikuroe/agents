"""figstyle で描画できる色・グラフ・文字書式の一覧カタログを生成するスクリプト。

各グラフに使用する数値は、すべて数式または固定シードの乱数から生成した見本用のデータである。
"""

from itertools import count

import matplotlib.pyplot as plt
import numpy as np
from figstyle import GRAYS, HUES, arrow, cell_label, donut, label, name_lines, plane
from matplotlib.axes import Axes
from matplotlib.transforms import Affine2D

# 座標系はキャンバス左上を原点とする 1/72 インチ (1bp) 単位で統一する。
# 横幅 1080bp は左右余白各 40bp、3 列 (各 304bp)、列間 2 か所 (各 44bp) の合計に一致する。
# 縦幅 2730bp は最下段のキャプション位置 (y = 2700bp) に下余白 30bp を加えた値である。
CANVAS_WIDTH = 1080
CANVAS_HEIGHT = 2730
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
    "color": "gray-600",
    "family": "monospace",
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


# ======== 色見本 ========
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

# 折れ線と信頼帯: 雑音を含む勾配降下の 30 試行について平均と標準偏差を描画する。
ax = sample("plot, fill_between, name_lines", right=56)
# `C0`〜`C2` はテーマの自動配色サイクルにおける 1〜3 番目の色を指す。
for series_color, learning_rate in (("C0", 0.02), ("C1", 0.1), ("C2", 0.5)):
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
    )
    ax.plot(mean_distance, color=series_color, label=rf"$\eta = {learning_rate}$")
name_lines(ax)
ax.set(xlabel="更新の回数", ylabel="谷底までの距離", ylim=0)

# 片対数折れ線: 主役の手法 A のみを青で強調し、各点へモデル規模の注記を添える。
ax = sample("semilogx, name_lines")
for color, marker, method_name, param_counts, asymptote in (
    ("gray-300", "D", "手法 D", (25, 45, 60), 80.5),
    ("gray-400", "^", "手法 C", (22, 86, 300), 84),
    ("gray-500", "s", "手法 B", (12, 30, 88, 300), 85.5),
    ("blue", "o", "手法 A", (8, 22, 60, 150), 88),
):
    param_array = np.array(param_counts)
    accuracy = asymptote - 24 * param_array**-0.45 * {"D": 1, "^": 0.8, "s": 1.4, "o": 1}[marker]
    is_main = color == "blue"
    ax.semilogx(
        param_array,
        accuracy,
        marker=marker,
        color=color,
        label=method_name,
        linewidth=2.25 if is_main else 1.5,
        markersize=7 if is_main else 6,
    )
    if is_main:
        for point, size_label in zip(zip(param_array, accuracy), ("S", "M", "L", "XL")):
            label(ax, size_label, point, "above left", "blue", gap=4)
name_lines(ax)
ax.set(
    xlabel="モデルの大きさ",
    ylabel="正解率 (%)",
    xlim=(4, 1000),
    ylim=(72, 88),
    yticks=range(72, 89, 4),
)
ax.set_xticks([10, 100, 1000], ["10M", "100M", "1B"])

# 時系列と予測区間・目標線: 実績を実線、予測を破線と背景帯で区別する。
ax = sample("plot, axhline, axvspan, name_lines", right=32)
months = np.arange("2024-04", "2025-10", dtype="datetime64[M]")
users = 12 + 46 / (1 + np.exp(-(np.arange(18) - 8) / 2.6)) + 1.5 * np.sin(np.arange(18) * 1.7)
ax.axvspan(months[12], months[-1])
label(ax, "予測", (months[12], 80), "below right")
ax.plot(months[:13], users[:13], color="blue")
ax.plot(months[12:], users[12:], "--", color="blue")
ax.axhline(50, label="目標")
name_lines(ax)
ax.set(ylabel="利用者 (万人)", ylim=(0, 80))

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
    colors=["gray-200", "gray-300", "gray-400", "blue"],
)
for bars in grouped.bar_containers:
    ax.bar_label(bars, [bars.get_label(), "", ""], label_type="center", rotation=90)
ax.bar_label(bars, color="blue", weight="bold")
ax.set(ylabel="正解率 (%)")

# 割合バー付き横棒グラフ: 100% の背景トラックに実測バーを重ねて右端へ比率を並べる。
ax = sample("barh, bar_label", left=66, right=40)
categories, percentages = (
    ["目盛り", "文字", "色", "凡例", "余白", "その他"],
    [62, 48, 41, 29, 24, 8],
)
background_bars = ax.barh(categories, 100, height=0.2, color="gray-100")
ax.barh(categories, percentages, height=0.2, color=[*["blue"] * 5, "gray-400"])
ax.bar_label(background_bars, [f"{value}%" for value in percentages], padding=8, weight="bold")
ax.set(xlim=(0, 100), xticks=[])

# 正負の縦棒グラフ: 増加を青、減少を赤で塗り分ける。
ax = sample("bar, bar_label", left=0)
yoy_changes = np.array([6, 9, 4, -3, -7, -2, 5, 11])
bars = ax.bar(
    [f"{month} 月" for month in range(1, 9)],
    yoy_changes,
    color=np.where(yoy_changes < 0, "red", "blue"),
)
ax.bar_label(bars, fmt="{:+.0f}")
ax.set(ylabel="前の年との差 (%)")

# 積み上げ縦棒グラフ: 各内訳を棒中央へ、合計を最上段の上へ書き、年平均成長率を矢印で示す。
ax = sample("bar, bar_label, arrow, legend", left=0)
years = np.arange(2021, 2026)
cumulative_sales = np.zeros(5)
sales_segments = {
    "新規": ("blue", 14, 1.32),
    "継続": ("blue-mid", 46, 1.08),
    "その他": ("gray-200", 12, 1.02),
}
for segment_name, (color, initial_sales, growth_rate) in reversed(sales_segments.items()):
    segment_sales = np.round(initial_sales * growth_rate ** np.arange(5))
    bars = ax.bar(years, segment_sales, bottom=cumulative_sales, color=color, label=segment_name)
    ax.bar_label(bars, label_type="center")
    cumulative_sales += segment_sales
# 最後に描画した最上段の棒を基準にして、棒の上端へ各年の合計値を配置する。
ax.bar_label(bars, [f"{total:.0f}" for total in cumulative_sales], weight="bold")
arrow(ax, (2021, cumulative_sales[0] + 22), (2025, cumulative_sales[-1] + 22), "gray-500", 1.25)
label(
    ax,
    f"年平均 {(cumulative_sales[-1] / cumulative_sales[0]) ** (1 / 4) - 1:+.0%}",
    (2023, cumulative_sales[[0, -1]].mean() + 22),
    "above left",
    gap=3,
)
ax.set(ylabel="売上 (億円)", ylim=(0, 160))
ax.legend()

# ウォーターフォール図: 前年からの増減要因を累積の開始・終了高さで表現し、補助線でつなぐ。
ax = sample("bar, hlines, bar_label", left=0)
profit_factors = {"前年": 82, "数量": 24, "単価": 15, "原価": -18, "経費": -12}
cumulative_ends = np.cumsum(list(profit_factors.values()))
bar_bottoms = np.array([0, *cumulative_ends[:-1], 0])
bar_tops = np.append(cumulative_ends, cumulative_ends[-1])
bars = ax.bar(
    [*profit_factors, "今年"],
    bar_tops - bar_bottoms,
    bottom=bar_bottoms,
    color=["gray-400", *np.where(bar_tops < bar_bottoms, "red", "blue-mid")[1:-1], "blue"],
)
ax.hlines(
    bar_tops[:-1], np.arange(5), np.arange(1, 6), color="gray-400", linewidth=0.75, zorder=0.5
)
# 開始高さが 0 でない中間要因のみ符号付き (`+`/`-`) で増減額を表示する。
ax.bar_label(
    bars,
    [f"{top - bottom:{'+' if bottom else ''}.0f}" for bottom, top in zip(bar_bottoms, bar_tops)],
    label_type="center",
)
ax.set(ylabel="営業利益 (億円)", yticks=[])

# 100% 帯グラフ (横積み上げ棒グラフ): 年度ごとの構成比推移を示す。
ax = sample("barh, bar_label, legend", left=50)
survey_answers = {
    "毎日": ("blue", [24, 33, 45]),
    "ときどき": ("blue-mid", [41, 39, 34]),
    "使わない": ("gray-200", [35, 28, 21]),
}
cumulative_shares = np.zeros(3)
for answer_label, (color, shares) in survey_answers.items():
    bars = ax.barh(
        ["2023 年", "2024 年", "2025 年"],
        shares,
        left=cumulative_shares,
        color=color,
        label=answer_label,
    )
    ax.bar_label(bars, fmt="{:.0f}%", label_type="center")
    cumulative_shares += shares
ax.legend()

# ドーナツグラフ: 主役「計算」を強調し、残りの内訳を外側へ引き出す。
donut(
    sample("donut", left=90, top=32, height=182),
    {"計算": 56, "通信": 20, "読み込み": 15, "記録": 6, "その他": 3},
    "計算",
)

# ダンベルチャート: 変更前後の応答時間の短縮幅を水平線分で結んで比較する。
ax = sample("hlines, plot, label", left=66)
screens = ["検索", "一覧", "詳細", "会計", "履歴"]
before_sec = [8.2, 6.1, 4.8, 7.4, 3.2]
after_sec = [3.1, 2.6, 3.9, 2.2, 2.4]
ax.hlines(screens, before_sec, after_sec, color="gray-300", linewidth=2)
for times, color, state_label in (
    (before_sec, "gray-400", "変更前"),
    (after_sec, "blue", "変更後"),
):
    ax.plot(times, screens, "o", color=color, markersize=9)
    label(
        ax,
        state_label,
        (times[0], -0.5),
        "above",
        "blue" if color == "blue" else "gray-600",
        gap=4,
    )
ax.set(xlabel="応答時間 (秒)", xlim=0)

# ヒストグラム: サイコロ 4 個の和の分布を描き、20 以上の領域を青で強調する。
ax = sample("hist")
dice_sums = rng.integers(1, 7, (3000, 4)).sum(1)
_, bin_edges, bars = ax.hist(dice_sums, bins=np.arange(3.5, 25.5), color="gray-300")
for bin_left, bar in zip(bin_edges, bars):
    if bin_left > 19:
        bar.set_facecolor("blue")
label(ax, f"20 以上は {np.mean(dice_sums >= 20):.1%}", (25, 250), "left", "blue", gap=0)
ax.set(xlabel="サイコロ 4 個の和", ylabel="回数", xticks=range(4, 25, 4))

# 箱ひげ図: 3 条件の分布比較。
ax = sample("boxplot")
ax.boxplot(
    [rng.normal(mean_val, std_val, 80) for mean_val, std_val in ((5, 1), (6, 1.6), (8, 0.8))],
    tick_labels=["条件 1", "条件 2", "条件 3"],
)
ax.set(ylabel="値", ylim=0)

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
        color="blue" if effect_size > half_width else "gray-400",
        markersize=8,
    )
ax.set(xlabel="読む速さへの効果 (95% 信頼区間)")

# 散布図: 2 つの正規分布クラスタを描画し、群名を近傍へ配置する。
ax = sample("scatter")
for hue, center, group_label, label_pos in (
    ("blue", (-1, -0.6), "群 1", (-2.4, 0.9)),
    ("red", (1.2, 0.8), "群 2", (2.4, -0.4)),
):
    ax.scatter(*rng.normal(center, 0.6, (60, 2)).T, color=hue, alpha=0.85)
    label(ax, group_label, label_pos, "", hue)
ax.set(xlabel="$x_1$", ylabel="$x_2$", xticks=range(-3, 4), yticks=range(-3, 4))

# 減衰振動の曲線と包絡線: 1 周期後のピーク点と包絡線の数式へ注記を添える。
ax = sample("plot, label")
time_values = np.linspace(0, 6, 200)
ax.plot(time_values, np.exp(-0.4 * time_values), "--", color="gray-400")
ax.plot(time_values, np.exp(-0.4 * time_values) * np.cos(3 * time_values), color="blue")
first_peak = (2 * np.pi / 3, np.exp(-0.8 * np.pi / 3))
ax.plot(*first_peak, "o", color="blue", markersize=7)
label(ax, "1 周期後", first_peak, "above right", "blue", gap=5)
label(ax, r"$e^{-0.4t}$", (0.7, np.exp(-0.28)), "above right", gap=2)
ax.set(xlabel="時間 $t$", ylabel="ずれ", ylim=(-1, 1))

# 線形変換の平面図: 単位円の像と行列の 2 つの列ベクトルを矢印で示す。
ax = plane(sample("plane, arrow", top=20, height=204), 1.5)
circle_angles = np.linspace(0, 2 * np.pi, 200)
transform_matrix = np.array([[1.1, 0.5], [0.1, 0.7]])
ax.plot(np.cos(circle_angles), np.sin(circle_angles), color="gray-300")
ax.plot(*transform_matrix @ [np.cos(circle_angles), np.sin(circle_angles)], color="gray-400")
for hue, column_vector, vector_label, label_side in (
    ("blue", transform_matrix[:, 0], r"$\bm{a}_1$", "below"),
    ("red", transform_matrix[:, 1], r"$\bm{a}_2$", "left"),
):
    arrow(ax, (0, 0), column_vector, hue)
    label(ax, vector_label, column_vector / 2, label_side, hue, gap=4)

# 等高線図と最適化軌跡: 楕円状の谷を `sequential_r` で塗り分け、ジグザグの収束経路を重ねる。
ax = sample("contourf, contour")
grid_x, grid_y = np.meshgrid(np.linspace(-3, 3, 200), np.linspace(-2, 2, 200))
surface_z = np.sqrt(grid_x**2 + 6 * grid_y**2)
contour_levels = np.linspace(0, 5.8, 10)
ax.contourf(grid_x, grid_y, surface_z, contour_levels, cmap="sequential_r")
ax.contour(grid_x, grid_y, surface_z, contour_levels, colors="white", linewidths=0.75)
trajectory = [np.array([-2.7, 1.3])]
for _ in range(14):
    trajectory.append(trajectory[-1] * (1 - 0.15 * np.array([1, 11])))
ax.plot(*np.transpose(trajectory), "o-", color="gray-700")
ax.set(xlabel="$w_1$", ylabel="$w_2$", yticks=range(-2, 3))

# 相関行列のヒートマップ: `diverging` カラーマップとカラーバーを組み合わせて示す。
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
fig.colorbar(corr_mesh, ax=ax, ticks=[-1, 0, 1], label="相関")

# 数値入りヒートマップ: 時間帯と曜日別の混雑度を `cell_label` で各マスへ直接書き込む。
ax = sample("pcolormesh, cell_label", left=20)
hours, weekdays = np.arange(9, 19, 2), np.arange(5)
visitors = (
    70 * np.exp(-(((hours - 12.5) / 3) ** 2)) * (1 + 0.35 * np.cos(weekdays * 1.4))[:, None] + 8
)
cell_label(
    ax.pcolormesh(
        [f"{hour} 時" for hour in hours],
        list("月火水木金"),
        visitors,
        edgecolors="white",
        linewidth=1,
    )
)

# リスクマトリクス: `alert` カラーマップを用い、数値の代わりに項目名を `cell_label` で表示する。
ax = sample('cell_label, cmap="alert"', left=56)
severity_levels = ["低", "中", "高"]
risk_items = [
    ["", "書式の乱れ", "回答の遅れ"],
    ["軽い誤記", "", "誤った回答"],
    ["設備の故障", "委託先の停止", "情報の漏洩"],
]
cell_label(
    ax.pcolormesh(
        severity_levels,
        severity_levels,
        np.outer([1, 2, 3], [1, 2, 3]),
        cmap="alert",
        edgecolors="white",
        linewidth=1,
    ),
    risk_items,
)
ax.set(xlabel="起こりやすさ", ylabel="影響の大きさ")
# カテゴリ縦軸は上から順に並ぶため、影響「高」が上段へ来るよう上下を反転させる。
ax.invert_yaxis()

# スモールマルチプル: 5 地域を共有軸で横並び表示し、各パネルで自地域のみを最前面の青で強調する。
fig.text(MARGIN_LEFT, 300 + 290 * 7, "subplots(sharex=True, sharey=True)", **code_style)
top_ratio = 1 - (300 + 290 * 7 + 60) / CANVAS_HEIGHT
bottom_ratio = 1 - (300 + 290 * 7 + 60 + 108) / CANVAS_HEIGHT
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
            color="blue" if region_name == focus_region else "gray-300",
            linewidth=2.25 if region_name == focus_region else 1,
        )
    ax.set_title(focus_region)
fig.axes[-5].set_ylabel("普及率 (%)")
ax.set_xlabel("週")

# ======== 文字と数式の見本 ========
fig.text(MARGIN_LEFT, 2612, "文字と数式", fontsize=16, weight="bold", transform=from_top_left)
for x_pos, style_caption, text_options in (
    (40, "suptitle", {"fontsize": 16, "weight": "bold"}),
    (150, "title", {"weight": "bold"}),
    (230, "text", {}),
    (300, "label", {"fontsize": 11, "color": "gray-600"}),
):
    fig.text(x_pos, 2658, "名前", transform=from_top_left, **text_options)
    fig.text(x_pos, 2700, style_caption, **code_style)
for x_pos, latex_expr, math_caption in (
    (430, r"\begin{bmatrix} 1 & 2 \\ 3 & 4 \end{bmatrix}", "bmatrix"),
    (570, r"\mathcal{L}(\bm{w}) = \frac{1}{n} \sum_{i=1}^{n} \ell_i", "mathcal, bm"),
    (
        830,
        r"\bm{w} - \eta\, \underbrace{\nabla \mathcal{L}(\bm{w})}_{\text{勾配}}",
        "underbrace, text",
    ),
):
    fig.text(x_pos, 2654, f"${latex_expr}$", fontsize=16, va="center", transform=from_top_left)
    fig.text(x_pos, 2700, math_caption, **code_style)
