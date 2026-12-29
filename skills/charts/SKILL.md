---
name: charts
description: >-
  数値で形が決まる図を matplotlib で新規に作成、または既存の .py のグラフを修正し、共通のデザインで PDF・PNG・SVG に書き出すためのスキルです。対象とする図は、測定値や集計値のグラフ、関数や計算結果の曲線、散布図、分布、等高線、ヒートマップ、ベクトルや図形の変換などです。「グラフにして」「この CSV を可視化して」「実験結果を論文用の図にして」「matplotlib で描いて」のような依頼を受けた際に使用してください。
---

# matplotlib でグラフを作る

このスキルは、共通のデザインのグラフを通常の matplotlib のコードで書き、PDF・PNG・SVG に書き出すためのものです。色、書体、文字の大きさ、線の太さは自動で決まります。軸の位置や棒の幅など、自動では決まらない部分は、見本と同じ書き方をして見た目をそろえます。文字は LaTeX で組版されるため、数式には `bmatrix` や `\underbrace` などの命令も使用できます。

## 進め方

1. グラフを見た人に伝えたい結論を、1 文で書き出します。この 1 文を基準に、載せるデータと目立たせる場所を決めます。グラフの中には書かず、図を渡す際にキャプションとして添えます。
2. 結論を確かめるために何と何を見比べるのかを考え、グラフの種類を選びます。迷った場合は [design.md](./design.md) を参照してください。
3. [standard.png](./catalog/standard.png) を開いて、描きたいものに近いグラフを探します。各グラフの上に書かれた命令の名前で [standard.py](./catalog/standard.py) を検索し、書き方とコメントの決まりを確認します。
4. 見本の書き方に合わせてプログラムを書き、`scripts/build.py` で描画します。警告が表示された場合は、[output.md](./output.md) に従って直します。
5. 表示された場所にある確認用の画像をすべて開き、初めて見る人の立場で、読み取れる内容を言葉にします。最初に書いた 1 文と一致すれば完成です。一致しない場合は、グラフの種類や目立たせる場所から考え直します。

## プログラムの形

```python
import matplotlib.pyplot as plt
import pandas as pd
from figstyle import name_lines

# 縦軸の名前を、軸の上に横書きで置くための書式。
name_style = {"xycoords": "axes fraction", "textcoords": "offset points", "fontsize": 11}

data = pd.read_csv("latency.csv")

fig, ax = plt.subplots()
ax.plot(data["users"], data["before"], color="gray-400", label="変更前")
ax.plot(data["users"], data["after"], color="blue", label="変更後")
name_lines(ax)
ax.set(xlabel="同時に使う人数", ylim=(0, 600), yticks=range(0, 601, 200))
ax.annotate("応答時間 (ミリ秒)", (0, 1), (-35, 14), **name_style)
ax.spines[["left", "bottom"]].set_position(("outward", 6))
```

```bash
./scripts/build.py path/to/chart.py
```

- プログラムの終了時に残っている図を `build.py` がまとめて書き出すため、`savefig` と `plt.close` は呼び出しません。
- 読み込めるデータは、プログラムと同じフォルダーか、その中のフォルダーにあるもののみです。
- 主役の系列にだけ色を付け、比較対象は灰色にします。系列の名前は、凡例ではなく線や点のそばに書きます。

## 詳しい説明の場所

| 知りたいこと | 参照先 |
| :-- | :-- |
| グラフの種類、色、軸の範囲、テーマの選び方 | [design.md](./design.md) |
| 保存する場所、警告への対処、載せる大きさ、文書への載せ方 | [output.md](./output.md) |
| グラフの種類ごとの書き方と、見た目の決まり | [standard.py](./catalog/standard.py) |
| 名前、矢印、表、ドーナツグラフなどの部品の使い方 | [parts.py](./style/figstyle/parts.py) の各関数の説明 |
| 主役の線に読み手の注意を向ける見本 | [waiting-time.py](./examples/waiting-time.py) |
| 条件を変えた結果を、横に並べて比較する見本 | [step-size.py](./examples/step-size.py) |
| 図形やベクトルを描き、段階ごとの図に分ける見本 | [svd-steps.py](./examples/svd-steps.py) |
