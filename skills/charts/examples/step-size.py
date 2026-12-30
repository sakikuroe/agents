"""歩幅が小さいと谷底まで届かず、大きすぎると谷を往復しながら発散する様子を示す見本グラフ。"""

import matplotlib.pyplot as plt
import numpy as np

# 二次関数 `(w_1^2 + 10 w_2^2) / 2` の各軸方向の曲率。
# 縦方向を横方向の 10 倍急にすることで、歩幅 0.02・0.15・0.21 に対する縦方向の更新係数
# `1 - step * 10` がそれぞれ 0.8 (緩やかな収束)、-0.5 (振動収束)、-1.1 (発散) となる。
CURVATURE = np.array([1, 10])


def descend(start: tuple[float, float], step: float, count: int) -> np.ndarray:
    """`start` から最急降下法で歩幅 `step` の更新を `count` 回行った座標列を `(2, count + 1)` 配列で返す。"""
    trajectory = [np.array(start)]
    for _ in range(count):
        trajectory.append(trajectory[-1] - step * CURVATURE * trajectory[-1])
    return np.transpose(trajectory)


# 等高線の間隔を均一に見せるため、二次形式の平方根をとった曲面と等高線水準を用意する。
grid_x, grid_y = np.meshgrid(np.linspace(-4, 4, 200), np.linspace(-3, 3, 200))
surface_height = np.sqrt(grid_x**2 + CURVATURE[1] * grid_y**2)
contour_levels = np.linspace(0, 10.5, 9)

# 3 通りの歩幅で同一の始点から 10 歩進んだ軌跡を、軸を共有して横並びで比較する。
start_point = (-3.5, 1)
fig, axes = plt.subplots(1, 3, figsize=(9.6, 2.8), sharex=True, sharey=True)
for ax, step_size in zip(axes, (0.02, 0.15, 0.21)):
    ax.contourf(grid_x, grid_y, surface_height, contour_levels, cmap="sequential_r")
    ax.contour(grid_x, grid_y, surface_height, contour_levels, colors="white", linewidths=0.75)
    ax.plot(
        *descend(start_point, step_size, 10),
        "o-",
        color="gray-700",
        markeredgecolor="white",
        markeredgewidth=0.75,
        clip_on=False,
    )
    ax.set_title(rf"$\eta = {step_size}$", pad=32)
    ax.set(xlabel="$w_1$", xticks=range(-4, 5, 2), yticks=range(-3, 4))
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0, pad=8)
    ax.grid(False)
axes[0].annotate(
    "$w_2$",
    (0, 1),
    (-20, 14),
    xycoords="axes fraction",
    textcoords="offset points",
    fontsize=11,
)
axes[0].annotate(
    "始点", start_point, (0, 6), textcoords="offset points", ha="center", va="bottom", fontsize=11
)
