"""figstyle で描けるものと、その見た目の一覧。値はどれも、式か乱数から作った見本用のもの。"""

from itertools import count

import matplotlib.pyplot as plt
import numpy as np
from figstyle import GRAYS, HUES, arrow, cell_label, donut, label, name_lines, plane

WIDTH, HEIGHT = 1080, 2730  # 座標は、左上を原点にした 1/72 インチ単位で書く
LEFT, COLUMN, GAP = 40, 304, 44  # 左端と、1 列の幅、列の間
fig = plt.figure(figsize=(WIDTH / 72, HEIGHT / 72), layout="none")
random = np.random.default_rng(0)
numbers = count()


def axes(x, y, width, height):
    return fig.add_axes((x / WIDTH, 1 - (y + height) / HEIGHT, width / WIDTH, height / HEIGHT))


def write(x, y, text, **options):
    fig.text(x / WIDTH, 1 - y / HEIGHT, text, **{"va": "baseline", **options})


def code(x, y, text, **options):
    write(x, y, text, fontsize=11, color="gray-600", family="monospace", **options)


def sample(text, left=36, right=0, top=44, height=170):
    """次の枠を作り、上に書き方を添える。left と right は、目盛りや名前を書くための空き。"""
    number = next(numbers)
    x, y = LEFT + (COLUMN + GAP) * (number % 3), 300 + 290 * (number // 3)
    code(x, y, text)
    return axes(x + left, y + top, COLUMN - left - right, height)


write(LEFT, 48, "色", fontsize=16, weight="bold")
START, STEP = LEFT + 46, 960 / 7  # 色見本の左端と、1 色の間隔 (うち 6 は隙間)
for i, hue in enumerate(HUES):  # 横に色、縦に 4 段階
    code(START + STEP * i, 76, hue)
    ax = axes(START + STEP * i, 84, STEP - 6, 72)
    ax.imshow(
        np.arange(4)[:, None], aspect="auto", cmap=plt.matplotlib.colors.ListedColormap(HUES[hue])
    )
    ax.axis("off")
for i, step in enumerate(("light", "mid", "main", "deep")):
    code(LEFT, 97 + 18 * i, step)
for column, columns, text, cmap in (
    (0, 3, "", plt.matplotlib.colors.ListedColormap(list(GRAYS.values()))),
    *(
        (3 + 4 / 3 * i, 4 / 3, f'cmap="{name}"', name)
        for i, name in enumerate(("sequential", "alert", "diverging"))
    ),
):
    ax = axes(START + STEP * column, 172, STEP * columns - 6, 28)
    ax.imshow([np.linspace(0, 1, 256 if text else len(GRAYS))], aspect="auto", cmap=cmap)
    ax.axis("off")
    code(START + STEP * column, 216, text)
code(LEFT, 190, "gray")
for i, step in enumerate(GRAYS):
    code(START + (STEP * 3 - 6) / len(GRAYS) * (i + 0.5), 216, step, ha="center")

write(LEFT, 264, "グラフ", fontsize=16, weight="bold")

ax = sample("plot, fill_between, name_lines", right=56)
# C0 から始まる名前は、系列に使う色の順番
for hue, rate in (("C0", 0.02), ("C1", 0.1), ("C2", 0.5)):
    place = np.full((61, 30), 3.0)  # 誤差のある傾きをたどる計算を、30 回ずつ行う
    for step in range(60):
        place[step + 1] = place[step] - rate * (place[step] + random.normal(0, 1, 30))
    loss = np.abs(place)
    mean, spread = loss.mean(1), loss.std(1)
    ax.fill_between(range(61), mean - spread, mean + spread, color=hue, alpha=0.15)
    ax.plot(mean, color=hue, label=rf"$\eta = {rate}$")
name_lines(ax)
ax.set(xlabel="更新の回数", ylabel="谷底までの距離", ylim=0)

ax = sample("semilogx, name_lines")
for color, marker, name, size, top in (
    ("gray-300", "D", "手法 D", (25, 45, 60), 80.5),
    ("gray-400", "^", "手法 C", (22, 86, 300), 84),
    ("gray-500", "s", "手法 B", (12, 30, 88, 300), 85.5),
    ("blue", "o", "手法 A", (8, 22, 60, 150), 88),
):
    size = np.array(size)
    score = top - 24 * size**-0.45 * {"D": 1, "^": 0.8, "s": 1.4, "o": 1}[marker]
    main = color == "blue"
    ax.semilogx(
        size,
        score,
        marker=marker,
        color=color,
        label=name,
        linewidth=2.25 if main else 1.5,
        markersize=7 if main else 6,
    )
    if main:
        for point, text in zip(zip(size, score), ("S", "M", "L", "XL")):
            label(ax, text, point, "above left", "blue", gap=4)
name_lines(ax)
ax.set(
    xlabel="モデルの大きさ",
    ylabel="正解率 (%)",
    xlim=(4, 1000),
    ylim=(72, 88),
    yticks=range(72, 89, 4),
)
ax.set_xticks([10, 100, 1000], ["10M", "100M", "1B"])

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

ax = sample("grouped_bar, bar_label", left=30)
groups = ax.grouped_bar(
    {
        "以前の版": [91, 71, 48],
        "手法 C": [93, 75, 52],
        "手法 B": [93, 76, 54],
        "手法 A": [95, 78, 57],
    },
    tick_labels=["データ 1", "データ 2", "データ 3"],
    colors=["gray-200", "gray-300", "gray-400", "blue"],
)
for bars in groups.bar_containers:
    ax.bar_label(bars, [bars.get_label(), "", ""], label_type="center", rotation=90)
ax.bar_label(bars, color="blue", weight="bold")
ax.set(ylabel="正解率 (%)")

ax = sample("barh, bar_label", left=66, right=40)
names, values = ["目盛り", "文字", "色", "凡例", "余白", "その他"], [62, 48, 41, 29, 24, 8]
track = ax.barh(names, 100, height=0.2, color="gray-100")
ax.barh(names, values, height=0.2, color=[*["blue"] * 5, "gray-400"])
ax.bar_label(track, [f"{value}%" for value in values], padding=8, weight="bold")
ax.set(xlim=(0, 100), xticks=[])

ax = sample("bar, bar_label", left=0)
change = np.array([6, 9, 4, -3, -7, -2, 5, 11])
bars = ax.bar(
    [f"{month} 月" for month in range(1, 9)], change, color=np.where(change < 0, "red", "blue")
)
ax.bar_label(bars, fmt="{:+.0f}")
ax.set(ylabel="前の年との差 (%)")

ax = sample("bar, bar_label, arrow, legend", left=0)
years, base, sales = (
    np.arange(2021, 2026),
    np.zeros(5),
    {"新規": ("blue", 14, 1.32), "継続": ("blue-mid", 46, 1.08), "その他": ("gray-200", 12, 1.02)},
)
for name, (color, first, growth) in reversed(sales.items()):
    amount = np.round(first * growth ** np.arange(5))
    bars = ax.bar(years, amount, bottom=base, color=color, label=name)
    ax.bar_label(bars, label_type="center")
    base += amount
# いちばん上の棒の先に、合計を書く
ax.bar_label(bars, [f"{total:.0f}" for total in base], weight="bold")
arrow(ax, (2021, base[0] + 22), (2025, base[-1] + 22), "gray-500", 1.25)
label(
    ax,
    f"年平均 {(base[-1] / base[0]) ** (1 / 4) - 1:+.0%}",
    (2023, base[[0, -1]].mean() + 22),
    "above left",
    gap=3,
)
ax.set(ylabel="売上 (億円)", ylim=(0, 160))
ax.legend()

ax = sample("bar, hlines, bar_label", left=0)
steps = {"前年": 82, "数量": 24, "単価": 15, "原価": -18, "経費": -12}
ends = np.cumsum(list(steps.values()))
starts = np.array([0, *ends[:-1]])
starts, ends = np.append(starts, 0), np.append(ends, ends[-1])
bars = ax.bar(
    [*steps, "今年"],
    ends - starts,
    bottom=starts,
    color=["gray-400", *np.where(ends < starts, "red", "blue-mid")[1:-1], "blue"],
)
ax.hlines(ends[:-1], np.arange(5), np.arange(1, 6), color="gray-400", linewidth=0.75, zorder=0.5)
ax.bar_label(
    bars,
    [f"{end - start:{'+' if start else ''}.0f}" for start, end in zip(starts, ends)],
    label_type="center",
)
ax.set(ylabel="営業利益 (億円)", yticks=[])

ax = sample("barh, bar_label, legend", left=50)
answers = {
    "毎日": ("blue", [24, 33, 45]),
    "ときどき": ("blue-mid", [41, 39, 34]),
    "使わない": ("gray-200", [35, 28, 21]),
}
start = np.zeros(3)
for name, (color, share) in answers.items():
    bars = ax.barh(["2023 年", "2024 年", "2025 年"], share, left=start, color=color, label=name)
    ax.bar_label(bars, fmt="{:.0f}%", label_type="center")
    start += share
ax.legend()

donut(
    sample("donut", left=90, top=32, height=182),
    {"計算": 56, "通信": 20, "読み込み": 15, "記録": 6, "その他": 3},
    "計算",
)

ax = sample("hlines, plot, label", left=66)
places, before, after = (
    ["検索", "一覧", "詳細", "会計", "履歴"],
    [8.2, 6.1, 4.8, 7.4, 3.2],
    [3.1, 2.6, 3.9, 2.2, 2.4],
)
ax.hlines(places, before, after, color="gray-300", linewidth=2)
for times, color, name in ((before, "gray-400", "変更前"), (after, "blue", "変更後")):
    ax.plot(times, places, "o", color=color, markersize=9)
    label(ax, name, (times[0], -0.5), "above", "blue" if color == "blue" else "gray-600", gap=4)
ax.set(xlabel="応答時間 (秒)", xlim=0)

ax = sample("hist")
total = random.integers(1, 7, (3000, 4)).sum(1)
_, edges, bars = ax.hist(total, bins=np.arange(3.5, 25.5), color="gray-300")
for edge, bar in zip(edges, bars):
    if edge > 19:
        bar.set_facecolor("blue")
label(ax, f"20 以上は {np.mean(total >= 20):.1%}", (25, 250), "left", "blue", gap=0)
ax.set(xlabel="サイコロ 4 個の和", ylabel="回数", xticks=range(4, 25, 4))

ax = sample("boxplot")
ax.boxplot(
    [random.normal(m, s, 80) for m, s in ((5, 1), (6, 1.6), (8, 0.8))],
    tick_labels=["条件 1", "条件 2", "条件 3"],
)
ax.set(ylabel="値", ylim=0)

ax = sample("errorbar", left=78)
for name, effect, error in (
    ("文字の大きさ", 0.42, 0.13),
    ("行間", 0.27, 0.12),
    ("配色", 0.08, 0.15),
    ("余白", 0.19, 0.11),
    ("書体", -0.06, 0.14),
):
    ax.errorbar(
        effect,
        name,
        xerr=error,
        fmt="o",
        color="blue" if effect > error else "gray-400",
        markersize=8,
    )
ax.set(xlabel="読む速さへの効果 (95% 信頼区間)")

ax = sample("scatter")
for hue, center, text, at in (
    ("blue", (-1, -0.6), "群 1", (-2.4, 0.9)),
    ("red", (1.2, 0.8), "群 2", (2.4, -0.4)),
):
    ax.scatter(*random.normal(center, 0.6, (60, 2)).T, color=hue, alpha=0.85)
    label(ax, text, at, "", hue)
ax.set(xlabel="$x_1$", ylabel="$x_2$", xticks=range(-3, 4), yticks=range(-3, 4))

ax = sample("plot, label")
t = np.linspace(0, 6, 200)
ax.plot(t, np.exp(-0.4 * t), "--", color="gray-400")
ax.plot(t, np.exp(-0.4 * t) * np.cos(3 * t), color="blue")
peak = (2 * np.pi / 3, np.exp(-0.8 * np.pi / 3))
ax.plot(*peak, "o", color="blue", markersize=7)
label(ax, "1 周期後", peak, "above right", "blue", gap=5)
label(ax, r"$e^{-0.4t}$", (0.7, np.exp(-0.28)), "above right", gap=2)
ax.set(xlabel="時間 $t$", ylabel="ずれ", ylim=(-1, 1))

ax = plane(sample("plane, arrow", top=20, height=204), 1.5)
turn = np.linspace(0, 2 * np.pi, 200)
matrix = np.array([[1.1, 0.5], [0.1, 0.7]])
ax.plot(np.cos(turn), np.sin(turn), color="gray-300")
ax.plot(*matrix @ [np.cos(turn), np.sin(turn)], color="gray-400")
for hue, vector, text, side in (
    ("blue", matrix[:, 0], r"$\bm{a}_1$", "below"),
    ("red", matrix[:, 1], r"$\bm{a}_2$", "left"),
):
    arrow(ax, (0, 0), vector, hue)
    label(ax, text, vector / 2, side, hue, gap=4)

ax = sample("contourf, contour")
x, y = np.meshgrid(np.linspace(-3, 3, 200), np.linspace(-2, 2, 200))
height, levels = np.sqrt(x**2 + 6 * y**2), np.linspace(0, 5.8, 10)
ax.contourf(x, y, height, levels, cmap="sequential_r")
ax.contour(x, y, height, levels, colors="white", linewidths=0.75)
track = [np.array([-2.7, 1.3])]
for _ in range(14):
    track.append(track[-1] * (1 - 0.15 * np.array([1, 11])))
ax.plot(*np.transpose(track), "o-", color="gray-700")
ax.set(xlabel="$w_1$", ylabel="$w_2$", yticks=range(-2, 3))

ax = sample("pcolormesh, colorbar", left=52, right=76)
factor = random.normal(size=(8, 2)) @ random.normal(size=(2, 400)) + random.normal(size=(8, 400))
shown = ax.pcolormesh(
    np.corrcoef(factor), cmap="diverging", vmin=-1, vmax=1, edgecolors="white", linewidth=1
)
ax.set(
    aspect="equal",
    xticks=np.arange(8) + 0.5,
    yticks=np.arange(8) + 0.5,
    xticklabels=range(1, 9),
    yticklabels=range(1, 9),
)
ax.invert_yaxis()
fig.colorbar(shown, ax=ax, ticks=[-1, 0, 1], label="相関")

ax = sample("pcolormesh, cell_label", left=20)
hours, days = np.arange(9, 19, 2), np.arange(5)
crowd = 70 * np.exp(-(((hours - 12.5) / 3) ** 2)) * (1 + 0.35 * np.cos(days * 1.4))[:, None] + 8
cell_label(
    ax.pcolormesh(
        [f"{hour} 時" for hour in hours], list("月火水木金"), crowd, edgecolors="white", linewidth=1
    )
)

ax = sample('cell_label, cmap="alert"', left=56)
levels = ["低", "中", "高"]
risks = [
    ["", "書式の乱れ", "回答の遅れ"],
    ["軽い誤記", "", "誤った回答"],
    ["設備の故障", "委託先の停止", "情報の漏洩"],
]
cell_label(
    ax.pcolormesh(
        levels,
        levels,
        np.outer([1, 2, 3], [1, 2, 3]),
        cmap="alert",
        edgecolors="white",
        linewidth=1,
    ),
    risks,
)
ax.set(xlabel="起こりやすさ", ylabel="影響の大きさ")
ax.invert_yaxis()  # 表は上の行から並ぶので、大きいほうが上に来るように返す

code(LEFT, 300 + 290 * 7, "subplots(sharex=True, sharey=True)")
top, bottom = 1 - (300 + 290 * 7 + 60) / HEIGHT, 1 - (300 + 290 * 7 + 60 + 108) / HEIGHT
grid = fig.add_gridspec(
    1, 5, left=(LEFT + 36) / WIDTH, right=1 - LEFT / WIDTH, top=top, bottom=bottom, wspace=0.16
)
rates = {"地域 A": 0.35, "地域 B": 0.16, "地域 C": 0.09, "地域 D": 0.22, "地域 E": 0.05}
for ax, main in zip(grid.subplots(sharex=True, sharey=True), rates):
    # 主役を最後に描き、上に重ねる
    for name, rate in sorted(rates.items(), key=lambda item: item[0] == main):
        ax.plot(
            100 * (1 - np.exp(-rate * np.arange(21))),
            color="blue" if name == main else "gray-300",
            linewidth=2.25 if name == main else 1,
        )
    ax.set_title(main)
fig.axes[-5].set_ylabel("普及率 (%)")
ax.set_xlabel("週")

write(LEFT, 2612, "文字と数式", fontsize=16, weight="bold")
for x, text, options in (
    (40, "suptitle", {"fontsize": 16, "weight": "bold"}),
    (150, "title", {"weight": "bold"}),
    (230, "text", {}),
    (300, "label", {"fontsize": 11, "color": "gray-600"}),
):
    write(x, 2658, "名前", **options)
    code(x, 2700, text)
for x, text, name in (
    (430, r"\begin{bmatrix} 1 & 2 \\ 3 & 4 \end{bmatrix}", "bmatrix"),
    (570, r"\mathcal{L}(\bm{w}) = \frac{1}{n} \sum_{i=1}^{n} \ell_i", "mathcal, bm"),
    (
        830,
        r"\bm{w} - \eta\, \underbrace{\nabla \mathcal{L}(\bm{w})}_{\text{勾配}}",
        "underbrace, text",
    ),
):
    write(x, 2654, f"${text}$", fontsize=16, va="center")
    code(x, 2700, name)
