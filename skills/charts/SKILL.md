---
name: charts
description: >-
  数値で形が決まる図を matplotlib で新規に作成、または既存の .py のグラフを修正し、共通のデザインで PDF・PNG・SVG に書き出すためのスキルです。対象とする図は、測定値や集計値のグラフ、関数や計算結果の曲線、散布図、分布、等高線、ヒートマップ、ベクトルや図形の変換などです。「グラフにして」「この CSV を可視化して」「実験結果を論文用の図にして」「matplotlib で描いて」のような依頼を受けた際に使用してください。
---

# matplotlib でグラフを作る

このスキルでは、色や書体、文字の大きさ、線の太さを [figstyle](./style/figstyle/) で matplotlib の既定値として定めてあります。軸の位置や棒の幅、点の縁取りなど、既定値だけでは決まらない部分は、「見た目の決まりをプログラムに書く」の節に従って、プログラムに書いてください。また、文字はすべて LaTeX で組版されるため、数式には `bmatrix` や `\underbrace`、`\bm` などの LaTeX の命令をそのまま使用できます。

初めて使用する際は、まず [standard.png](./catalog/standard.png) を開いて、描画できるグラフと使用できる色、目標とする見た目を把握し、それぞれの書き方を [standard.py](./catalog/standard.py) で確認してください。続けて、作成したい図に近い見本のプログラムを次の表から選んで読み、同じ名前で始まる PNG ファイルに保存してある結果と見比べながら、全体の組み立て方を確認してください。

| 見本 | 参考になる点 |
| :-- | :-- |
| [waiting-time.py](./examples/waiting-time.py) | 比較対象を灰色にし、線の端に名前を書いて、主役の線に読み手の注意を向ける方法 |
| [step-size.py](./examples/step-size.py) | 条件を変えた結果を、目盛りをそろえて横に並べ、比較する方法 |
| [svd-steps.py](./examples/svd-steps.py) | 図形やベクトルを描き、1 つのプログラムから段階ごとの図を書き出す方法 |

## 伝えたい結論を 1 文にまとめる

描き始める前に、グラフを見た人に伝えたい結論を、waiting-time.py における「窓口ごとに並ぶより、1 列に並んで空いた窓口へ進むほうが、平均の待ち時間は半分以下になる」のように 1 文で書き出してください。この 1 文は、どのデータを載せ、どこを目立たせるかを決める基準となりますが、グラフの中には書かず、図を渡す際にキャプションとして添えます。グラフの中に書く文字は、軸の名前と単位、系列の名前、読み手に注目させたい値にとどめてください。

次に、結論を確かめるために読み手が何と何を見比べるのかを考え、それらを最も比較しやすいグラフを選択してください。量の大小は棒の長さ、変化は線の傾き、2 つの量の関係は点の散らばり、ばらつきは分布の形で表し、比較する対象どうしは、同じ軸の上に配置するか、目盛りをそろえて隣に配置します。単位の異なる 2 つの量を、1 つの枠に左右 2 本の縦軸を立てて描くと、線の交点に意味があるように見えてしまうため、グラフを上下に分割して横軸をそろえてください。また、数値が 2、3 個しかない場合や、正確な値を読み取らせたい場合は、文章や表のほうが早く伝わるため、その旨を依頼者に伝えてください。

## 通常の matplotlib のコードとして書く

グラフのプログラムは、次のように通常の matplotlib のコードとして記述します。`figstyle` は自動で読み込まれ、プログラムの終了時に残っている図は `scripts/build.py` がまとめて書き出すため、`savefig` と `plt.close` は呼び出さないでください。`savefig` を呼び出すと、スキルが書き出す図とは別の余分なファイルが残り、`plt.close` で閉じた図は書き出されません。また、読み込めるデータは、プログラムと同じフォルダーか、その中のフォルダーにあるもののみです。

```python
import matplotlib.pyplot as plt
import pandas as pd
from figstyle import name_lines

data = pd.read_csv("latency.csv")

fig, ax = plt.subplots()
ax.plot(data["users"], data["before"], color="gray-400", label="変更前")
ax.plot(data["users"], data["after"], color="blue", label="変更後")
name_lines(ax)
ax.set(xlabel="同時に使う人数", ylim=(0, 600), yticks=range(0, 601, 200))
ax.annotate(
    "応答時間 (ミリ秒)",
    (0, 1),
    (-28, 14),
    xycoords="axes fraction",
    textcoords="offset points",
    fontsize=11,
)
ax.spines[["left", "bottom"]].set_position(("outward", 6))
```

