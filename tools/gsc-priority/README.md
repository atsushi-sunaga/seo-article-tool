# Search Console 記事改善優先順位ツール

Search Consoleの**ページ別CSV**を読み込み、「次に確認する記事」と数値の根拠を出すローカルツールです。APIキー、Googleログイン、外部ライブラリ、クラウドへのアップロードは不要です。

この記事を直せば何件増えるか、順位が上がるかは予測しません。確認候補の整理を手伝い、検索意図・記事の内容・検索結果の判断は担当者に残します。

![PCでの実行画面。架空サンプル](docs/desktop.png)

## 1. インストールと起動

必要環境: **Python 3.10以上**、Chrome / Edge / Firefox等の現行ブラウザ。追加依存はなく、`pip install` は不要です。Windowsでは `python3` を `py` に読み替えてください。検証したOS・Python・ブラウザは [動作確認記録](docs/VALIDATION.md) を参照してください。

配布ZIPを展開し、`gsc-priority` フォルダで以下を実行します。GitHubで取得する場合は `tools/gsc-priority` へ移動してください。

```sh
python3 --version
python3 web.py
```

ブラウザで **http://127.0.0.1:8820/** を開きます。停止はターミナルで `Ctrl+C`。ポートが使用中なら `python3 web.py --port 8821` として、8821を開いてください。

1. 「架空サンプルで試す」を押す。
2. 当期14日・前期28日・同じ集計条件が選択される。
3. 「改善候補を表示」を押す。
4. 改善候補3 URL、経過観察1 URL、判定不能3 URLが表示される。
5. 「結果CSVを保存」で、数値・判定理由・比較注記をダウンロードする。

入力CSVはこの端末のPythonプロセスのメモリ内で処理します。ファイルへの自動保存、アクセスログ、外部通信はありません。保存ボタンを押した結果CSVは利用者のダウンロード先に残ります。画面を閉じるとブラウザ側の入力・結果は失われます。サーバーは127.0.0.1だけで待ち受けます。共有サーバーやインターネットへ公開しないでください。

## 2. 実データを用意する

Search Console → 検索パフォーマンス（検索結果）→ 期間・検索タイプ等を設定 → **ページ** → エクスポート。出力の中からページ単位のCSVを選びます。クエリ、国、日付のCSVは対象外です。

比較する場合は同じプロパティ・検索タイプ・国・デバイス・フィルタで、当期と前期を**別々のCSV**として出力します。一つのCSVに両期間の列がある比較形式は未対応です。画面では同一条件を確認するチェックと両期間の日数を入力します。欠けた場合は当期の候補のみを表示します。

入力例（[samples/current.csv](samples/current.csv) は架空データ）:

```csv
Top pages,Clicks,Impressions,CTR,Position
https://sample.example/seo-guide,10,1000,1%,8
```

| 項目 | 対応する見出し例 | 単位・条件 |
|---|---|---|
| URL | Top pages / URL / 上位のページ / ページ | http(s)の絶対URL。同じURLは1行 |
| クリック数 | Clicks / クリック数 | 0以上の整数 |
| 表示回数 | Impressions / 表示回数 | 0以上の整数。0の場合は判定不能 |
| CTR | CTR / クリック率 | `1%` または比率 `0.01`。%なしの`1`を1%とするには画面で百分率を指定 |
| 平均掲載順位 | Position / Average position / 掲載順位 / 平均掲載順位 | 1以上。小さい値が上位 |

UTF-8（BOM可）またはCP932、CSVのカンマ区切りに対応。桁区切り数値は `"1,000"` のように引用します。各ファイル5 MiB・10000データ行までです。通常のSearch Console画面の表の出力上限は1000行で、ツールの上限とは別です。

## 3. 出力の読み方

| 判定 | 意味 |
|---|---|
| 改善候補 | 以下のCTR・順位・減少の見直し条件のいずれかに該当 |
| 経過観察 | 今回の条件には非該当。改善不要とは断定しない |
| 判定不能 | 欠損・不正値・URL重複・最低表示回数未満・当期未収録など |

同梱サンプルの先頭候補 `seo-guide` は当期10クリック/1000表示/CTR 1%/平均順位8、前期40クリック/2000表示/CTR 2%/平均順位5です。当期14日、前期28日なので次のように出力します。

| 出力 | 値 | 計算 |
|---|---|---|
| クリック数差 | -30 | 10 - 40（期間の生の合計差） |
| 日次クリック変化 | -50% | ((10/14)/(40/28)-1) × 100 |
| CTR差 | -1pp | (0.01 - 0.02) × 100 |
| 順位変化 | +3 | 8 - 5。正の値は平均掲載順位が悪化 |
| 独自スコア | 90 / 100 | 露出30 + CTR30 + 順位15 + 減少15 |

前期クリック0では変化率を計算しません。前期だけに存在するURLは「当期にない」と表示し、0クリックと仮定しません。比較をしない場合の `seo-guide` のスコアは75です。全出力例は [CSV](samples/output.csv) / [JSON](samples/expected.json) にあります。

