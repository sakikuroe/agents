"""グラフ作成者が直接呼び出して使用する補助部品モジュール。

線の直接ラベル、ヒートマップのセル値、表、ドーナツグラフ、点への注記、矢印、および平面を提供する。
長さおよび文字サイズの単位は、断りがない限り 1/72 インチ (1bp) である。
"""

from collections.abc import Callable, Iterable
from typing import Any

import numpy as np
from matplotlib import colors, patches, patheffects
from matplotlib.artist import Artist
from matplotlib.axes import Axes
from matplotlib.backend_bases import RendererBase
from matplotlib.collections import QuadMesh
from matplotlib.lines import Line2D
from matplotlib.text import Annotation, Text
from matplotlib.transforms import IdentityTransform

from .theme import GRAYS, HUES, blend, current, text_on_fill


# ======== 部品に共通の補助関数・クラス ========
def _ink(color: Any) -> str:
    """`color` に対応する線や面へ添える文字色の 16 進コードを返す。

    白地上での視認性を確保するため、テーマ色であれば同一色相の最も濃い段階 (`deep`) を返す。
    灰色またはテーマ外の色に対しては `gray-600` を返す。
    """
    hex_code = colors.to_hex(color).upper()
    for shades in HUES.values():
        if hex_code in shades:
            return shades[3]
    return GRAYS[600]


class _Placed(Annotation):
    """描画直前にコールバック `place` を呼び出し、軸範囲と図の寸法確定後に位置を決定する注釈。"""

    # 描画直前に `self.xy` と `self.xyann` を更新する位置決め関数。
    place: Callable[[], None]

    def __init__(self, text: str, place: Callable[[], None], **options: Any) -> None:
        """仮位置 `(0, 0)` で注釈を初期化し、描画直前に実行する `place` を登録する。

        `options` は `Annotation` のキーワード引数としてそのまま転送する。
        """
        super().__init__(
            text,
            (0, 0),
            xytext=(0, 0),
            textcoords="offset points",
            fontsize=11,
            annotation_clip=False,
            clip_on=False,
            **{"va": "center", **options},
        )
        # 対数軸上で仮位置 (0, 0) が範囲外とみなされてレイアウト余白計算から除外されるのを防ぐ。
        self.set_transform(IdentityTransform())
        self.place = place

    def update_positions(self, renderer: RendererBase) -> None:
        """登録済みの `place` で配置座標を確定させてから、基底クラスの位置更新処理を実行する。"""
        self.place()
        super().update_positions(renderer)


def _spread(positions: Iterable[float], gap: float) -> np.ndarray:
    """1 次元の位置列 `positions` を、隣接要素の間隔が `gap` 以上になるよう最小限広げて返す。

    戻り値の並び順は入力 `positions` の順序を維持する。`positions` が空の場合は空配列を返す。
    """
    # 昇順に並べ替えてから処理し、最後に元の順序へ戻す。
    sort_order = np.argsort(positions)
    spaced = np.array(positions, float)[sort_order]

    # 間隔が不足する隣接ペアを両側へ半分ずつ押し広げ、他のペアとの重なりが解消されるまで反復する。
    for _ in range(200):
        shortfall = np.clip(gap - np.diff(spaced), 0, None)
        if not shortfall.any():
            break
        spaced[:-1] -= shortfall / 2
        spaced[1:] += shortfall / 2

    # `sort_order` の逆置換 (`np.argsort(sort_order)`) により元の要素順へ復元する。
    return spaced[np.argsort(sort_order)]


def _guide_side(line: Line2D) -> str | None:
    """`axhline` なら "right"、`axvline` なら "top"、通常の線なら None を返す。"""
    uses_data = line.get_transform().contains_branch_seperately(line.axes.transData)
    return {(False, True): "right", (True, False): "top"}.get(uses_data)