色は `blue` や `gray-400` のような名前で指定し、結論の主役となる系列がある場合は、主役のみに色を付けて、比較対象は灰色の濃淡で描き分けてください。値を書き添える場合も、主役のみで十分です。一方、対等な系列を比較する場合は、色を指定しなければ、青、赤、琥珀、緑、紫の順に自動で色が付きます。ただし、複数の図に同じ系列が登場する場合は、どの図でも同じ色になるよう、名前で色を指定してください。

面の色で値を表す場合、値の大小のみを表すのであれば、既定の `sequential` を使用します。`sequential` では小さい値が濃い青、大きい値が明るい黄になり、谷底のように小さい値の側を見せたい場合は、`sequential_r` で向きを反転させると、その部分が明るくなります。正と負のように中心から 2 方向に分かれる値には `diverging` を使用します。`diverging` では、`vmin` と `vmax` を中心の値から等しい幅に設定してください。リスクの大きさや遅延の日数のように、値が大きいほど警戒を促したい値には `alert` を使用します。`alert` では、値が大きいほど色が濃くなり、淡い黄から橙を経て濃い赤へと変化します。面の上に重ねる線や点は、`gray-700` にすると面の色に紛れません。

棒は長さで量を表すため、軸を常に 0 から始めます。線や点のグラフの軸は、変化の形を見せたい場合は値の存在する範囲とし、0 と比べた大きさを見せたい場合は 0 から始めてください。

目標や節目の線は `axhline` と `axvline` で、予測の期間や許容範囲は `axvspan` と `axhspan` で描きます。破線は、目標や予測、理論値のように、測定値ではないものを表します。

棒グラフで正確な値も読み取らせたい場合は、`bar_label` ですべての棒に値を書き添えてください。このとき、値の軸の数字と目盛り線は、情報が重複するため消してください。同様に、ヒートマップでも `cell_label` でマスに値を書き添えれば、カラーバーは不要です。リスクの一覧のように、値の代わりに言葉を書き添えたい場合は、マスと同じ並びの表を `cell_label` に渡します。

系列の名前は、凡例と見比べる手間を省き、色を見分けにくい人にも伝わるよう、凡例ではなく線や点のすぐそばに書いてください。線では、`plot` に `label` で名前を付けたうえで、最後に `name_lines(ax)` を呼び出します。名前はそれぞれの線の右端に並び、線の端どうしが近ければ重ならないよう上下にずれ、目標や節目の線にも同様に名前が入ります。点の集まりのそばや線の途中に名前を書く場合は、`label(ax, "始点", (x, y), "above")` のように、位置と、その位置に対してどちら側に配置するかを指定してください。積み上げた棒グラフのように、そばに名前を書く場所がない場合に限り、`legend` を使用します。

グラフと並べる表は、`table(ax, rows, header=["店舗", "売上"])` で記述します。横棒グラフと `sharey` で縦軸を共有しておくと、表の各行と棒の高さがそろいます。

ベクトルや図形は、`plane` で縦横の縮尺がそろった平面を作成し、`arrow` で矢印を引いて描きます。色の付いた面の上に引く矢印は、`halo=2` で白い縁を付けると見分けやすくなります。また、1 つのプログラムで複数の図を作成すると、`svd-steps-1` のように番号の付いたファイルに分割されます。ただし、`plt.subplots(num="before")` のように名前を付けた図では、番号の代わりにその名前が使用されます。少しずつ段階が進む図では、すべての図で大きさと軸の範囲をそろえておくと、ページをめくった際に、変化した部分のみが読み手の目に入ります。

グラフに載せる値は、プログラムに書き写さず、ファイルから読み込むか、式で計算してください。そうすれば、データが更新されても描き直すだけで済み、値の出どころも後からたどれます。ファイルの場所は、プログラムのあるフォルダーを基準とした相対パスで記述します。データがプログラムのフォルダーの外にある場合は、そのままでは読み込めないため、プログラムと同じフォルダーへコピーし、コピー元の場所をプログラムのコメントに記載してください。理論値や説明のために作成した値を使用する場合は、測定値と誤解されないよう、その旨をキャプションに明記してください。

## 見た目の決まりをプログラムに書く

