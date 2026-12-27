"""窓口ごとに並ぶより、1 列に並んで空いた窓口へ進むほうが、平均の待ち時間は半分以下になる。"""

import matplotlib.pyplot as plt
import numpy as np
from figstyle import label, name_lines


# 窓口が 2 つあり、客の来る間隔と対応にかかる時間が、どちらも指数分布に従うときの理論値
def separate(usage):
    return usage / (1 - usage)


def single(usage):
    return usage**2 / (1 - usage**2)


fig, ax = plt.subplots()
usage = np.linspace(0, 0.9, 200)
for waiting, color, name, side in (
    (separate, "gray-400", "窓口ごとに並ぶ", "above left"),
    (single, "blue", "1 列に並ぶ", "below right"),
):
    ax.plot(usage, waiting(usage), color=color, label=name)
    ax.plot(0.8, waiting(0.8), "o", color=color)
    label(
        ax,
        f"{waiting(0.8):.1f}",
        (0.8, waiting(0.8)),
        side,
        "blue" if color == "blue" else "gray-600",
    )
name_lines(ax)

ax.set(
    xlim=(0, 0.9),
    ylim=(0, 10),
    xlabel="窓口が対応中の時間の割合",
    ylabel="平均の待ち時間 (対応 1 回分 = 1)",
)
ax.xaxis.set_major_formatter("{x:.0%}")