def _last_point(line: Line2D) -> Any:
    """`line` 上の点のうち軸の表示範囲内に含まれる最後の点の座標 `(x, y)` を返す。

    `axhline` は軸右端、`axvline` は軸上端の座標を返す。通常の折れ線で範囲内の点が 1 つも
    存在しない場合は、データ列の最後の点を返す。
    """
    # 基準線 (`axhline` / `axvline`) はデータ配列が軸比率座標のため、軸の現在範囲から端点を直接求める。
    label_side = _guide_side(line)
    if label_side == "right":
        return line.axes.get_xlim()[1], line.get_ydata()[0]
    if label_side == "top":
        return line.get_xdata()[0], line.axes.get_ylim()[1]

    # 範囲の境界ちょうどにある点が浮動小数点誤差で除外されないよう、範囲幅の 1e-9 倍の余裕を設ける。
    points, view_lim = line.get_xydata(), line.axes.viewLim
    tolerance = 1e-9 * np.abs(view_lim.size)
    is_inside = np.all(
        (points >= view_lim.min - tolerance) & (points <= view_lim.max + tolerance), axis=1
    )
    return points[is_inside][-1] if is_inside.any() else points[-1]


def _name_right(ax: Axes, lines: list[Line2D], gap: float) -> list[Annotation]:
    """各線の右端に名前を配置し、生成した `Annotation` のリストを `lines` と同順で返す。"""
    text_colors = [_ink(line.get_color()) for line in lines]
    accent_colors = [color for color in text_colors if color != GRAYS[600]]
    annotations: list[Annotation] = []

    def place() -> None:
        """隣接する名前の縦間隔を 14bp 以上に広げ、元の高さから 1bp 超ずれた名前のみ引き出し線を表示する。"""
        endpoints = [_last_point(line) for line in lines]
        heights_pt = ax.transData.transform(endpoints)[:, 1] * 72 / ax.get_figure(root=True).dpi
        for annotation, endpoint, shift_pt in zip(
            annotations, endpoints, _spread(heights_pt, 14) - heights_pt
        ):
            annotation.xy, annotation.xyann = endpoint, (gap, shift_pt)
            annotation.arrow_patch.set_visible(abs(shift_pt) > 1)

    for line, text_color in zip(lines, text_colors):
        # 複数系列の中で有彩色が 1 本のみの場合は、強調対象として太字にする。
        is_main = len(lines) > 1 and accent_colors == [text_color]
        leader_style = {
            "arrowstyle": "-",
            "color": line.get_color(),
            "linewidth": 0.75,
            "shrinkA": 1,
            "shrinkB": 2,
            "relpos": (0, 0.5),
        }
        annotation = _Placed(
            line.get_label(),
            place,
            color=text_color,
            arrowprops=leader_style,
            weight="bold" if is_main else "normal",
        )
        annotations.append(ax.add_artist(annotation))
    return annotations


def _name_top(ax: Axes, line: Line2D) -> Annotation:
    """縦に引いた補助線 (`axvline`) の上端から 6bp 上へ名前を配置し、その `Annotation` を返す。"""

    def place() -> None:
        """名前を線の上端から 6bp 上方へ配置する。"""
        annotation.xy, annotation.xyann = _last_point(line), (0, 6)

    annotation = _Placed(
        line.get_label(), place, color=_ink(line.get_color()), ha="center", va="baseline"
    )
    return ax.add_artist(annotation)


