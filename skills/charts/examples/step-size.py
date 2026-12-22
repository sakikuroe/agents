"""歩幅が小さいと谷底まで届かず、大きすぎると谷を往復しながら離れていく。"""

import matplotlib.pyplot as plt
import numpy as np
from figstyle import label

CURVATURE = np.array([1, 10])  # 谷の曲がり具合。縦の向きが 10 倍急になっている


def descend(start, step, count):
    """傾きと逆の向きへ、step の割合で count 回進んだ跡。"""
    track = [np.array(start)]
    for _ in range(count):
        track.append(track[-1] - step * CURVATURE * track[-1])
    return np.transpose(track)


x, y = np.meshgrid(np.linspace(-4, 4, 200), np.linspace(-3, 3, 200))
height = np.sqrt(x**2 + CURVATURE[1] * y**2)  # 等高線の間隔をそろえるために、平方根をとる
levels = np.linspace(0, 10.5, 9)

start = (-3.5, 1)
fig, axes = plt.subplots(1, 3, figsize=(9.6, 2.8), sharex=True, sharey=True)
for ax, step in zip(axes, (0.02, 0.15, 0.21)):
    ax.contourf(x, y, height, levels, cmap="sequential_r")
    ax.contour(x, y, height, levels, colors="white", linewidths=0.75)
    ax.plot(*descend(start, step, 10), "o-", color="gray-700")
    ax.set(title=rf"$\eta = {step}$", xlabel="$w_1$")
axes[0].set_ylabel("$w_2$")
label(axes[0], "始点", start, "above", "gray-900")