書体、文字の大きさ、目盛り線の色、線の太さは自動で決まります。次の決まりは自動では適用されないため、**該当するものをすべて、毎回プログラムに書いてください。** 1 つの資料に載せるグラフは、同じ決まりで見た目をそろえます。

### どのグラフにも書くこと

縦軸の名前は `ylabel` を使わず、軸の上に横書きで置きます。

```python
ax.annotate(
    "売上 (万円)",
    (0, 1),
    (-28, 14),
    xycoords="axes fraction",
    textcoords="offset points",
    fontsize=11,
)
```

- **縦軸の名前の位置：** 上の `-28` は、名前の左端を目盛りの数字の左端にそろえるための値で、グラフごとに変えます。線と点のグラフでは、最も長い数字が 1 桁なら `-21`、2 桁なら `-28`、3 桁なら `-35`、`15,000` のような 5 桁なら `-52` が目安です。縦棒グラフとヒストグラムでは、これより 10 だけ 0 に近い値にし、目盛りの数字を消した場合は `0` にします。描画した PNG で左端を見比べ、ずれていれば直してください。
- **軸の範囲と目盛り：** 数値の軸は、`ax.set(ylim=(0, 60), yticks=range(0, 61, 20))` のように、両端が目盛りに一致する範囲にし、目盛りは 3〜6 個にします。
- **大きな数：** 10,000 以上の目盛りがある軸は、`ax.yaxis.set_major_formatter("{x:,.0f}")` で 3 桁ごとに区切ります。
- **題：** 縦軸の名前か凡例がグラフの上にある場合は、`ax.set_title("題", pad=32)` とします。横に並べたグラフでは、すべて同じ `pad` にします。
- **複数行の文字：** `linespacing=1.2` を指定します。

### 線と点のグラフ

```python
ax.spines[["left", "bottom"]].set_position(("outward", 6))
ax.plot(x, y, "o-", color="blue", markeredgecolor="white", markeredgewidth=0.75, clip_on=False)
ax.scatter(x, y, color="blue", edgecolors="white", linewidths=0.75, clip_on=False)
ax.grid(True)  # 散布図のみ。縦横に目盛り線を引く
ax.fill_between(x, low, high, color="blue", alpha=0.15, linewidth=0)
ax.errorbar(
    x,
    y,
    error,
    fmt="o",
    color="blue",
    elinewidth=1.5,
    markeredgecolor="white",
    markeredgewidth=0.75,
)
```

`markeredgecolor`、`markeredgewidth`、`clip_on` は、点を付ける線にだけ書きます。

- **0 の線：** 正負の両方がある軸では、`ax.axhline(0, color="gray-300", linewidth=0.75, zorder=0.5)` で 0 の目盛り線を濃くします (横軸は `axvline`)。
- **項目名を縦に並べる場合：** `ax.set_ylim(len(names) - 0.5, -0.5)` で上から順に並べ、`ax.spines["left"].set_visible(False)`、`ax.tick_params(axis="y", length=0)`、`ax.grid(False)`、`ax.grid(True, axis="x")` を書きます。

### 目標の線と、期間や範囲の帯

```python
ax.axhline(
    50, color="gray-500", linewidth=1, linestyle="--", zorder=1.5, label="目標"
)  # axvline も同じ
ax.axvspan(start, end, facecolor="gray-50", linewidth=0, zorder=0.4)  # axhspan も同じ
```

### 日付の軸

```python
from matplotlib.dates import MonthLocator, num2date


def month_label(value, position):
    """左端と 1 月にだけ、2 行目に年を付ける。"""
    day = num2date(value)
    return f"{day.month} 月\n" + (f"{day.year} 年" if position == 0 or day.month == 1 else "")


ax.xaxis.set_major_locator(MonthLocator((1, 4, 7, 10)))
ax.xaxis.set_major_formatter(month_label)
```

### 棒グラフ

縦棒です。`bar_label` ですべての棒に値を書いた場合は、値の軸の数字と目盛り線を消します。

```python
bars = ax.bar(names, values, width=0.5, color="blue")
ax.set_xlim(-0.5, len(names) - 0.5)
ax.spines["left"].set_visible(False)
ax.tick_params(length=0)
ax.bar_label(bars, fontsize=11, padding=3)
ax.grid(False)  # 値を書いた場合のみ
ax.tick_params(axis="y", labelleft=False)  # 値を書いた場合のみ
```

