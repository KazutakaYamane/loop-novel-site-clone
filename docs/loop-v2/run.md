# GitHub Issues を使う Symphony 型ループの操作手順

[OpenAI Symphony の仕様](https://github.com/openai/symphony/blob/main/SPEC.md)にある Issue の監視、割り当て、作業環境の分離、実行状態の照合を GitHub Issues 向けに実装した。公式の Linear 用サービスは使わない。Linux / WSL で動作する。エントリポイントは `scripts/loop_v2/loop.py`。Python 標準ライブラリで動く。従来の起動コマンドは変更しない。同じリポジトリで両方を同時に起動しない。

## モデルと使用枠

|役割|優先|Claude を使えないとき|
|---|---|---|
|計画、計画の批評、独立レビュー|Claude Opus 5.5 high|GPT-6.3 Astra high|
|通常の実装|GPT-6.3 Astra low|同じ|
|Claude 担当の実装|Claude Opus 5.5 medium|GPT-6.3 Astra low|

使用枠の判定、予約、CI 照合、マージは Python が担当する。Codex の model/list に gpt-6.3-astra low がない場合と利用枠を取得できない場合は停止する。account/rateLimits/read が返す Codex の primary と secondary の最大値で判定し、90%以上で全体を停止する。次回の起動時も再照会する。

Claude は Claude Code の statusLine から使用率を受け取る。既存の設定を書き換えずに利用する場合はリポジトリのルートで次のように対話 CLI を起動できる。

```bash
claude --settings "$(python3 -c 'import json,os,shlex; print(json.dumps({"statusLine":{"type":"command","command":shlex.join(["python3","-B",os.path.abspath("scripts/loop_v2/quota.py"),"statusline"])}}))')"
```

同じアカウントの5時間枠・週間枠の両方が直近5分以内に取得でき、全枠80%未満のときだけ Claude を選ぶ。Claude Code の実行中は rate_limit_event も監視する。アカウントを切り替えるときは新しい使用率が反映されるまで起動しない。キャッシュは ~/.local/state/novel-loop-v2/claude.json。入力本文や認証情報はキャッシュしない。

実行中は約30秒ごとに再判定する。上限検出時は実行中の CLI プロセス群を終了し、途中の作業を残して停止する。進行中のリクエストや通知の遅延による超過はあり得る。Claude の中断で消費額が不明なら残予算を使い切った扱いにする。途中の変更を確認して再開する。通常の割り当て時に Claude が上限なら Codex に回す。

## 操作

```bash
python3 -B scripts/loop_v2/loop.py doctor
python3 -B scripts/loop_v2/loop.py status
python3 -B scripts/loop_v2/loop.py audit
```

doctor はモデル、Codex 利用枠、Claude の利用可否、AC 数、参照画像台帳を確認する。status はローカル SQLite の状態を表示する。どちらも Issue や PR を変更しない。

以下は運用を切り替えるときに使う。専用のクリーンな main、HTTPS の origin、Docker Compose、GitHub App の鍵、認証済み CLI が必要。鍵は従来と同じ隣接ディレクトリの app-key.pem または LOOP_APP_KEY_FILE で指定する。旧オーケストレーターは起動しない。ADR 0018 と AGENTS.md に従い App 認証、gh ラッパー、guard-hook、Codex の hook 信頼確認、必須ジョブ一覧、並列数の上限を既存の保護領域から使う。

### キューを用意する

- 新規計画は `python3 -B scripts/loop_v2/loop.py plan` で正式要件の残りを分割し、検証・批評する。`python3 -B scripts/loop_v2/loop.py issue` で GitHub に発行し、内容を照合して ready にする。既存の未完了計画と重複して発行しない。
- GitHub 上に計画済みの Issue がある場合、`python3 -B scripts/loop_v2/loop.py promote` で正式 AC の網羅・重複、依存関係、パス競合、両幅の参照を検査し、独立批評を通した loop:planned を loop:ready にする。既存テンプレートの6見出しを維持し、Notes に `{"ui":true,"refs":["reading-preview"]}` のような JSON を置く。画面を変更しない場合は `{"ui":false,"refs":[]}`。従来の自由記述だけの Notes は変換が必要。批評と昇格は監視開始前に行う。
- 既に ready の Issue は、この制御器で発行した履歴がなくても対象になる。オーナーか指定の GitHub App が作成したものに限る。ラベルだけで対象外の機能や閉じた AC を有効にしない。未調査の候補は ready にしない。

### 実行と停止

|コマンド（先頭に `python3 -B scripts/loop_v2/loop.py`）|動作|
|---|---|
|`queue`|GitHub を読み取り、対象と保留理由を表示。予約、モデル起動、Issue 更新なし|
|`step`|1件の1段階だけ進める。段階に応じて push・マージも行う|
|`run`|作業可能な Issue を順次処理し、CI 待ちもなくなれば終了|
|`watch`|空の間もポーリングし、新しい ready を検出。終了は Ctrl+C または SIGTERM|
|`status`|SQLite の段階、試行回数、コミットを表示。監視中にも利用可|

通常の実装は Codex。新規予約時の `--worker mixed` で交互に割り当て、`--worker claude` で Claude を優先する。途中再開時は保存された優先設定を使い、各 CLI 起動時に使用枠を判定する。実装、独立レビュー、比較、push、PR、CI、マージの順で進める。外部操作の結果が不明な場合は再送せず状態を保持して停止する。

### 並列処理と復旧

[WORKFLOW.md](../../WORKFLOW.md) の先頭は JSON 形式の設定で、本文はすべての担当に渡す指示。初期値は30秒間隔、同時作業2件、CI 待ちが4件に達したら新規受付を抑制する。進行中の実装が CI に入るため待ち件数は一時的に4を超えることがある。既存設定の PARALLELISM が同時作業の上限。

1. 初回は全 Issue、その後は更新時刻の差分を読む。作業途中の Issue を優先し、新規は priority:urgent、high、normal、low の各 priority ラベル、ラベルなしの順。同順位では作成時刻の古い順。依存先の未完了、変更予定パスの競合、Compose のポート区画の衝突は待機する。
2. 各段階は個別のプロセスで実行する。GitHub App のトークンキャッシュ、作業ディレクトリ、Compose、環境変数を分ける。監視時に閉鎖や予約取り消しを検出した場合は対象の処理を中断する。変更済みの作業ツリーは残す。
3. CI 照会とマージには別の直列枠を使い、待ち時間に次の実装を進める。先行 PR によって main が変わると後続ブランチに取り込み、再レビュー、比較、push、CI をやり直す。自動統合できない競合は loop:replan として保留する。
4. 一つの専用チェックアウトで一つの制御器を動かす。複数ホスト間の分散ロックはない。watch 中に plan、promote、queue 等を実行する場合は先に停止する。GitHub 取得の連続失敗、モデル枠の異常、手順・参照の変更、ワーカー異常時は全体を止める。起動時に版が異なる途中ジョブはそのまま再開できない。作業中の版を復元するか、作業内容を確認して再計画する。

## 本家との差分を同じ Issue で修正する

`audit` は起動中の専用 Compose を使う。GitHub やモデルを呼ばず、[計測定義](../../scripts/loop_v2/targets.json)にある14画面を PC 1280×800 とスマホ 412×915 で撮影する。既存のシードと新たに作るローカルのデモユーザーを使い、本家にアクセスしない。結果は表示されたディレクトリの report.json と画像に保存する。差分または取得エラーがあれば終了コードは1。これは機能レビューを含まない。plan で未割当の正式 AC がない場合も既存画面を計測する。

1. plan は対象 AC、操作と画面状態、参照画像、対象外の根拠を同じ計画に含める。正式 AC ごとの必須参照と両幅の画像を確認する。参照台帳の notation-help は資料であり、記法表示の比較には reading-preview を使う。PC のみの追加画像は機能の調査に使い、両幅の計測に流用しない。
2. 実装とレビューには参照画像・数値を渡す。コードレビューで確定したコミットを compare に渡し、独立した Playwright プロセスが Issue の各対象画面を計測する。要素の寸法・位置は±2 CSS px、文字サイズと行高は±0.5px、色・太さ・配置方式は一致を求める。本文は左右の余白と枠を除いた行幅で比べる。
3. 数値が一致したら、対象 AC のタグがある既存・新規の E2E をローカルで実行する。ブラウザで扱えない項目はタグ付き試験と理由を PR に記録し、既存 CI で検証する。
4. 別セッションの比較担当が機能、状態遷移、拒否時の挙動、全画像ペアの構成・文字組・操作の位置を確認する。すべての AC と画面・幅ごとの根拠を要求する。画像は本家のマスクやクローン固有の別名などがあるため、全画面のピクセル一致を合否に使わない。
5. 差分は同じ Issue の実装へ戻し、レビューと比較をやり直す。修正後のツリーが同じ場合や3回の比較で差異が残る場合は停止して報告する。未確認や要件衝突は人間の判断に回し、分割不備は再計画に戻す。
6. 比較記録にはレビュー済み SHA、参照版、ローカル画像のハッシュを含める。照合できない場合は push・マージを止める。計画時点で比較の版が記録されていない旧ジョブは自動で引き継がない。PR に操作と両幅の比較結果を記載する。

[初回の計測結果と未対応機能](gaps.md)を参照。閉じた AC を自動で再発行しない。判定対象外の UI を追加する際は、対象画面と両幅の参照、メモ、ローカルの到達手順、計測定義を揃える。

## 現時点の範囲

旧ジョブの自動移行、再分割の自動発行、作業環境の自動削除は未実装。loop:replan は分割理由を残して保留する。未採取画面の自動取得は行わない。新しい参照の採取には [本家参照規則](../kakuyomu-reference.md) が適用される。
