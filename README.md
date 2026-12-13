# loop-novel-site-clone

小説投稿サイト「カクヨム」の非公式クローンを、人間がコードを読まずに Claude Code のループだけで作るリポジトリ。人間がレビューする `novel-site-clone` と同じ要件書(`docs/requirements.md`)から作り、速さ・費用・不具合の数を比べる。ループのしくみは [docs/harness/README.md](docs/harness/README.md)、エージェントの規則は [AGENTS.md](AGENTS.md)、設計判断は [docs/adr/](docs/adr/README.md) にある。

[機能台帳と GitHub Issue](docs/loop-v2/inventory.md)に既存機能と今後の計画をまとめている。

| 場所 | 中身 |
|---|---|
| `backend/` | Laravel 13(PHP 8.5)の API |
| `frontend/` | Next.js 16 の画面 |
| `e2e/` | Playwright の E2E テストと見た目の比較 |
| `compose.yaml`、`docker/` | 開発用の Docker Compose(MySQL、Redis、Nginx など) |
| `scripts/worktree-setup.sh`、`scripts/worktree-teardown.sh` | worktree ごとの環境の用意と片付け |
| `.github/` | CI、CODEOWNERS、PR の書式 |

本番環境は無い。すべてローカルの Docker Compose で動かす。

## 準備

必要なもの: Docker(Compose v2)、git、bash、curl。PHP と Node はホストに要らない(コンテナの中で動く)。

```bash
scripts/worktree-setup.sh
```

このスクリプトは次のことをする。何度実行してもよい(詳しくは [docs/adr/0001](docs/adr/0001-worktree-isolation.md))。

1. `.env` を `.env.example` から作る。Compose のプロジェクト名(`loop-<ブランチ名>`)と、すべてのポート(20000〜32599)をこの worktree 専用にする
2. `backend/.env` を作り、`APP_KEY` を生成する
3. イメージを作り、`composer install` と E2E の `npm ci` を行う
4. MySQL と Redis を起動し、マイグレーションを流して、青空文庫のシードの作品を入れる(下の「シードデータ」)
5. Laravel(nginx)と Next.js(web)を起動し、画面が応答するまで待つ

最後に表示される URL で開ける(フロントエンドは `NEXT_PORT`、API は `APP_PORT`。値は `.env` にある)。

片付けは次のとおり。この worktree のコンテナとボリュームだけを消す。

```bash
scripts/worktree-teardown.sh
```

## 動かす

```bash
docker compose ps                # 状態
docker compose logs -f web app   # ログ
docker compose exec app php artisan migrate
```

Next.js は `next dev` で、Laravel は php-fpm + nginx で動き、どちらもソースの変更がすぐに反映される。

トップからデモ作者として始めると、執筆画面の URL `/my/works/<作品ID>/episodes/<話ID>/edit` に移る。ブラウザで `/works/<作品ID>` を開くと、読者向けの作品ページから公開済みの話を読める。公開済みの話がある作品は、トップの「新着小説」に話の公開が新しい順で 30 件ずつ並ぶ。作品カードには公開済みの最新話のタイトルが出て、作品名から作品ページへ進める。2 ページ目以降は `/new-arrivals?page=<番号>` で開く。下書きはワークスペースの執筆画面で読む。

公開した話では `青空《あおぞら》` の直前の漢字や、`｜まち明かり《まちあかり》` の縦線以降の文字にルビが付き、`《《月明かり》》` の中身には傍点が付く。`｜《` は `《` という文字になる。執筆画面は入力した記法をそのまま表示する。

アプリのログは 1 行 1 件の JSON で出る(docs/adr/0014)。Laravel は stderr に Monolog の形(`level_name`、`message`、`context`、`datetime`)で、Next.js のサーバー側は `frontend/lib/logger.ts` から `level`、`message`、`time`、`context` の形で出す。

```bash
docker compose logs --no-log-prefix app | jq -R 'fromjson? | select(.level_name == "ERROR")'
docker compose logs --no-log-prefix web | jq -R 'fromjson? | select(.level == "error")'
```

