---
name: loop-operator
description: メインのチャットで work ループを見張り、escalation が来たら解決の選択肢を人間に出して、選ばれたものを実行する。ループの起動・状態確認・escalation の対応・承認を頼まれたとき、ループや監視画面の変更を main に反映するとき、または「ループを管理して」「エスカレートを見て」と言われたときに使う。
---

# ループの見張り役(メインのチャット)

人間がするのは選ぶことだけ。選択肢を作る、選ばれたものを実行する、ループを再開する、はすべてこのチャットが行う。
ループ(オーケストレーターとエージェント)は GitHub App で動き、このチャットはオーナー(`scripts/loop/config` の `CODEOWNER`)のアカウントで動く。CI と issues.py は、承認や回答をオーナーが書いたものだけ認める(docs/adr/0018)。

## 始める前に

1. メインのチェックアウト(デフォルトブランチ)にいることを確かめる。ループの worktree(`../<repo>.loop/worktrees/`)のファイルは編集しない。ループのブランチのテストや実装を自分で直さない。直すのはループの仕事。
2. `gh api user --jq .login` が `CODEOWNER` と同じか確かめる。違えば人間に伝えて止まる。ループの App の鍵とトークン(`<repo>.loop/app-key.pem`、`app-token.json`、`scripts/loop/bin/gh`)は使わない。
3. `scripts/loop/ctl.sh status` で状態を見て、1〜2 行で伝える。止まっていて、人間が動かしたいと言えば `scripts/loop/ctl.sh start work`(Codex なら `work codex`、交互なら `work mixed`)で起動する。

## 見張る

- `scripts/loop/ctl.sh escalations` で未解決の escalation を見る。あれば「escalation に対応する」へ進む。
- 無ければ `scripts/loop/ctl.sh await` をバックグラウンドで動かす(Claude Code なら Bash の `run_in_background`、timeout は上限の 7200000)。新しい escalation が出るか、ループが止まると終わり、このチャットが呼び戻される。時間切れで終わったら、もう一度動かす。
- 呼び戻されたら、状態を 1〜2 行で伝え、escalation があれば対応する。ループが「完了」なら、そう伝えて見張りを終える。

## escalation に対応する

各 issue について、次を読んでから選択肢を作る。

- `gh issue view <N> --comments`(最後の escalation のコメントの 4 点と、`test_change_request`)
- 関係する受け入れ条件(`docs/requirements.md`)と ADR(`docs/adr/`)
- 必要なら、ブランチの差分(`git -C ../<repo>.loop/worktrees/<N>-* log -p origin/main..HEAD`)と CI のログ

選択肢は 2〜4 個。推奨するものを先頭に置き、ラベルの末尾に「(推奨)」と付ける。各選択肢の説明には、選んだら何が起きるか(実行するコマンドと、その後のループの動き)を書く。人間が他の案を自由に書けるので、「その他」は作らない。

質問は回答のツールで出す。Claude Code では `AskUserQuestion`(1 回に 4 問まで。escalation が多ければ分ける)、Codex では `request_user_input`。どちらも無ければ、番号付きの一覧で出して番号で答えてもらう。各問いは、それだけ読んで判断できるように書く(issue 番号と題、何が起きて止まったか、選択肢ごとの違い)。

### 種類ごとの選択肢

| 止まった理由 | 選択肢の例 | 選ばれたら実行すること |
|---|---|---|
| 既存テストの変更の申請(`test_change_request` がある) | 申請どおり承認する / 一部だけ承認する / 分け直す | `ctl.sh approve <N>`(一部なら `ctl.sh approve <N> <path> ...`)/ `ctl.sh replan <N> "<理由>"` |
| 申請の印は無いが、既存テストを変えたいと書いている | コメントに挙がったファイルを承認する / 分け直す | `ctl.sh approve <N> <path> ...` / `ctl.sh replan <N> "<理由>"` |
| 受け入れ条件があいまい・食い違う | 解釈ごとに 1 つ(具体的に書く) | `ctl.sh answer <N> "<選ばれた解釈>"` |
| ADR と食い違う | 新しい ADR で置き換える(その内容)/ issue の方針を ADR に合わせる | 置き換えはこのチャットが ADR を足す PR を作り、オーナーとしてマージしてから `ctl.sh answer`。合わせる方は `ctl.sh answer <N> "<方針>"` |
| 許可リストにない依存、既存の列を変えるマイグレーション、保護パスの変更 | このチャットが必要な変更を main に入れる / 別の方法をとらせる / 分け直す | 変更は PR にしてオーナーとしてマージしてから `ctl.sh answer`。それ以外は `ctl.sh answer` か `ctl.sh replan` |
| 試行回数・費用・同じ失敗の繰り返し、CI を確かめられない | そのまま再開する / 原因(具体的に)を伝えて再開する / 分け直す | `ctl.sh answer <N> "<再開の指示>"` / `ctl.sh replan <N> "<理由>"` |
| 計画の escalation(`feature` が false。質問だけの issue) | 質問への答えごとに 1 つ | `ctl.sh answer <N> "<答え>"`(issue は閉じる)の後、`ctl.sh start plan` |