# ======== 線の名前 ========
def name_lines(ax: Axes, gap: float = 10) -> list[Annotation]:
    """`plot`・`axhline`・`axvline` の `label` を、凡例の代わりに各線の端へ直接配置して返す。

    通常の線および `axhline` の名前は線の右側に配置し、縦方向の `axvline` は線の上側に配置する。
    右端の高さが近い線どうしは名前を上下へずらして細い引き出し線で結ぶ。有彩色の線が 1 本のみ
    存在する場合は、その線を主役とみなして名前を太字にする。

    `gap` は線の右端と名前の間隔 (単位は 1/72 インチ)。戻り値は生成した `Annotation` のリストで、
    右側に配置した名前、上側に配置した名前の順に並ぶ。ラベル付きの線がない場合は空リストを返す。
    """
    # matplotlib はラベル未指定の線へ `_` 始まりの内部名を自動付与するため、それらを除外する。
    labeled_lines = [line for line in ax.get_lines() if not line.get_label().startswith("_")]
    vertical_lines = [line for line in labeled_lines if _guide_side(line) == "top"]
    horizontal_lines = [line for line in labeled_lines if line not in vertical_lines]
    return _name_right(ax, horizontal_lines, gap) + [_name_top(ax, line) for line in vertical_lines]


# ======== マスの値 ========
def cell_label(cells: QuadMesh, form: Any = "{:.0f}") -> list[Text]:
    """`pcolormesh` で描画した各マスの中央へ値を書き込み、生成した `Text` のリストを行優先順で返す。

    文字色は各マスの塗り色に応じて白または濃灰へ自動調整する。`form` が文字列の場合は各値を
    `str.format` で整形する書式文字列として扱い、文字列以外の 2 次元配列などの場合は各マスへ
    そのまま配置する文字列の表として扱う。
    """
    # 書式文字列から表示テキストを生成するか、渡された文字列配列を平坦化して使用する。
    values = cells.get_array()
    if isinstance(form, str):
        label_texts = [form.format(value) for value in values.flat]
    else:
        label_texts = np.ravel(form)

    # 各マスの向かい合う 2 つの角の座標を平均して中心座標を求める。
    corners = cells.get_coordinates()
    cell_centers = (corners[:-1, :-1] + corners[1:, 1:]) / 2

    # マスごとの背景色に対するコントラストが高い文字色を選び、中心へ配置する。
    texts = []
    for (cell_index, cell_value), label_text in zip(np.ndenumerate(values), label_texts):
        x, y = cell_centers[cell_index]
        texts.append(
            cells.axes.text(
                x,
                y,
                label_text,
                ha="center",
                va="center",
                fontsize=11,
                color=text_on_fill(cells.to_rgba(cell_value)),
            )
        )
    return texts


class _BeforeDrawing(Artist):
    """同一軸内の他の要素より先に描画フック関数 `callback` を実行する非表示の補助 Artist。"""

    # 通常の描画要素 (zorder >= 0) より先に `draw` が呼ばれるよう負の描画順を指定する。
    zorder = -1
    # 描画直前にレンダラーを受け取ってレイアウト確定を行うコールバック関数。
    callback: Callable[[RendererBase], None]

    def __init__(self, callback: Callable[[RendererBase], None]) -> None:
        """描画フック `callback` を保持し、自動レイアウト計算の対象外として初期化する。"""
        super().__init__()
        self.callback = callback
        self.set_in_layout(False)

    def draw(self, renderer: RendererBase) -> None:
        """登録された `callback` を `renderer` 付きで実行する。"""
        self.callback(renderer)


