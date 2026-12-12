# 機能台帳

2026-12-12 の登録時点。範囲は[要件書](../requirements.md)、[本家の画面資料](../kakuyomu-reference/features.md)、[差分](gaps.md)から確認できたもの。未訪問の画面や保存後の挙動を含む本家全体の網羅性は未確認。現在の進捗は各 Issue を参照。

## 正式な受け入れ条件

|機能|条件数|状態|GitHub|
|---|---:|---|---|
|F1 ログアウトとログイン状態|6|完了済み|[#121](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/121) [#122](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/122)|
|F2 デモログイン|8|完了済み|[#121](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/121) [#122](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/122) [#124](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/124) [#132](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/132)|
|F3 作品の作成・編集|5|完了済み|[#123](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/123) [#126](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/126)|
|F4 話の下書き・公開|9|完了済み|[#124](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/124) [#125](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/125) [#126](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/126) [#134](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/134)|
|F5 ルビ・傍点の記法|17|完了済み|[#127](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/127) [#128](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/128) [#129](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/129)|
|F6 作品ページ・話ページ|5|完了済み|[#125](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/125)|
|F7 トップページ|3|完了済み|[#119](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/119) [#126](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/126)|
|F8 シードデータ|6|完了済み|[#130](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/130)|
|F9 日次リセット|4|完了済み|[#131](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/131)|
|F10 既存画面と参照の差分（M3）|2|計画検証待ち|[#161](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/161) [#162](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/162)|

## 調査・仕様確認待ち

B 番号は追跡用。各 Issue に操作案・確認点・依存候補を記載した。既存実装と重なる部分は差分を確認してから実装範囲を決める。M は着手順の目安で、依存先を優先する。B01 はトップ導線の既存テスト、B20 は話順の要件との調整が必要。

|候補|機能|資料の見出し・関連画面|要確認|依存候補|GitHub|
|---|---|---|---|---|---|
|M3 B01|共通ナビとホーム|ホーム|AC-F7-3 と e2e/tests/layout.spec.ts の変更承認、ヘッダーとフッターのリンク先|B03、B14|[#192](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/192)|
|M3 B02|ジャンル・タグと新着|作品探し|タグ一覧、ジャンル別新着の空状態|なし|[#163](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/163)|
|M3 B03|作品探しの入口|作品探し|短編から大長編までの境界値|B02、B04|[#178](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/178)|
|M3 B04|キーワード検索と結果|検索|一致対象、並び順、ページ送り|なし|[#164](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/164)|
|M3 B05|詳細検索|検索|境界値、除外条件の優先順|B04、B12、B29|[#182](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/182)|
|M3 B06|検索履歴|作品探し|記録の契機、削除、ゲストの扱い|B04|[#179](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/179)|
|M3 B07|作品詳細と読書画面|作品トップ|公開話固有の操作。投稿本文を取得しない|なし|[#167](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/167)|
|M3 B08|読書表示設定|プレビュー|実在する設定項目、保存範囲、端末差|B07|[#183](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/183)|
|M4 B09|小説フォローと本棚|マイページの小説|分類遷移とラベル編集|なし|[#168](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/168)|
|M4 B10|しおりと閲覧履歴|閲覧履歴|既読化、履歴消去、しおりの単位|B07|[#184](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/184)|
|M4 B11|応援と応援コメント|マイページの小説|取消・削除・作者返信の可否|なし|[#169](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/169)|
|M4 B12|星評価とおすすめレビュー|マイページの小説|星の範囲、取消・編集、自己評価の扱い|なし|[#165](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/165)|
|M4 B13|読書データ|読書データ|再読時の集計と期間|B10、B11|[#193](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/193)|
|M4 B14|ランキング|ランキング|集計窓、同点順、非公開除外。非公開の算出式は再現と称さない|B12|[#180](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/180)|
|M4 B15|作者ページとユーザーフォロー|フォローと通知|作者枠とフォロー一覧、メールは除外|なし|[#170](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/170)|
|M4 B16|新着レビューと注目作品|作品探し|注目枠の有無と選定条件|B12|[#181](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/181)|
|M5 B17|作者ダッシュボード|作者ダッシュボード|既存ワークスペースとの差分|なし|[#171](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/171)|
|M5 B18|執筆画面と編集履歴|執筆|履歴の境界、モバイル操作|なし|[#172](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/172)|
|M5 B19|記法パネルと下書きプレビュー|プレビュー|ヘルプとプレビューの開閉|B18|[#189](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/189)|
|M5 B20|章立てと話順|章とエピソード|AC-F4-8 の初期順との整合、章の階層|なし|[#173](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/173)|
|M5 B21|公開後の編集と取り下げ|執筆|最終話の取り下げとキャッシュ|なし|[#174](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/174)|
|M5 B22|作品・話の削除|小説の設定|関連データ、復元可否、削除後の導線|B21|[#190](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/190)|
|M5 B23|予約公開と更新予定|小説の設定|時刻の単位、更新予定表示、4時リセットとの競合|B21|[#191](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/191)|
|M5 B24|作品作成と追加設定|小説の設定|二次創作の対象範囲、作成時の選択肢|なし|[#175](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/175)|
|M5 B25|読者からの反応と作者返信|作者ダッシュボード|返信範囲、既読化、反応の分類|B11、B12、B17|[#187](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/187)|
|M5 B26|アクセス解析|作者ダッシュボード|計測単位、自己閲覧、日別集計|B17|[#188](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/188)|
|M5 B27|コレクション|コレクション|収録対象、並び順と解除|B15|[#185](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/185)|
|M5 B28|近況ノートと交流|近況ノート|コメント・返信・反応と削除|B15|[#186](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/186)|
|M5 B32|アプリ内通知|フォローと通知|ベル、未読数、既読契機、運営告知の区別。メール・外部配信は除外|B09、B15、B25、B28|[#194](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/194)|
|M6 B29|コンテスト一覧と詳細|イベント情報|応募者情報、審査は除外。無料の作品紐付け範囲|なし|[#166](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/166)|
|M6 B30|自主企画|イベント情報|参加・離脱とユーザー主催の範囲、運営管理は除外|なし|[#176](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/176)|
|M6 B31|特集と公式連載|作品探し|掲載期間と一覧の区別|なし|[#177](https://github.com/KazutakaYamane/loop-novel-site-clone/issues/177)|

## 対象外

課金・収益、運営管理、実アカウントの登録や連絡先設定、外部通知、本番運用は要件書8章に従う。自由入力の保存、作者自身の作品管理、サイト内の通知は調査対象に含める。