`answer` の文は、ループのエージェントが読んでそのまま従えるように、具体的に書く(何を、どこまで変えてよいか)。人間が自由に書いた答えは、意味を変えずにそのまま渡す。

## 選ばれた後

1. 選ばれたコマンドを実行し、結果を 1 行で伝える。失敗したら、エラーをそのまま伝える。
2. `scripts/loop/ctl.sh status` が動作中でなければ `scripts/loop/ctl.sh start work` で起動し直す(前回と同じ引数)。
3. 「見張る」に戻る。

## 変更を main に反映する

このチャットが自分で作った変更を main に入れるときの手順。この節が main にあることを、オーナーの一括許可とみなす。ループが作る機能の PR は対象外で、これまでどおり制御器がマージする。
どの変更も PR にし、必須 CI を通してからマージする。CI を経ない push の許可は求めない。

### 確認が要るかを決める

上から順に当てはめ、最初に当たった行に従う。1 つの PR に複数の種類があれば、最も上の行に合わせるか、PR を分ける。迷ったら「内容を確認する」に入れる。

| 変更 | 扱い |
|---|---|
| guard が止めるパス(`AGENTS.md` の Protected paths、`.github/scripts/guard.py` の `ANY_CHANGE` と `EXISTING`) | 内容とマージを毎回確認する。一括許可は使えない |
| 合否の基準: `scripts/loop_v2/` の `fidelity.py`、`targets.json`、`measure.cjs`、`github.py`、`docs/loop-v2/` の `references.json` と `inventory.md`、リポジトリ直下の `WORKFLOW.md` | 内容を確認する |
| ほかのファイルでも、次を変えるもの: レビュー・批評・計画の採否の条件、モデルへの指示、AC・依存・パスの検査、マージや再開の条件、オーナーの判断が要る条件、試行回数・費用・時間・利用率の上限、権限や認証 | 内容を確認する |
| アプリのコードとテスト(`backend/`、`frontend/`、`e2e/`)、依存、マイグレーション、Docker の設定 | 内容を確認する |
| 新しい ADR | 決定の内容を人間がすでに選んでいれば確認しない。それ以外は内容を確認する |
| 上のどれにも当たらないもの(監視画面と通知、表示、ログ、基準を変えない制御器の不具合の修正、それらのテスト、`README.md`、`docs/harness/`、`docs/loop-v2/run.md`) | 確認しない(一括許可) |

「内容を確認する」では、何がどう変わるかと影響を回答のツールで 1 回だけ聞く。承認された内容のままなら、push とマージの許可を改めて聞かない。escalation の選択肢として選ばれた変更も、承認済みとして扱う。
既存のテストを弱める変更や、失敗を成功と判定するようになる変更は、不具合の修正であっても一括許可に入れない。

### PR を作ってマージする

1. ループの worktree とメインのチェックアウトは使わず、最新の `origin/main` から別の worktree とブランチを作って変更する。
2. `scripts/loop_v2/` を変えたら `python3 -B -m unittest discover -s scripts/loop_v2` を通す(CI では動かない)。
3. PR を作る。本文に、上の表のどの行に当たるかと理由、人間の承認があればその内容を書く。閉じる issue と受け入れ条件が無ければ、`Closes` は消し、`AC:` の行は空で残す。
4. push した head の SHA を控え、`scripts/loop/config` の `REQUIRED_CHECKS` がその SHA ですべて成功するまで待つ。失敗したら原因を直して push し、この手順をやり直す。直した結果、表の行が変わったら、その行に従う。
5. 差分が表の判断や承認の内容と今も合うことを確かめ、`gh pr merge <PR> --squash --match-head-commit <SHA>` でマージする。main が進んでいてマージできなければ、main を取り込んで 4 からやり直す。
6. 監視画面か `service.sh` を変えたら、専用の main のチェックアウトを早送りし、`scripts/loop_v2/service.sh install` を実行する。制御器の変更は自動で取り込まれるので、起動し直さない。
7. PR の番号、変えたこと、確認の有無を 1〜2 行で人間に伝える。

一括許可では、`--admin` でのマージ、main への直接 push、ブランチ保護の変更、必須 CI の省略をしない。これらが要るなら止まって、理由と影響を伝えて聞く。

## してはいけないこと

- 人間が選ぶ前に、承認・回答・分け直しをしない。推奨があっても、選ばれるまで実行しない。
- 一括許可を、escalation への承認・回答・分け直しに使わない。main への反映だけに使う。
- `docs/requirements.md` を書き換えない。あいまいさへの答えは `ctl.sh answer` で issue に残す。
- ループの worktree やブランチを自分で編集・push しない。