# ======== 表 ========
def table(
    ax: Axes,
    rows: Iterable[Iterable[str]],
    header: Iterable[str] = (),
    align: str = "",
    total: bool = False,
    highlight: dict[tuple[int, int], str] | None = None,
) -> list[list[Text]]:
    """グラフと並べて配置する表を `ax` 内に描画し、本文セルの `Text` を 2 次元リスト (行ごと) で返す。

    上から 0 始まりの i 番目の本文行の中心は `y = i`、見出し行の中心は `y = -1` に配置される。
    `rows` は 1 行以上の本文データ、`header` は省略可能な見出し行である。`align` は列ごとの揃え方を
    `"l"` (左)・`"c"` (中央)・`"r"` (右) の文字列で指定し、空文字列の場合は 1 列目を左寄せ、
    残りの列を右寄せとする。`total` が True の場合は最終行を合計行として太字・強調罫線で描画する。
    `highlight` には強調するセルの `(行番号, 列番号)` と背景色の辞書を渡す。

    `ax` が横棒グラフなどと y 軸を共有 (`sharey`) している場合は行の高さがグラフの目盛りに連動し、罫線が共有
    グラフまで延長される。単独の軸の場合は 1 行の高さを 35bp とし、収まらない場合のみ縮小する。
    """
    # 入力をリストへ展開し、軸の範囲および y 軸共有時の重なり順を初期化する。
    rows, header, highlight = [list(row) for row in rows], list(header), highlight or {}
    align = align or "l" + "r" * (len(rows[0]) - 1)
    last_row = len(rows) - 1
    top_y, bottom_y = -1.5 if header else -0.5, last_row + 0.5
    shared_axes = ax.get_shared_y_axes().get_siblings(ax)
    ax.set_axis_off()
    ax.set(xlim=(0, 1), ylim=(bottom_y, top_y))
    if len(shared_axes) > 1:
        # 延長した罫線がグラフの棒や点の背後に回るよう表を背面へ置き、共有グラフの白背景を透過させる。
        ax.set_zorder(-1)
        for other in shared_axes:
            other.patch.set_visible(False)

    def write(word: str, row: int, column: int, size: float, bold: bool, drop: float) -> Text:
        """セル端から 9.8bp 内側へ文字を配置する。`drop` は行中心からベースラインまでの下げ量 (bp)。"""
        alignment = align[column]
        return ax.annotate(
            word,
            (0, row),
            xytext=({"l": 9.8, "c": 0, "r": -9.8}[alignment], -drop),
            textcoords="offset points",
            ha={"l": "left", "c": "center", "r": "right"}[alignment],
            fontsize=size,
            weight="bold" if bold else "normal",
            color="gray-900",
            annotation_clip=False,
            in_layout=False,
        )

    # 本文セルおよび見出しセルの文字を生成する。見出しは字間を広げ、複数行でも下端がそろうよう調整する。
    body_texts = [
        [
            write(
                word,
                row_index,
                col_index,
                11,
                (row_index, col_index) in highlight or (total and row_index == last_row),
                4,
            )
            for col_index, word in enumerate(row)
        ]
        for row_index, row in enumerate(rows)
    ]
    letter_space_cmd = r"\addfontfeatures{LetterSpace=3}"
    extra_header_lines = max((word.count("\n") for word in header), default=0)
    header_texts = [
        write(
            letter_space_cmd + word.replace("\n", "\n" + letter_space_cmd),
            -1,
            col_index,
            10,
            True,
            3.6 + 6 * extra_header_lines,
        )
        for col_index, word in enumerate(header)
    ]

    # 罫線 (行間は gray-200、合計上は gray-300、見出し下は gray-500、上下端は gray-900) と強調面を用意する。
    rule_shades = dict.fromkeys(range(1, last_row + 1), 200)
    if total:
        rule_shades[last_row] = 300
    if header:
        rule_shades[0] = 500
    rule_shades = {row - 0.5: shade for row, shade in rule_shades.items()} | {
        top_y: 900,
        bottom_y: 900,
    }
    rule_style = {"linewidth": 0.75, "clip_on": False, "in_layout": False, "zorder": 1}
    rule_lines = [
        ax.add_artist(Line2D([], [], color=GRAYS[shade], **rule_style))
        for shade in rule_shades.values()
    ]
    highlight_patches = {
        (row_index, col_index): ax.add_patch(
            patches.Rectangle(
                (0, row_index - 0.5), 1, 1, facecolor=color, linewidth=0, clip_on=False
            )
        )
        for (row_index, col_index), color in highlight.items()
    }

    def place(renderer: RendererBase) -> None:
        """描画直前に文字幅を計測して列幅・文字位置・強調領域・罫線の左右端を確定させる。"""
        # 各列の最大文字幅に左右 9.8bp ずつの余白を加え、軸幅に余りがあれば全列を同率で広げる。
        px_per_pt = ax.get_figure(root=True).dpi / 72
        columns = zip(*body_texts, *([header_texts] if header_texts else []))
        column_widths = [
            max(text.get_window_extent(renderer).width for text in column) + 2 * 9.8 * px_per_pt
            for column in columns
        ]
        # 合計幅が軸幅未満なら合計幅で割り (軸幅いっぱいに配分)、超過時は軸幅で割って枠外へ伸ばす。
        column_edges = np.cumsum([0, *column_widths]) / min(sum(column_widths), ax.bbox.width)
        for row in [*body_texts, header_texts]:
            for col_index, text in enumerate(row):
                align_ratio = {"l": 0, "c": 0.5, "r": 1}[align[col_index]]
                text.xy = (
                    column_edges[col_index]
                    + align_ratio * (column_edges[col_index + 1] - column_edges[col_index]),
                    text.xy[1],
                )
        for (_, col_index), patch in highlight_patches.items():
            patch.set(
                x=column_edges[col_index],
                width=column_edges[col_index + 1] - column_edges[col_index],
            )

        # 単独の表では 1 行の高さを 35bp とし、軸の高さに収まらない場合のみ均等に縮める。
        # 罫線は、y 軸を共有するグラフ全体の左端から右端まで引く。
        if len(shared_axes) == 1:
            table_height_pt = ax.bbox.height / px_per_pt
            ax.set_ylim(top_y + max(bottom_y - top_y, table_height_pt / 35), top_y)
        sibling_x_bounds = [(other.bbox.x0, other.bbox.x1) for other in shared_axes]
        left_x = (min(x0 for x0, _ in sibling_x_bounds) - ax.bbox.x0) / ax.bbox.width
        right_x = (max(x1 for _, x1 in sibling_x_bounds) - ax.bbox.x0) / ax.bbox.width
        for line, rule_y in zip(rule_lines, rule_shades):
            line.set_data([left_x, max(right_x, column_edges[-1])], [rule_y, rule_y])

    ax.add_artist(_BeforeDrawing(place))
    return body_texts