nginx のアクセスログや Next.js 自身の出力など、JSON でない行も混ざるので `fromjson?` で読み飛ばす。前から使っている worktree の `backend/.env` に `LOG_CHANNEL=stack` が残っていたら `LOG_CHANNEL=json` に直す。

## シードデータ

開発・E2E・CI の DB には、青空文庫の著作権が切れた 15 作品が、作者ごとのシードのユーザー(`seed-<作者>@example.com`、ログインはできない)の作品として入る(docs/adr/0030)。`scripts/worktree-setup.sh` がマイグレーションの後に入れる。手で入れ直すときは次のとおり。何度実行しても作品や話は重複せず、同じ内容に上書きされる。ネットワークには接続しない。

```bash
docker compose exec app php artisan db:seed --force
```

データは `backend/database/data/aozora/` にある。

- `manifest.json`: 作品の並び、青空文庫の図書カードと zip の URL、ジャンル、タグ、新たに書いたキャッチコピーとあらすじ、最終話の公開時刻
- `source/<slug>.txt`: 青空文庫から取得したままのテキスト(UTF-8、LF)
- `works/<slug>.json`: 変換後の作品(タイトル、作者、話ごとの本文、底本・入力・校正などのクレジット)

作品を足したり入れ替えたりするときは、`manifest.json` に行を足してから、開発の環境で次を実行し、できたファイルをコミットする。取得はまだ `source/` に無い作品だけを、2 秒ずつ空けて 1 件ずつ行う。

```bash
docker compose exec app php artisan aozora:fetch     # 青空文庫から zip を取得して source/ に保存する(ネットワークを使う)
docker compose exec app php artisan aozora:convert   # source/ を変換して works/ に書く(ネットワークを使わない)
```

変換は、ルビ(`《》`、`｜`)をそのまま F5 の記法として残し、`［＃「…」に傍点］` を傍点(`《《…》》`)に、大見出し・中見出しを話の区切りに、外字の注記を Unicode の文字にして、そのほかの注記(`［＃…］`)を消す。符号位置の分からない外字があると止まるので、作品を選び直す。作品は作者・翻訳者とも没後 70 年を過ぎたもの(図書カードの著作権フラグが「なし」)から、短いものを選ぶ。

## 日次リセット

Compose の `scheduler` が毎日 04:00 (日本時間) にデモをシードの状態へ戻す。`scripts/worktree-setup.sh` で用意した開発環境で日次リセットを使う場合は、`docker compose up -d scheduler` で起動する。

時刻を待たずにリセットするには、対象の worktree で次を実行する。デモの利用者・作品・話、すべてのログイン状態、レート制限を含む一時データが消える。シードの作品・話は同じ URL で開ける。

```bash
docker compose exec app php artisan app:reset --isolated=1
```

## 性能を測る

話ページの p95 とスループットを k6(`grafana/k6` のコンテナ)で測る。`scripts/worktree-setup.sh` で起動した worktree で実行する。話ページを測るときは、web のイメージで Next.js の本番ビルドを別のコンテナに立ててから測り、終わったら消す(開発用の `web` の `.next` には触れない)。結果は JSON で標準出力に出る。条件と結果の記録は [docs/performance.md](docs/performance.md)。

```bash
perf/k6/run.sh                          # 話ページ(10 仮想ユーザー、ウォームアップ 10 秒、計測 30 秒)
VUS=50 DURATION=60s WARMUP=15s perf/k6/run.sh
TARGET=api perf/k6/run.sh               # Laravel の公開 API だけ
```

話ページは Next.js のサーバーにキャッシュされ、話の公開・更新・取り下げ・作品の設定の保存・リセットの後に Laravel が捨てさせる([docs/adr/0035](docs/adr/0035-episode-page-cache.md))。

## チェックを手元で動かす

CI と同じものを手元で動かせる。CI のジョブの名前と中身は [docs/harness/README.md](docs/harness/README.md) の「CI のジョブ」にある。

