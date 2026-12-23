---
name: rust
description: Rust のコーディング規約です。Rust のコードを書くときや変更するときに、必ず参照してください。
---

# Rust のコーディング規約

## 8 つのルール

1. `const` と `static` を除き、変数宣言の左辺には型を書かないでください。型を指定しないとコンパイルできない場合だけ、`collect::<Vec<_>>()` のように、ターボフィッシュなどで右辺に書いてください。推論できる部分は `_` で構いません。左辺に書くのは、トレイトオブジェクトにする場合と、`let x: u32;` のように後から代入する場合だけです。
2. 変換先の型を示す必要がある場合は、`into` ではなく `Foo::from(x)` と書いてください。
3. コメントとドキュメントは日本語で、エラーメッセージとプログラムの出力は英語で書いてください。
4. ドキュメントコメントは、公開か非公開かを問わず、フィールドやバリアントも含めたすべての項目に書いてください。ただし、トレイトの実装には不要です。形式は [Rust API Guidelines のドキュメントの章](api-guidelines/documentation.md) に従い、`# Errors` などの見出しは英語のままにしてください。
5. ドキュメントコメントには、副作用、空や境界の値の扱い、結果の並び順、数値の単位と範囲など、実装を読まずに使えるだけの情報を書いてください。内部の手順は、ドキュメントコメントではなく関数の中のコメントに書いてください。
6. 関数の中では、段落ごとに、何をしているかを 1〜2 文のコメントで書いてください。コードを 1 行ずつ言い換えるのではなく、段落全体で何をするのかをまとめ、理由があれば、それも書いてください。段落が 1 つだけの関数と、値を返すだけの段落には不要です。
7. 添字や境界の計算、3 段以上のメソッドチェーン、条件が重なる `if`、ビット演算、正規表現など、読み解くのに手間がかかる箇所には、段落の途中でもコメントを書いてください。
8. 次の箇所には、必ず根拠を書いてください。
   - 定数: その値にした理由
   - `expect`、`unwrap`、エラーの無視: 問題ないと言える理由 (`expect` のメッセージではなく、日本語のコメントに書く)
   - `unsafe`: `// SAFETY:` に続けて、安全だと言える理由

次のコードは、8 つのルールに従った見本です。

```rust
use std::fs;
use std::io;
use std::path::Path;

/// 残しておくバックアップの個数。
///
/// バックアップは 1 日に 1 つ作られるので、1 週間前まで戻せるようにこの値にしている。
const RETAINED_BACKUPS: usize = 7;

/// `directory` の古いバックアップを削除し、新しいものを `RETAINED_BACKUPS` 個だけ残す。
///
/// 拡張子が `bak` のファイルをバックアップと見なす。新しさは更新日時ではなく名前で比べるので、
/// 名前は `2026-01-31.bak` のような日付でなければならない。個数が `RETAINED_BACKUPS` 以下なら、
/// 何も削除しない。
///
/// # Errors
///
/// `directory` を読み取れない場合と、ファイルを削除できない場合にエラーを返す。削除は古い順に行い、
/// 失敗した時点でやめる。それまでに削除したファイルは元に戻らない。
fn remove_old_backups(directory: &Path) -> io::Result<()> {
    // 無関係なファイルを消さないよう、バックアップだけを集める。
    let mut backups = Vec::new();
    for entry in fs::read_dir(directory)? {
        let path = entry?.path();
        if path.extension().is_some_and(|extension| extension == "bak") {
            backups.push(path);
        }
    }

    // 古い順に並べ、残す個数を超えた分を先頭から選ぶ。
    // 日付の桁数はそろっているので、名前の順がそのまま日付の順になる。
    backups.sort_unstable();
    // 残す個数に満たないときに引き算が負にならないよう、0 で止める。
    let expired_count = backups.len().saturating_sub(RETAINED_BACKUPS);
    let expired_backups = backups.iter().take(expired_count);

    // 途中で失敗しても新しいものが残るよう、古い順に削除する。
    for path in expired_backups {
        match fs::remove_file(path) {
            // ほかのプロセスが先に削除していても、目的は果たせているので無視する。
            Err(error) if error.kind() == io::ErrorKind::NotFound => {}
            result => result?,
        }
    }

    Ok(())
}
```

## Google の Rust Style Guide

コードを書く前に、このファイルと同じディレクトリにある [rustguide.md](rustguide.md) (Google の Rust Style Guide) の全文を読み、それにも従ってください。Chrome、Android、Fuchsia など、特定のプロジェクト向けの記述は対象外です。8 つのルールと矛盾する場合は、8 つのルールを優先してください。

`rustguide.md` が従うように求めている Rust API Guidelines は、`api-guidelines/` に収録しています。公開する API を設計するときは、[checklist.md](api-guidelines/checklist.md) で関係する項目を探し、必要な章だけを読んでください。