def _find_bend(wedge: patches.Wedge, y: float) -> tuple[float, float]:
    """扇形 `wedge` から放射方向へ出した引き出し線が高さ `y` で折れる向きと半径を求める。

    戻り値は `(角度 [ラジアン], 原点から折れ点までの半径 [1.04〜1.3])` である。
    """
    # 扇形の両端 10% ずつを除外した 161 個の候補角度を生成する。
    candidate_angles = np.radians(np.linspace(wedge.theta1, wedge.theta2, 201)[20:-20])

    # 各角度で高さ y に達する半径 `y / sin(theta)` を求める。水平付近での 0 除算は 1e-6 で回避する。
    sin_values = np.sin(candidate_angles)
    reach_radii = y / np.where(np.abs(sin_values) > 1e-6, sin_values, 1e-6)

    # 折れ点半径が 1.1 に最も近い角度を選び、僅差の場合は扇形中央に近い角度を優先する。
    best_index = np.argmin(
        np.abs(reach_radii - 1.1) + 1e-3 * np.abs(candidate_angles - candidate_angles.mean())
    )
    return candidate_angles[best_index], np.clip(reach_radii[best_index], 1.04, 1.3)


def _name_wedges(ax: Axes, side_wedges: list[tuple[str, patches.Wedge]], side: int) -> None:
    """ドーナツの片側へ扇形ごとのラベルを縦 1 列に並べ、折れ線状の引き出し線で結ぶ。

    `side_wedges` は `(表示文字列, Wedge)` のリスト、`side` は右側なら 1、左側なら -1 である。
    ドーナツの中心は原点 `(0, 0)`、外半径は 1 を前提とする。
    """
    annotations: list[Annotation] = []
    leader_lines: list[Line2D] = []

    def place() -> None:
        """各ラベルを扇形付近の高さへ縦間隔 16bp 以上で配置し、対応する引き出し線を更新する。"""
        # 16bp の間隔をデータ座標 (外半径 = 1) で扱うため、外半径 1 に相当する bp 長 `radius_pt` で換算する。
        radius_px = np.diff(ax.transData.transform([(0, 0), (0, 1)])[:, 1])[0]
        radius_pt = radius_px * 72 / ax.get_figure(root=True).dpi
        mid_angles = np.radians([wedge.theta1 + wedge.theta2 for _, wedge in side_wedges]) / 2
        label_heights = _spread(1.1 * np.sin(mid_angles) * radius_pt, 16) / radius_pt

        # 引き出し線は輪の外周から放射方向へ短く伸ばし、ラベルの高さで水平に折って x = ±1.2 まで引く。
        for (_, wedge), annotation, leader, label_y in zip(
            side_wedges, annotations, leader_lines, label_heights
        ):
            bend_angle, bend_radius = _find_bend(wedge, label_y)
            leader.set_data(
                [np.cos(bend_angle), bend_radius * np.cos(bend_angle), 1.2 * side],
                [np.sin(bend_angle), bend_radius * np.sin(bend_angle), label_y],
            )
            annotation.xy, annotation.xyann = (1.2 * side, label_y), (4 * side, 0)

    for text, _ in side_wedges:
        # 輪に接する始点 (index=0) のみに小さな丸マーカーを付けて接続点を明示する。
        leader_lines += ax.plot(
            [],
            [],
            "o-",
            color="gray-500",
            linewidth=0.75,
            markersize=2.5,
            markevery=[0],
            markeredgewidth=0,
            clip_on=False,
            zorder=4,
        )
        annotations.append(
            ax.add_artist(
                _Placed(text, place, color="gray-700", ha="left" if side > 0 else "right")
            )
        )