```bash
# backend: Pest(arch、Unit、Feature)、PHPStan、Pint
docker compose exec app vendor/bin/pest
docker compose exec app vendor/bin/phpstan analyse --memory-limit=1G
docker compose exec app vendor/bin/pint --test

# frontend: Vitest、ESLint、型検査
docker compose exec web npx vitest run
docker compose exec web npx eslint . --max-warnings=0
docker compose exec web sh -c 'npx next typegen && npx tsc --noEmit'

# E2E と見た目の比較は scripts/e2e.sh で動かす。先に Laravel のキャッシュを消し、
# デモログインの IP ごとの回数(1 時間 10 回)が前の実行から残らないようにする(docs/adr/0017)。
# 引数は e2e サービスの中の playwright test にそのまま渡す

# e2e: Playwright(機能の E2E)。動画とスクリーンショットは e2e/test-results/ に出る
scripts/e2e.sh --project=dev

# visual: 見た目の比較
scripts/e2e.sh --project=visual-pc --project=visual-sp
# 新しい画面の基準画像を作る(必ずこのコンテナの中で作る)
scripts/e2e.sh --project=visual-pc --project=visual-sp --update-snapshots

# mutation: Infection と Stryker(手元では全体にかかる。CI は PR が変えた行だけ)
# app コンテナの NEXT_REVALIDATE_URL を空にして、テストから web に話ページのキャッシュの破棄を頼まない(docs/adr/0035)。
# 頼むと、Http を偽物にしていないテストが失敗をログに出し、Infection の最初のテストの実行が終了コード 143 で止まる
docker compose exec -e NEXT_REVALIDATE_URL= app sh -c 'XDEBUG_MODE=coverage vendor/bin/infection --threads=4 --with-uncovered'
docker compose exec web npx stryker run

# guard、ac-coverage などの CI のスクリプトの試験
python3 -m unittest discover -s .github/scripts/tests -p 'test_*.py'
python3 .github/scripts/guard.py --base origin/main
```

## テストと受け入れ条件

要件書の受け入れ条件(`AC-F<n>-<m>`)は、その ID を付けたテストで確かめる([docs/adr/0005](docs/adr/0005-acceptance-criteria-tags.md))。

| テスト | 置き場所 | ID の付け方 |
|---|---|---|
| E2E(Playwright) | `e2e/tests/*.spec.ts` | `test("...", { tag: "@AC-F2-7" }, async ({ page }) => { ... })` |
| 見た目の比較 | `e2e/visual/*.visual.spec.ts`、基準画像は `e2e/visual/__screenshots__/` | 不要 |
| フロントエンドの単体テスト(Vitest) | 対象の隣の `*.test.ts(x)` | 題名に `@AC-F5-1` |
| バックエンドのテスト(Pest) | `backend/tests/{Arch,Unit,Feature}` | `->group('AC-F9-2')` |

PR の本文の `AC:` 行に ID を書くと、CI の ac-coverage がそれぞれにタグ付きのテストがあるかを確かめる。

## 本家の画面とローカルを比較する

セットアップ済みの専用 worktree で `python3 -B scripts/loop_v2/loop.py audit` を実行する。ローカルにデモユーザーを作成し、既存の採取資料と両幅の画面を比較する。差分があると終了コードは 1 になる。[新ループの操作手順](docs/loop-v2/run.md)と[確認済みの差分](docs/loop-v2/gaps.md)を参照。

## GitHub Issues から実装を進める

[Symphony 型の運用手順](docs/loop-v2/run.md)と [WORKFLOW.md](WORKFLOW.md) に従う。専用の main で `python3 -B scripts/loop_v2/loop.py queue` を使って候補を確認し、`python3 -B scripts/loop_v2/loop.py watch` で継続監視する。実行すると GitHub App が Issue 更新から PR のマージまでを行う。従来の制御器と同時に起動しない。

`scripts/loop_v2/service.sh install` で制御器と監視画面を常駐させる。返事が必要なときと停止が続いたときは Windows に通知する。[開発ループの監視手順](docs/loop-v2/run.md#進捗と停止の監視)を参照。

[調査候補の自動処理](docs/loop-v2/run.md#調査候補から実装まで)は既存の実装キューを処理した後に動作する。