横棒です。上から順に並べ、値の軸に目盛り線を引きます。

```python
bars = ax.barh(names, values, height=0.5, color="blue")
ax.set_ylim(len(names) - 0.5, -0.5)
ax.spines[["left", "bottom"]].set_visible(False)
ax.tick_params(length=0)
ax.grid(False)
ax.grid(True, axis="x")  # 値を書いた場合は書かない
ax.tick_params(axis="x", labelbottom=False)  # 値を書いた場合のみ
```

- **0 の線：** 横棒と、正負の両方がある縦棒では、`ax.axvline(0, color="gray-600", linewidth=0.75, zorder=2.5, clip_on=False)` で 0 の線を引きます (縦棒は `axhline`)。正負の両方がある縦棒では、`ax.spines["bottom"].set_visible(False)` も書きます。負の値は、`fmt=lambda v: f"{v:+.0f}".replace("-", "−")` のように、本物のマイナス記号で書きます。
- **積み上げ：** `ax.bar(..., edgecolor="white", linewidth=1)` で境目に白い線を入れます。中の値は `ax.bar_label(bars, label_type="center", fontsize=11, color="white")` とし、淡い色の棒では `color="gray-900"` にします。
- **系列を横に並べる棒：** `ax.grouped_bar(..., group_spacing=0.8, bar_spacing=0.06)` とします。
- **一部の棒だけに値を書く場合：** 目盛り線を残し、`ax.bar_label(..., bbox={"facecolor": "white", "pad": 0})` で文字の背後を白くします。
- **ヒストグラム：** `ax.hist(..., edgecolor="white", linewidth=1)` とし、`ax.spines["left"].set_visible(False)` と `ax.tick_params(axis="y", length=0)` を書きます。
- **箱ひげ図：** `ax.boxplot(..., widths=0.4)` と `ax.tick_params(axis="x", length=0)` を書きます。

### 面の色で値を表すグラフ (`imshow`、`pcolormesh`、`contourf`)

```python
ax.spines[:].set_visible(False)
ax.tick_params(length=0, pad=8)
ax.grid(False)

colorbar = fig.colorbar(cells, cax=ax.inset_axes((1.04, 0, 0.04, 1)))
colorbar.outline.set_visible(False)
colorbar.ax.tick_params(length=0)
```

`diverging` を使う場合は、`vmin=-1, vmax=1` のように、0 を中心に両側を同じ幅にします。

### 凡例

```python
ax.legend(ncols=99, loc="lower right", bbox_to_anchor=(1, 1))
```

### 横に並べたグラフ

`sharex` や `sharey` で目盛りの数字を省いた内側のグラフでは、`ax.spines["left"].set_visible(False)` と `ax.tick_params(axis="y", length=0)` で、縦軸の線と目盛りを消します。

## 載せる資料に合わせてテーマを選ぶ

見た目のテーマには `standard` と `business` の 2 つがあり、何も指定しない場合は `standard` が適用されます。`standard` は明るい色使いが特徴で、技術資料や論文、製品の紹介に適しています。一方、経営会議の資料や、金融機関、コンサルティング会社の報告書のように、落ち着いた見た目が求められる場合は、プログラムの冒頭に次の指定を記述して、`business` に切り替えてください。`business` では、濃紺と灰色が基調となります ([business.png](./catalog/business.png))。

```python
from figstyle import use

use("business")
```

色の名前、文字の大きさ、余白は 2 つのテーマで共通であるため、この指定を変更するだけで、同じグラフがもう一方の見た目に切り替わります。`business` の落ち着いた印象は色数の少なさから生まれるため、全体を灰色の濃淡で描いて主役のみを濃紺にし、少ない色を強く効かせてください。なお、赤は負の値や悪化のように注意を促したい箇所のために残してあり、自動で付く系列の色には含まれていません。1 つの資料に載せるグラフは、同じテーマにそろえてください。

## グラフを描画し、読み手の視点で確認する

プログラムは、依頼者から場所の指定がなければ、グラフを載せる文書の隣の `figures/` に保存してください。文書の隣に `images/` のような図のフォルダーがすでにある場合は、そのフォルダーを使用します。載せる文書が決まっていない場合は、作業中のプロジェクトの直下の `figures/` に保存してください。ファイル名は、`fig1` ではなく `sales-trend` のように、グラフの内容を表す名前にします。

