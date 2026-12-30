"""任意の行列による線形変換が、回転・軸に沿った伸縮・再回転の 3 段階へ分解できることを示す見本グラフ。

段階ごとの図では、並べたりめくったりした際に変化した部分だけが目に入るよう、すべての図で `figsize` と
軸の範囲をそろえる。
"""

import matplotlib.pyplot as plt
import numpy as np
from figstyle import arrow, label, plane

# 対象行列を特異値分解し、符号の任意性をなくすため U の対角成分が正となる向きに統一する。
u_matrix, singular_values, vt_matrix = np.linalg.svd([[1.5, 0.2], [0.9, 1.0]])
u_matrix, vt_matrix = (
    u_matrix * np.sign(np.diag(u_matrix)),
    np.sign(np.diag(u_matrix))[:, None] * vt_matrix,
)
angles = np.linspace(0, 2 * np.pi, 200)
unit_circle = np.array([np.cos(angles), np.sin(angles)])

# 各段階のタイトル数式と、原点からその段階までに適用する合成変換行列の一覧。
stages = (
    (r"$\bm{x}$", np.eye(2)),
    (r"$\bm{V}^\top \bm{x}$", vt_matrix),
    (r"$\bm{\Sigma} \bm{V}^\top \bm{x}$", np.diag(singular_values) @ vt_matrix),
    (r"$\bm{U} \bm{\Sigma} \bm{V}^\top \bm{x}$", u_matrix @ np.diag(singular_values) @ vt_matrix),
)
for stage_index, (formula, transform) in enumerate(stages):
    fig, ax = plt.subplots(figsize=(3, 3.2))
    plane(ax, 2.05)
    ax.set_title(formula)
    # 2 段階目以降では変化前後の対比が分かるよう、直前の段階の輪郭を薄い灰色で残す。
    if stage_index:
        ax.plot(*stages[stage_index - 1][1] @ unit_circle, color="gray-300")
    ax.plot(*transform @ unit_circle, color="gray-500")
    for hue, basis_vector in zip(("blue", "red"), vt_matrix):
        arrow(ax, (0, 0), transform @ basis_vector, hue)
    # 2 段階目以降は色で両ベクトルを識別できるため、記号ラベルは初期段階のみに添える。
    if not stage_index:
        label(ax, r"$\bm{v}_1$", vt_matrix[0], "above right", "blue", gap=4)
        label(ax, r"$\bm{v}_2$", vt_matrix[1], "above left", "red", gap=4)