# ======== 構成比の輪 ========
def donut(
    ax: Axes, parts: dict[str, float], main: str, color: str = "blue", form: str = "{:.0%}"
) -> list[patches.Wedge]:
    """構成比をドーナツグラフとして `ax` へ描画し、扇形 `Wedge` のリストを `parts` と同順で返す。

    `parts` は項目名と非負の値の辞書であり、12 時の位置から時計回りに記載順で並べる。主役の `main`
    のみを `color` で塗り、その割合と名前を輪の中央へ大きく表示する。残りの項目は灰色の階調で塗り、
    名前と割合を輪の左右外側へ 1 列にそろえて引き出し線で結ぶ。`form` は 0〜1 の比率に対する書式である。
    """
    shares = {name: value / sum(parts.values()) for name, value in parts.items()}

    # 主役以外の項目へ、gray-400 から gray-200 まで均等に補間した灰色を順に割り当てて輪を描く。
    gray_gradient = blend((GRAYS[400], GRAYS[200]), (0, 1))
    gray_cycle = iter([gray_gradient[int(index)] for index in np.linspace(0, 255, len(parts) - 1)])
    wedges, _ = ax.pie(
        shares.values(),
        startangle=90,
        counterclock=False,
        colors=[color if name == main else next(gray_cycle) for name in shares],
        wedgeprops={"width": 0.32, "edgecolor": "white", "linewidth": 1.5},
    )
    ax.set(xlim=(-1, 1), ylim=(-1, 1))

    # 輪の中央へ主役の割合を大きく表示し、その直下へ主役の項目名を配置する。
    ax.annotate(
        form.format(shares[main]),
        (0, 0),
        xytext=(0, -3),
        textcoords="offset points",
        ha="center",
        va="baseline",
        fontsize=28,
        weight="bold",
        color=color,
    )
    ax.annotate(
        main,
        (0, 0),
        xytext=(0, -12),
        textcoords="offset points",
        ha="center",
        va="top",
        fontsize=13,
    )

    # 主役以外の扇形を、中心角の余弦の符号により右側 (side=1) と左側 (side=-1) へ分けて配置する。
    for side in (1, -1):
        side_wedges = [
            (f"{name} {form.format(shares[name])}", wedge)
            for name, wedge in zip(shares, wedges)
            if name != main and np.cos(np.radians(wedge.theta1 + wedge.theta2) / 2) * side > 0
        ]
        _name_wedges(ax, side_wedges, side)
    return wedges


