# 新ループの操作手順

エントリポイントは `scripts/loop_v2/loop.py`。Python 標準ライブラリで動く。従来の起動コマンドは変更しない。同じリポジトリで両方を同時に起動しない。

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

以下は運用を切り替えるときに使う。専用のクリーンな main、HTTPS の origin、Docker Compose、GitHub App の鍵、認証済み CLI が必要。鍵は従来と同じ隣接ディレクトリの app-key.pem または LOOP_APP_KEY_FILE で指定する。旧オーケストレーターは起動しない。ADR 0018 と AGENTS.md に従い App 認証、gh ラッパー、guard-hook、Codex の hook 信頼確認、必須ジョブ一覧だけを既存の保護領域から使う。

```bash
python3 -B scripts/loop_v2/loop.py plan
python3 -B scripts/loop_v2/loop.py issue
python3 -B scripts/loop_v2/loop.py run
```

1. plan は完了した Issue の AC を正式要件から引き、残りを分割・検証・批評する。未完了の旧 Issue がある場合は重複を避けて止まる。次期候補だけでは発行しない。
2. issue は採用済み計画を GitHub に発行し、内容を照合して ready にする。ここから外部書き込みが発生する。
3. run はこの制御器で発行した計画を依存順に処理する。通常は Codex で実装する。実装を交互に割り当てるには run --worker mixed、Claude 優先には run --worker claude を使う。step は1段階だけ進める。段階によって push やマージも行う。
4. 各 Issue は専用 worktree を使用する。レビュー済み SHA と必須ジョブを照合し、PR 本文に CI・画面成果物を反映する。マージ直前に実行統計をコメントし、metrics の更新は既存 CI に委ねる。再開には同じコマンドを使う。結果不明の PR 作成やマージは再送しない。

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

同一チェックアウトの排他ロックで1件ずつ処理する。並列の予約管理、旧 Issue の移行、再分割の自動発行、作業環境の自動削除は未実装。loop:replan は分割理由を残して保留する。未採取画面の自動取得は行わない。新しい参照の採取には [本家参照規則](../kakuyomu-reference.md) が適用される。
