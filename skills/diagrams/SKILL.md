---
name: diagrams
description: >-
  スライドや論文、ドキュメントに載せる図を TikZ (LaTeX) で新規に作成、または既存の .tex の図を修正し、共通のデザインで PDF・PNG・SVG に書き出すためのスキルです。対象とする図は、構成図、フロー図、シーケンス図、工程表のほか、数式や行列の各部分に説明を添えた図や、同じ図を 1 枚ずつ進めて見せる段階図などです。「図にして」「図解して」「構成図を描いて」「この数式を説明する図がほしい」「少しずつ進むスライドの図を作って」「TikZ で描いて」のような依頼を受けた際に使用してください。
---

# TikZ で図を作る

このスキルは、共通のデザインの図を TikZ で書き、PDF・PNG・SVG に書き出すためのものです。色、書体、箱の大きさ、線の太さ、箱と矢印の間隔は、`box` や `flow` などのスタイルを指定すると決まります。図を作る際に考えるのは、何を伝えるかと、それをどう配置するかの 2 点です。

## 進め方

1. 図を見た人に伝えたい結論を、1 文で書き出します。この 1 文を基準に、載せる要素と目立たせる場所を決め、結論に関係しない要素は載せません。図の中には書かず、図を渡す際にキャプションとして添えます。
2. 結論がどのような関係から成り立つのかを考え、関係を見た目で表せる配置を選びます。順番は並ぶ向き、並行するものは同じ列、所属は領域、対応は共通の色、変化は 1 枚ずつ進む段階図で表します。何がどこにつながるかを見せる場合は構成図、やり取りの順番を見せる場合はシーケンス図が適しています。文章のほうが早く伝わる場合は、その旨を依頼者に伝えてください。
3. [standard.png](./catalog/standard.png) を開いて、使用するスタイルを探します。使い分けと決まりは、[standard.tex](./catalog/standard.tex) の同じ見出しの下のコメントで確認します。続けて、「詳しい説明の場所」の表から描きたい図に近い見本を選び、書き方を確認します。
4. 見本の書き方に合わせて `.tex` ファイルを書き、`scripts/build.py` で描画します。図の形式は `--format` で選びます。警告が表示された場合は、[layout_check.py](./scripts/layout_check.py) の冒頭の説明に従って直します。
5. 表示された場所にある確認用の画像をすべて開き、初めて見る人の立場で、目に入った順に読み取れる内容を言葉にします。最初に書いた 1 文と一致すれば完成です。一致しない場合は、載せる要素や配置から考え直します。細かな位置の調整は、構成が決まってから行います。

## ソースの形

```latex
\documentclass[tikz, border=16bp]{standalone}
\usepackage{figstyle}
\begin{document}
\begin{tikzpicture}
\node[pill]            (reader) at (0,0)    {読者};
\node[box, blue-main]  (edge)   at (1,0)    {配信サーバー};
\node[box, white]      (cache)  at (2,0.5)  {キャッシュ};
\node[database]        (origin) at (2,-0.5) {原本};
\node[area=配信側, fit=(edge)(cache)(origin)] {};

\draw[flow] (reader) -- (edge);
\draw[flow] (edge) to[elbow] (cache);
\draw[flow] (edge) to[elbow] (origin);
\end{tikzpicture}
\end{document}
```

```bash
./scripts/build.py --format pdf path/to/figure.tex
```

- 座標の 1 単位は、標準の箱 1 つに間隔を加えた 1 マス (横 168bp、縦 92bp) です。箱は整数の座標に置き、2 つに枝分かれさせる場合は上下に 0.5 ずつずらします。
- 間隔が足りない場合は、箱を 1 つずつ動かさず、`\begin{tikzpicture}[x=200bp]` のようにマスの大きさを変えます。
- スタイルは、`box, blue-main` や `flow, async` のように、種類に色や性質を加えて指定します。
- 箱は、影も枠線もない `box` を基本とし、領域の中では `box, white` と書いて白くします。影の付く `card` と枠線の付く `open` は、箱を目立たせる目的では使用しません。
- 上下に並ぶ同じ役割の箱は、文字が最も長い箱に合わせて、`minimum width` で幅をそろえます。順番の番号や補足は、名前と 1 行に続けず、番号は箱の左端、補足は 2 行目に分けて置きます。
- `blue-main` のような濃い色で塗る要素は、結論の主役の 1 か所に絞ります。位置や色の違いは読み手に意味があると受け取られるため、意味のない違いを作りません。
- 図の中の文字は、ものや操作の名前、値、記号などの短い言葉にとどめ、対象のすぐそばに置きます。
- 計算で決まる位置や規則的に並ぶ要素は、計算結果の数値ではなく、式や `\foreach` で書きます。
- 読み込めるファイルは、`.tex` ファイルと同じフォルダーか、その中のフォルダーにあるもののみです。`figstyle` の場所の指定は不要です。

## 出力されるファイル

図は、`--format` で選んだ形式だけが `.tex` ファイルと同じフォルダーにできます。`--format` は省略できません。複数の形式が必要な場合は、`--format pdf --format png` のように並べます。

`login-flow.tex` を描画すると、次のファイルができます。

| ファイル | できる条件 | 内容 |
| :-- | :-- | :-- |
| `login-flow.pdf` | `--format pdf` | PDF の図 |
| `login-flow.svg` | `--format svg` | SVG の図。文字は図形に変換されます |
| `login-flow.png` | `--format png` | PNG の図。大きさは `--scale` で変えられます |
| `.cache/login-flow.tex/login-flow.png` | 常にできる | 「進め方」の 5 で開く確認用の画像。依頼者に渡す図ではありません |

## 詳しい説明の場所

| 知りたいこと | 参照先 |
| :-- | :-- |
| 箱、線、領域、色、文字、表、コードの使い分けと、すべての図に共通する決まり | [standard.tex](./catalog/standard.tex) のコメント |
| 濃紺と灰色のテーマ `business` への切り替えと、適した資料 | [business.tex](./catalog/business.tex) の冒頭 |
| 2 ページ以上ある図のファイル名と、コンテナの準備 | [build.py](./scripts/build.py) の冒頭 |
| LaTeX のパッケージの追加方法 | [Containerfile](./container/Containerfile) の `tlmgr install` の上 |
| 構成図で、処理の完了を待つ部分と待たない部分を区別する見本 | [upload-queue.tex](./examples/upload-queue.tex) |
| シーケンス図で、やり取りの順番と処理中の期間を示す見本 | [token-refresh.tex](./examples/token-refresh.tex) |
| 工程表で、期間と進み具合を示す見本 | [release-plan.tex](./examples/release-plan.tex) |
| 数式の各部分に、色と説明を添える見本 | [attention-formula.tex](./examples/attention-formula.tex) |
| 1 つのソースから、段階ごとのページを作る見本 | [binary-search.tex](./examples/binary-search.tex) |