# ======== 文字・矢印・平面 ========
def label(
    ax: Axes,
    text: str,
    at: Any,
    side: str = "right",
    color: str = "gray-600",
    gap: float = 6,
    **options: Any,
) -> Annotation:
    """座標 `at` の近傍に注記 `text` を配置し、生成した `Annotation` を返す。

    `side` には配置方向 (`"right"`・`"left"`・`"above"`・`"below"`、および `"above left"` のような
    斜め方向の組み合わせ、中央配置の `""`) を指定する。`gap` は `at` からのオフセット距離 (bp) である。
    `color` がテーマ色相名の場合は視認性のため同色の濃い段階 (`deep`) で描画する。`options` は
    `ax.annotate` へそのまま転送する。
    """
    # 方向指定文字列から水平 (-1/0/1) と垂直 (-1/0/1) のオフセット符号を求める。
    dx = ("right" in side) - ("left" in side)
    dy = ("above" in side) - ("below" in side)
    return ax.annotate(
        text,
        at,
        xytext=(dx * gap, dy * gap),
        textcoords="offset points",
        fontsize=options.pop("fontsize", 11),
        color=_ink(color) if color in HUES else color,
        ha={1: "left", 0: "center", -1: "right"}[dx],
        va={1: "bottom", 0: "center", -1: "top"}[dy],
        **options,
    )


def arrow(
    ax: Axes,
    start: Any,
    end: Any,
    color: str = "gray-900",
    width: float = 2,
    halo: float = 0,
    **options: Any,
) -> patches.FancyArrowPatch:
    """データ座標 `start` から `end` へ矢印を描画し、生成した `FancyArrowPatch` を返す。

    `width` は線幅 (bp) で、矢尻の大きさ (`mutation_scale = 4 + 2.5 * width`) も連動する。
    `halo` に正の値を指定すると、有彩色の面の上でも見分けやすいよう両側に幅 `halo` (bp) の
    白い縁取りを付ける。`options` は `FancyArrowPatch` へ転送する。
    """
    # 塗りつぶし矢尻 (`-|>`) は角を鋭く保ち、線のみの矢尻 (`->`) は端と角を丸める。
    if "|" in current["head"]:
        stroke_style = {"capstyle": "butt", "joinstyle": "miter"}
    else:
        stroke_style = {"capstyle": "round", "joinstyle": "round"}
    if halo:
        options["path_effects"] = [
            patheffects.withStroke(linewidth=width + 2 * halo, foreground="white")
        ]
    return ax.add_patch(
        patches.FancyArrowPatch(
            start,
            end,
            arrowstyle=current["head"],
            mutation_scale=4 + 2.5 * width,
            color=color,
            linewidth=width,
            shrinkA=0,
            shrinkB=0,
            **stroke_style,
            zorder=options.pop("zorder", 3),
            **options,
        )
    )


def plane(ax: Axes, radius: float) -> Axes:
    """`ax` をベクトルや図形変換の描画向け平面として構成し、`ax` 自身を返す。

    表示範囲を `[-radius, radius]` の正方形かつ等縮尺に設定し、外枠と目盛りを非表示にして
    原点を通る薄い灰色の座標軸を描画する。ベクトルは `arrow`、図形は `plot` でこの上に描く。
    """
    ax.set(xlim=(-radius, radius), ylim=(-radius, radius), aspect="equal", xticks=[], yticks=[])
    ax.spines[:].set_visible(False)
    for draw_axis in (ax.axhline, ax.axvline):
        draw_axis(0, color="gray-300", linewidth=0.75, linestyle="-", zorder=0.5)
    return ax