```text
docs/
├── report.md             グラフを載せる文書
└── figures/
    ├── sales.csv         グラフのデータ
    ├── sales-trend.py    グラフのプログラム
    ├── sales-trend.pdf   build.py の出力
    └── sales-trend.svg   build.py の出力 (--svg を付けた場合)
```

このように、文書、データ、プログラム、出力を近くにまとめておけば、文書を読んだ人が後からグラフを修正する際に、元のプログラムとデータをすぐに見つけられます。そのため、グラフをコミットする場合は、出力だけでなくプログラムとデータも含めてください。

図は、このスキルの `scripts/build.py` で描画してください。描画した PDF は、プログラムと同じ場所に出力されます。

```bash
./scripts/build.py path/to/chart.py
```

実行に必要なソフトウェアは `podman` と `uv` のみで、matplotlib と LaTeX、フォントは、[Containerfile](./container/Containerfile) で版を固定したコンテナに含まれています。初回の実行時のみ、このコンテナの準備に 10 分程度かかります。使用したい Python のライブラリーがコンテナに含まれていない場合は、Containerfile の `pip install` の行に `名前==版` の形で追加すると、次に描画する際にコンテナが自動で更新されます。また、描画時間の大半は LaTeX の起動に費やされるため、図が多い場合は 1 つのプログラムにまとめると、その分だけ早く完了します。なお、`--rebuild` を付けて実行すると、コンテナを最初から作り直せます。

`scripts/build.py` は、文字が図からはみ出している箇所、文字どうしが重なっている箇所、文字に線や点、矢印がかかっている箇所を検出すると警告します。点の名前がどの点を指すのか紛らわしい場合、点がグラフの縁で切れている場合、左右に並ぶグラフの題の高さが異なる場合も、同様に警告します。警告が表示された場合は、まず `label` で名前を配置する側や対象の点を変更し、それでも収まらなければ、図を大きくするか、載せる文字を減らしてください。

警告がなくなったとしても、結論が伝わるグラフになったとは限りません。`scripts/build.py` は、確認用の画像をプログラムと同じ場所の `.cache/` に作成し、その場所を表示します。必ずこの画像を開き、このグラフを初めて見る人の立場で、目に入った順に読み取れる内容を言葉にして、最初に書いた 1 文と一致すれば完成とします。一致しない場合は、比較の方法を変更する、主役以外を灰色にする、軸の範囲を見直すなどして、構成から考え直してください。

1 つのプログラムで 2 枚以上の図を描画した場合は、確認用の画像も図ごとに作成されます。すべての画像を開き、図どうしで色や大きさがそろっているかも確認してください。

`.cache/` は、git の管理対象から自動で除外されます。なお、`build.py` は、同じ名前のファイルを上書きするだけで、以前に書き出したファイルを削除しません。図を減らしたり名前を変更したりした場合は以前の PDF と SVG が、`--svg` を付けずに描き直した場合は以前の SVG が、古い内容のまま残るため、不要であれば削除してください。

## 載せる大きさに合わせる

文字の大きさは、標準が 13pt、目盛りと注記が 11pt であり、図の大きさを変更しても変化しません。そのため、`figsize` を実際に載せる大きさに合わせておくと、縮小によって文字が読めなくなる事態を防げます。`figsize` の既定は 4.8 × 3.2 インチ (122 × 81 mm) です。論文の 1 段のように狭い場所に載せる場合は、`figsize` を載せる大きさの 1.4 倍程度にとどめておくと、縮小後の文字が本文より少し小さくなります。既定の大きさは、幅 85 mm の段に載せる場合に、ちょうどこの割合になります。一方、スライドのように大きく映す場合は、小さめの `figsize` で作成して拡大すると、文字も線もそろって大きくなります。

LaTeX の文書には、PDF を載せてください。ウェブページや Markdown の文書には、`--svg` を付けて実行した際にプログラムと同じ場所に書き出される SVG を、`![売上の推移](figures/sales-trend.svg)` のように直接参照して載せます。別の場所へコピーしなければ、グラフを修正して同じコマンドで描画し直すだけで、文書のグラフも更新されます。SVG を表示できない場所に載せる場合に限り、`.cache/` に作成された確認用の PNG 画像を、使用する場所へコピーしてください。PNG の解像度は `--scale` で変更でき、既定は 2 倍です。
