---
name: charts
description: >-
  数値で形が決まる図を matplotlib で新規に作成、または既存の .py のグラフを修正し、共通のデザインで PDF・PNG・SVG に書き出すためのスキルです。対象とする図は、測定値や集計値のグラフ、関数や計算結果の曲線、散布図、分布、等高線、ヒートマップ、ベクトルや図形の変換などです。「グラフにして」「この CSV を可視化して」「実験結果を論文用の図にして」「matplotlib で描いて」のような依頼を受けた際に使用してください。
---

# matplotlib でグラフを作る

このスキルは、共通のデザインのグラフを通常の matplotlib のコードで書き、PDF・PNG・SVG に書き出すためのものです。色、書体、文字の大きさ、線の太さは自動で決まります。軸の位置や棒の幅など、自動では決まらない部分は、見本と同じ書き方をして見た目をそろえます。文字は LaTeX で組版されるため、数式には `bmatrix` や `\underbrace` などの命令も使用できます。

## 進め方

1. グラフを見た人に伝えたい結論を、1 文で書き出します。この 1 文を基準に、載せるデータと目立たせる場所を決めます。グラフの中には書かず、図を渡す際にキャプションとして添えます。
2. 結論を確かめるために何と何を見比べるのかを考え、最も比較しやすいグラフの種類を選びます。量の大小は棒の長さ、変化は線の傾き、2 つの量の関係は点の散らばり、ばらつきは分布の形で表します。数値が 2、3 個しかない場合や、正確な値を読み取らせたい場合は、文章や表のほうが早く伝わる旨を依頼者に伝えてください。
3. [standard.png](./catalog/standard.png) を開いて、描きたいものに近いグラフを探します。各グラフの上に書かれた命令の名前で [standard.py](./catalog/standard.py) を検索し、書き方を確認します。色の選び方と、すべてのグラフに共通する決まりも、「色見本」と「グラフ見本」の見出しの下のコメントで確認してください。
4. 見本の書き方に合わせてプログラムを書き、`scripts/build.py` で描画します。グラフの形式は `--format` で選びます。警告が表示された場合は、[layout_check.py](./scripts/layout_check.py) の冒頭の説明に従って直します。
5. 表示された場所にある確認用の画像をすべて開き、初めて見る人の立場で、読み取れる内容を言葉にします。最初に書いた 1 文と一致すれば完成です。一致しない場合は、グラフの種類や目立たせる場所から考え直します。

## プログラムの形

```python
import matplotlib.pyplot as plt
import pandas as pd

# 点や線に添える文字の書式と、縦軸の名前を軸の上に横書きで置くための書式。
note_style = {"textcoords": "offset points", "fontsize": 11}
name_style = {"xycoords": "axes fraction", **note_style}

data = pd.read_csv("latency.csv")

fig, ax = plt.subplots()
ax.plot(data["users"], data["before"], color="gray-600")
ax.plot(data["users"], data["after"], color="blue")
# 系列の名前は、線の右端から 10bp 離して書く。
last = data.iloc[-1]
ax.annotate(
    "変更前", (last["users"], last["before"]), (10, 0), va="center", color="gray-800", **note_style
)
ax.annotate(
    "変更後",
    (last["users"], last["after"]),
    (10, 0),
    va="center",
    color="blue-deep",
    weight="bold",
    **note_style,
)
ax.set(xlabel="同時に使う人数", ylim=(0, 600), yticks=range(0, 601, 200))
ax.annotate("応答時間 (ミリ秒)", (0, 1), (-35, 14), **name_style)
ax.spines[["left", "bottom"]].set_position(("outward", 6))
```

```bash
./scripts/build.py --format pdf path/to/chart.py
```

- プログラムの終了時に残っている図を `build.py` がまとめて書き出すため、`savefig` と `plt.close` は呼び出しません。
- 読み込めるデータは、プログラムと同じフォルダーか、その中のフォルダーにあるもののみです。
- 共通のデザインは `build.py` が自動で適用するため、`figstyle` の `import` は不要です。`business` テーマに切り替える場合にだけ `import` します。
- 文字は LaTeX の書き方で読み取られるため、`&`、`#`、`{`、`}` は `r"R\&D"` のように `\` を付けて書きます。ドル記号は `r"\textdollar 100"`、範囲を表す波線は `~` ではなく `〜` と書きます。
- 主役の系列にだけ色を付け、比較対象は灰色にします。系列の名前は、凡例ではなく線や点のそばに書きます。

## 出力されるファイル

グラフは、`--format` で選んだ形式だけが、プログラムと同じフォルダーにできます。`--format` は省略できません。複数の形式が必要な場合は、`--format pdf --format png` のように並べます。

`sales-trend.py` を描画すると、次のファイルができます。

| ファイル | できる条件 | 内容 |
| :-- | :-- | :-- |
| `sales-trend.pdf` | `--format pdf` | PDF のグラフ |
| `sales-trend.svg` | `--format svg` | SVG のグラフ。文字は図形に変換されます |
| `sales-trend.png` | `--format png` | PNG のグラフ。大きさは `--scale` で変えられます |
| `.cache/sales-trend.py/sales-trend.png` | 常にできる | 「進め方」の 5 で開く確認用の画像。依頼者に渡すグラフではありません |

## 詳しい説明の場所

| 知りたいこと | 参照先 |
| :-- | :-- |
| 色の選び方、グラフの種類ごとの書き方、名前や矢印の添え方、表、見せ方の決まり | [standard.py](./catalog/standard.py) のコメント |
| 濃紺と灰色のテーマ `business` への切り替えと、適した資料 | [business.py](./catalog/business.py) の冒頭 |
| 複数の図を描いたときのファイル名と、コンテナの準備 | [build.py](./scripts/build.py) の冒頭 |
| Python のライブラリーの追加方法 | [Containerfile](./container/Containerfile) の `pip install` の上 |
| 主役の線に読み手の注意を向ける見本 | [waiting-time.py](./examples/waiting-time.py) |
| 条件を変えた結果を、横に並べて比較する見本 | [step-size.py](./examples/step-size.py) |
| 図形やベクトルを描き、段階ごとの図に分ける見本 | [svd-steps.py](./examples/svd-steps.py) |
