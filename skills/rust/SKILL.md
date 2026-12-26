---
name: rust
description: Rust のコーディング規約を定めたスキルです。Rust のコードを作成する際や変更する際に、必ず参照してください。
---

# Rust のコーディング規約

この規約は、独自に定めた 8 つのルールと、Google の Rust Style Guide の 2 つで構成されています。2 つのうち 8 つのルールを基本とし、8 つのルールに記載のない事項のみ Google の規約に従ってください。両者の記述が矛盾する場合も、8 つのルールを優先します。この文書では、8 つのルールを示した後で、Google の規約と、Google の規約が準拠を求める Rust API Guidelines の参照方法を説明し、最後に 8 つのルールに従って記述した見本のコードを示します。

## 独自に定めた 8 つのルール

1. `const` と `static` を除き、変数宣言の左辺には型を記述しないでください。型を指定しなければコンパイルできない場合に限り、`collect::<Vec<_>>()` のように、ターボフィッシュなどを用いて右辺に記述します。その際、推論できる部分は `_` で省略して差し支えありません。左辺に型を記述するのは、値をトレイトオブジェクトとして扱う場合と、`let x: u32;` のように宣言した後で値を代入する場合のみです。
2. 変換先の型を明示する必要がある場合は、`x.into()` ではなく `Foo::from(x)` と記述してください。`x.into()` では読み手に変換先の型が見えず、型を示すには、ルール 1 に反して左辺に記述するか、`Into::<Foo>::into(x)` のような冗長な形で記述しなければならないためです。
3. コメントとドキュメントは日本語で記述し、エラーメッセージとプログラムの出力は英語で記述してください。
4. ドキュメントコメントは、公開されているかどうかを問わず、構造体のフィールドや列挙型のバリアントを含むすべての項目に記述してください。ただし、トレイトの実装には記述する必要はありません。説明はトレイトの定義に記述されており、rustdoc でも実装側にその説明が表示されるためです。形式は [Rust API Guidelines のドキュメントの章](api-guidelines/documentation.md) に従い、`# Errors` などの見出しは英語のまま使用してください。
5. ドキュメントコメントには、副作用、空の値や境界の値の扱い、結果の並び順、数値の単位と範囲など、実装を読まなくても項目を使用できるだけの情報を記述してください。一方、内部の処理手順は、ドキュメントコメントではなく、関数の中のコメントに記述します。
6. 関数の中では、空行で区切った処理のまとまり (段落) ごとに、その処理の内容を 1〜2 文のコメントで記述してください。コードを 1 行ずつ言い換えるのではなく、段落全体の処理を要約し、その処理を行う理由がある場合は、理由も併せて記述します。ただし、段落が 1 つしかない関数と、値を返すのみの段落には不要です。
7. 添字や境界の計算、3 段以上のメソッドチェーン、複数の条件を組み合わせた `if`、ビット演算、正規表現など、意味を読み取るのに手間のかかる箇所には、段落の途中であってもコメントを記述してください。
8. 次の箇所には、必ず根拠を記述してください。
   - 定数: その値を選択した理由
   - `expect`、`unwrap`、エラーの無視: 問題が生じないと判断できる理由 (`expect` のメッセージではなく、日本語のコメントとして記述する)
   - `unsafe`: 安全であると判断できる理由 (`// SAFETY:` に続けて記述する)

## Google の Rust Style Guide と Rust API Guidelines の参照方法

コードを作成する前に、`styleguide/` に収録している [rustguide.md](styleguide/rustguide.md) (Google の Rust Style Guide) の全文を読み込んでください。ただし、Chrome、Android、Fuchsia など、特定のプロジェクトを対象とした記述は適用しません。また、Google の規約の「Don't overuse type inference」では、ターボフィッシュよりも変数宣言に型を記述することが推奨されていますが、この点はルール 1 とルール 2 に従ってください。

`rustguide.md` が準拠を求めている Rust API Guidelines は、`api-guidelines/` に収録しています。全章を合わせると 2,500 行を超えるため、すべてを読み込む必要はありません。公開する API を設計する際に、[checklist.md](api-guidelines/checklist.md) から関係する項目を探し、必要な章のみを読み込んでください。

## 8 つのルールに従って記述した見本

次のコードは、引数で指定したディレクトリー内の古いバックアップを削除するプログラムで、8 つのルールに従って記述しています。