### 独自スコア（効果予測ではありません）

```
露出点      = min(40, 10 × log10(当期表示回数))
CTR確認点   = 平均掲載順位 <= 10 かつ CTR < 設定基準 のとき30、それ以外0
順位確認点  = 4 <= 平均掲載順位 <= 20 のとき15、それ以外0
減少確認点  = 比較可能で、日次クリック数が20%以上減少したとき15、それ以外0
スコア      = 4項目の合計（小数第2位まで、最大100）
```

既定の最低表示回数100・CTR基準2%・順位範囲・20%減少・加点は、**本ツール独自の仮の運用ルール**です。Googleの推奨値、業界平均、統計的有意性ではありません。指名/非指名、検索意図、SERPの表示によりCTRは変わるため、対象を分けて基準を調整してください。平均順位は固定順位ではありません。

候補が出たら Search Consoleでそのページを指定し、クエリ・デバイス等に分け、タイトルと検索意図のずれ、情報の古さ、回答不足、内部リンクを確認します。数値だけで原因を決めたり、全候補の記事を一律に書き換えたりしないでください。

## 4. CLIで再現する

```sh
python3 gsc_priority.py samples/current.csv --previous samples/previous.csv --current-days 14 --previous-days 28 --same-scope --output result.csv
python3 gsc_priority.py samples/current.csv --previous samples/previous.csv --current-days 14 --previous-days 28 --same-scope --format json --output result.json
python3 -m unittest discover -s tests
```

JSONの結果は `samples/expected.json` と一致します。CSVはUTF-8（BOMなし）・LFです。Excelで文字化けする場合は「データ → テキストまたはCSVから」でUTF-8を指定して読み込みます。先頭が `= + - @` 等の文字列は数式実行を防ぐため引用符を追加します。実行時の出力先とサンプル入力を同じパスにしないでください。

条件の変更例: `--min-impressions 300 --ctr-threshold 0.015 --ctr-unit percent`。CTR基準はCLIでは比率、画面では%です。両CSVで%なしCTRの単位は同じ設定を使います。

## 5. 制限と一次資料

- ページCSV内の確認順だけを扱います。クエリ別分析、API取得、記事の自動修正、GSCのプロパティ権限確認は行いません。
- 画面からの表の出力は最大1000行。集計合計とページ表の合計は条件や集約方法により一致しない場合があります。未収録URLを検索流入消失や削除と判断できません。
- `~`、`-`、空欄、非数、不正値は判定不能にします。ただしSearch Console側で欠損が0として書き出された場合、CSVから元の欠損状態は復元できません。
- CTRはクリック数÷表示回数との整合を検査します。許容差は比率で0.0001です。丸めが粗い独自加工CSVでは判定不能になることがあります。
- 認証・顧客情報を必要としませんが、実サイトのURL自体に機密が含まれる場合は取り扱いに注意してください。URLへのクロールや通信はしません。

2026-12-11に照合したGoogle公式資料:

- [検索パフォーマンスの指標と集計](https://support.google.com/webmasters/answer/7576553?hl=ja)
- [検索パフォーマンスのフィルタと比較](https://support.google.com/webmasters/answer/17011165?hl=ja)
- [Search Consoleからのデータのエクスポート](https://support.google.com/webmasters/answer/12919797?hl=ja)

## 6. 法人向けSEO・オウンドメディア支援

候補の整理後に、検索意図の調査、記事改修の設計、制作・編集体制の整備が必要な場合は、[株式会社unravelの法人向け支援](https://unravelling-the-world.co.jp/?utm_source=github&utm_medium=repository&utm_campaign=gsc_priority&utm_content=readme)をご確認ください。問い合わせ時に「Search Console優先順位ツール」と対象業務をお知らせいただくと、相談内容を整理できます。

WordPress運用やAI記事制作の効率化が主な課題の場合は、[WP Manager](https://lp.wp-manager.app/?utm_source=github&utm_medium=repository&utm_campaign=gsc_priority&utm_content=readme_wp) / [デモ](https://demo.wp-manager.app/?utm_source=github&utm_medium=repository&utm_campaign=gsc_priority&utm_content=readme_demo)をご確認ください。

リンクには流入経路を識別するUTMを付けています。このツール自体にはアクセス解析タグ・利用者の追跡処理を入れていません。問い合わせ完了・商談への関連付けは、送信先サイトと受付台帳で別途行います。

## 7. ライセンスと依存関係

新規作成コードは [MIT License](LICENSE) を配布案としています。一般公開前に権利者が最終確認します。第三者のリポジトリのコードは複製していません。実行時・単体テストの依存はPython標準ライブラリのみです。画面検証だけ開発環境のPlaywright/Chromiumを使用しました（利用者のインストールは不要）。同梱の画面画像・CSVは架空サンプルを使った本ツールの実行結果であり、顧客実績ではありません。

この版は非公開の配布準備版です。一般公開URLは公開・確認後に追記し、X投稿の配布リンクにも反映します。
