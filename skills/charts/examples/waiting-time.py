"""窓口ごとに並ぶ方式より、1 列で待機して空いた窓口へ進む方式のほうが平均待ち時間が半分以下になることを示す見本グラフ。"""

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.ticker import MultipleLocator


def separate(utilization: np.ndarray | float) -> np.ndarray | float:
    """独立した 2 窓口 (M/M/1 × 2) における平均待ち時間 (平均対応時間 = 1) の理論値を返す。

    `utilization` は各窓口の稼働率であり、0 以上 1 未満の範囲で指定する。
    """
    return utilization / (1 - utilization)


def single(utilization: np.ndarray | float) -> np.ndarray | float:
    """共通 1 列・2 窓口 (M/M/2) における平均待ち時間 (平均対応時間 = 1) の理論値を返す。

    `utilization` は各窓口の稼働率であり、0 以上 1 未満の範囲で指定する。
    """
    return utilization**2 / (1 - utilization**2)


# 稼働率 0〜90% の範囲で両方式の理論曲線を描き、代表点 (稼働率 80%) の値を強調表示する。
fig, ax = plt.subplots()
utilization = np.linspace(0, 0.9, 200)
note_style = {"textcoords": "offset points", "fontsize": 11}

ax.plot(utilization, separate(utilization), color="gray-400")
ax.plot(0.8, separate(0.8), "o", color="gray-400", markeredgecolor="white", markeredgewidth=0.75)
ax.annotate(
    f"{separate(0.8):.1f}",
    (0.8, separate(0.8)),
    (-6, 6),
    ha="right",
    va="bottom",
    color="gray-600",
    **note_style,
)
ax.annotate(
    "窓口ごとに並ぶ", (0.9, separate(0.9)), (10, 0), va="center", color="gray-600", **note_style
)

ax.plot(utilization, single(utilization), color="blue")
ax.plot(0.8, single(0.8), "o", color="blue", markeredgecolor="white", markeredgewidth=0.75)
ax.annotate(
    f"{single(0.8):.1f}", (0.8, single(0.8)), (6, -6), va="top", color="blue-deep", **note_style
)
ax.annotate(
    "1 列に並ぶ",
    (0.9, single(0.9)),
    (10, 0),
    va="center",
    color="blue-deep",
    weight="bold",
    **note_style,
)

ax.set(
    xlim=(0, 0.9),
    ylim=(0, 10),
    xlabel="窓口が対応中の時間の割合",
)
ax.annotate(
    "平均の待ち時間 (対応 1 回分 = 1)",
    (0, 1),
    (-28, 14),
    xycoords="axes fraction",
    **note_style,
)
ax.spines[["left", "bottom"]].set_position(("outward", 6))
ax.yaxis.set_major_locator(MultipleLocator(2))
ax.xaxis.set_major_formatter("{x:.0%}")
