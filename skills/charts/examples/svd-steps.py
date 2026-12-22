"""どんな行列による変換も、回転、軸に沿った伸縮、もう 1 度の回転に分けられる。"""

import matplotlib.pyplot as plt
import numpy as np
from figstyle import arrow, label, plane

U, sizes, Vt = np.linalg.svd([[1.5, 0.2], [0.9, 1.0]])
U, Vt = U * np.sign(np.diag(U)), np.sign(np.diag(U))[:, None] * Vt  # 向きの取り方は 2 通りあるので、1 つに決める
angle = np.linspace(0, 2 * np.pi, 200)
circle = np.array([np.cos(angle), np.sin(angle)])

steps = (  # 式と、そこまでの変換をまとめた行列
    (r"$\bm{x}$", np.eye(2)),
    (r"$\bm{V}^\top \bm{x}$", Vt),
    (r"$\bm{\Sigma} \bm{V}^\top \bm{x}$", np.diag(sizes) @ Vt),
    (r"$\bm{U} \bm{\Sigma} \bm{V}^\top \bm{x}$", U @ np.diag(sizes) @ Vt),
)
for number, (formula, matrix) in enumerate(steps):
    fig, ax = plt.subplots(figsize=(3, 3.2))
    plane(ax, 2.05)
    ax.set_title(formula)
    if number:  # 1 つ前の形を薄く残す
        ax.plot(*steps[number - 1][1] @ circle, color="gray-300")
    ax.plot(*matrix @ circle, color="gray-500")
    for hue, vector in zip(("blue", "red"), Vt):
        arrow(ax, (0, 0), matrix @ vector, hue)
    if not number:  # 次の図からは、色で見分けられる
        label(ax, r"$\bm{v}_1$", Vt[0], "above right", "blue", gap=4)
        label(ax, r"$\bm{v}_2$", Vt[1], "above left", "red", gap=4)