```rust
//! 日付をファイル名とするバックアップのうち、古いものを削除するプログラム。
//!
//! バックアップを保存しているディレクトリーを、`prune-backups <directory>` のように引数に指定して
//! 実行する。

use std::env;
use std::error::Error;
use std::fmt;
use std::fs;
use std::io;
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use std::str::FromStr;

/// 保持するバックアップの個数。
///
/// バックアップは 1 日に 1 つ作成されるため、1 週間前の状態まで復元できるよう、この値としている。
const RETAINED_BACKUPS: usize = 7;

/// バックアップとみなすファイルの拡張子。
///
/// バックアップを作成するプログラムが付ける拡張子に合わせている。
const BACKUP_EXTENSION: &str = "bak";

/// 引数が誤っている場合の終了コード。
///
/// 多くのコマンドが、引数の誤りを示す終了コードとして 2 を用いているため、それに合わせている。
const USAGE_ERROR_EXIT_CODE: u8 = 2;

/// バックアップのファイル名が示す日付。
///
/// `2026-01-31` のような `YYYY-MM-DD` の形式の文字列から、`str::parse` で生成する。年は 4 桁、
/// 月と日は 2 桁で記述されている必要があり、`2026-1-31` のように桁数が足りない場合や、前後に
/// 空白がある場合は受け付けない。比較の結果は、日付の前後関係と一致する。
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
struct BackupDate {
    // 導出した比較が日付の前後関係と一致するよう、フィールドは年、月、日の順に宣言する。
    /// 西暦の年。範囲は 1〜9999。
    year: u16,
    /// 月。範囲は 1〜12。
    month: u8,
    /// 日。範囲は 1 からその月の日数まで。
    day: u8,
}

/// バックアップのファイル名を、日付として解析できなかった理由。
#[derive(Debug)]
enum ParseBackupDateError {
    /// ファイル名が `YYYY-MM-DD` の形式ではない。
    InvalidFormat,
    /// 形式は正しいが、`0000-01-01` や `2026-02-30` のように存在しない日付を示している。
    NonexistentDate,
}

impl fmt::Display for ParseBackupDateError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::InvalidFormat => write!(formatter, "file name is not in YYYY-MM-DD format"),
            Self::NonexistentDate => write!(formatter, "file name is not an existing date"),
        }
    }
}

impl Error for ParseBackupDateError {}

impl FromStr for BackupDate {
    type Err = ParseBackupDateError;

    fn from_str(text: &str) -> Result<Self, Self::Err> {
        // 長さが 10 文字で、各文字が数字または区切りの `-` であることを確かめる。
        // 添字の 4 と 7 は、`YYYY-MM-DD` における 2 つの `-` の位置。
        let bytes = text.as_bytes();
        let is_valid_format = bytes.len() == 10
            && bytes.iter().enumerate().all(|(index, byte)| match index {
                4 | 7 => *byte == b'-',
                _ => byte.is_ascii_digit(),
            });
        if !is_valid_format {
            return Err(ParseBackupDateError::InvalidFormat);
        }

        // 年、月、日の部分を、`YYYY-MM-DD` における位置で切り出して数値に変換する。
        // 各部分が数字のみからなることは確認済みで、最大値の 9999 と 99 は u16 と u8 の範囲に
        // 収まるため、変換は失敗しない。
        let year = text[0..4].parse::<u16>().expect("year should be 4 digits");
        let month = text[5..7].parse::<u8>().expect("month should be 2 digits");
        let day = text[8..10].parse::<u8>().expect("day should be 2 digits");

        // 年が 0、月が 1〜12 の範囲外、日がその月の日数の範囲外のいずれかであれば、存在しない
        // 日付とする。`days_in_month` は月が範囲外の場合にパニックするため、月の判定を呼び出しより
        // 前に置いている。
        if year == 0 || !(1..=12).contains(&month) || day == 0 || day > days_in_month(year, month) {
            return Err(ParseBackupDateError::NonexistentDate);
        }

        Ok(Self { year, month, day })
    }
}

/// `year` 年 `month` 月の日数を返す。
///
/// # Panics
///
/// `month` が 1〜12 の範囲外の場合にパニックする。
fn days_in_month(year: u16, month: u8) -> u8 {
    match month {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 if is_leap_year(year) => 29,
        2 => 28,
        _ => panic!("month should be between 1 and 12, but was {month}"),
    }
}

/// `year` 年がうるう年であるかどうかを返す。
///
/// グレゴリオ暦が制定された 1582 年より前の年にも、グレゴリオ暦の規則を適用する。
fn is_leap_year(year: u16) -> bool {
    // 4 で割り切れる年をうるう年とし、そのうち 100 で割り切れて 400 で割り切れない年は除く。
    year.is_multiple_of(4) && (!year.is_multiple_of(100) || year.is_multiple_of(400))
}

/// ディレクトリー内で見つかったバックアップ。
struct Backup {
    /// ファイル名が示す日付。
    date: BackupDate,
    /// ファイルのパス。
    path: PathBuf,
}

/// `directory` 内のバックアップを、日付の古い順に並べて返す。
///
/// 通常のファイルのうち、拡張子が `bak` で、拡張子を除いたファイル名が `YYYY-MM-DD` の形式の
/// 日付であるものを、バックアップとみなす。シンボリックリンクと、サブディレクトリーの中のファイルは
/// 対象外とする。バックアップが 1 つもない場合は、空の `Vec` を返す。
///
/// 拡張子が `bak` であっても、ファイル名が日付でないファイルは結果に含めず、そのパスと理由を
/// 標準エラー出力に警告として出力する。
///
/// # Errors
///
/// `directory` と、その中の項目の情報を読み取れない場合にエラーを返す。
fn list_backups(directory: &Path) -> io::Result<Vec<Backup>> {
    // ディレクトリー内の項目を 1 つずつ調べ、バックアップのみを集める。
    let mut backups = Vec::new();
    for entry in fs::read_dir(directory)? {
        // 無関係なファイルを削除の対象にしないよう、通常のファイルのうち、拡張子が `bak` であるもの
        // 以外は無視する。
        let entry = entry?;
        let path = entry.path();
        let is_candidate = entry.file_type()?.is_file()
            && path
                .extension()
                .is_some_and(|extension| extension == BACKUP_EXTENSION);
        if !is_candidate {
            continue;
        }

        // 拡張子を除いたファイル名を取り出す。
        // ファイル名が UTF-8 でない場合は空文字列とし、日付の形式の誤りとして扱う。
        let stem = path
            .file_stem()
            .and_then(|stem| stem.to_str())
            .unwrap_or_default();
        // 1 つのファイル名の誤りで、ほかのバックアップの削除まで止めないよう、エラーとはせず
        // 警告にとどめる。
        match stem.parse::<BackupDate>() {
            Ok(date) => backups.push(Backup { date, path }),
            Err(error) => eprintln!("warning: skipped {}: {error}", path.display()),
        }
    }

    // 削除の対象を先頭から選べるよう、古い順に並べる。
    backups.sort_unstable_by_key(|backup| backup.date);
    Ok(backups)
}

/// `directory` 内の古いバックアップを削除し、日付の新しいものから `RETAINED_BACKUPS` 個のみを残す。
///
/// バックアップとみなすファイルの条件は、`list_backups` と同じ。新旧は、更新日時ではなく、
/// ファイル名が示す日付で比較する。バックアップが `RETAINED_BACKUPS` 個以下の場合は、何も
/// 削除しない。
///
/// ファイルを 1 つ削除するごとに、`removed <path>` を標準出力に 1 行出力する。別のプロセスが先に
/// 削除していたファイルは出力しない。
///
/// # Errors
///
/// `directory` を読み取れない場合と、ファイルを削除できない場合にエラーを返す。削除は古い順に行い、
/// 失敗した時点で中断する。それまでに削除したファイルは復元されない。
fn remove_old_backups(directory: &Path) -> io::Result<()> {
    // 古い順に並んだ一覧の先頭から、残す個数を超過した分を削除の対象とする。
    let backups = list_backups(directory)?;
    // バックアップが残す個数に満たない場合でも減算の結果が負にならないよう、0 を下限とする。
    let expired_count = backups.len().saturating_sub(RETAINED_BACKUPS);

    // 途中で失敗した場合でも新しいバックアップが残るよう、古い順に削除する。
    for backup in backups.iter().take(expired_count) {
        match fs::remove_file(&backup.path) {
            Ok(()) => println!("removed {}", backup.path.display()),
            // 別のプロセスが先に削除していた場合も、目的は達成されているため、エラーを無視する。
            Err(error) if error.kind() == io::ErrorKind::NotFound => {}
            Err(error) => return Err(error),
        }
    }

    Ok(())
}

/// 引数で指定したディレクトリー内の、古いバックアップを削除する。
///
/// 終了コードは、成功した場合は 0、引数がディレクトリーの 1 つのみでない場合は 2、ディレクトリーの
/// 読み取りやファイルの削除に失敗した場合は 1 とする。引数の誤りと失敗の内容は、標準エラー出力に
/// 出力する。
fn main() -> ExitCode {
    // プログラム名を除いた引数が、ディレクトリーの 1 つのみであることを確かめる。そうでない場合は、
    // 使い方を示して終了する。
    let arguments = env::args_os().skip(1).collect::<Vec<_>>();
    let [directory] = arguments.as_slice() else {
        eprintln!("usage: prune-backups <directory>");
        return ExitCode::from(USAGE_ERROR_EXIT_CODE);
    };
    let directory = Path::new(directory);

    // 失敗した場合は、どのディレクトリーで失敗したかを示して終了する。
    if let Err(error) = remove_old_backups(directory) {
        eprintln!(
            "error: failed to remove old backups in {}: {error}",
            directory.display()
        );
        return ExitCode::FAILURE;
    }

    ExitCode::SUCCESS
}
```
