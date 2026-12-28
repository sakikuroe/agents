"""窓口ごとに並ぶ方式より、1 列で待機して空いた窓口へ進む方式のほうが平均待ち時間が半分以下になることを示す見本グラフ。"""

import matplotlib.pyplot as plt
import numpy as np
from figstyle import label, name_lines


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
for wait_time_fn, color, series_label, label_side in (
    (separate, "gray-400", "窓口ごとに並ぶ", "above left"),
    (single, "blue", "1 列に並ぶ", "below right"),
):
    ax.plot(utilization, wait_time_fn(utilization), color=color, label=series_label)
    ax.plot(0.8, wait_time_fn(0.8), "o", color=color)
    label(
        ax,
        f"{wait_time_fn(0.8):.1f}",
        (0.8, wait_time_fn(0.8)),
        label_side,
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
