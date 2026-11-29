# 0035 話ページの公開 API の応答を Next.js にキャッシュし、Laravel が確定後に捨てさせる

- 状態: 採用
- 日付: 2026-11-29

## 背景

#133 で、話ページの p95 とスループットを k6 で測り、表示を速くする工夫を入れる(要件書 6 章)。ADR 0028 は、公開ページをキャッシュせず `no-store` で読み、性能のためのキャッシュと公開のときの破棄を #133 で決めるとした。

工夫の前に測ると、話ページの表示 1 回ごとに、Next.js が Laravel の `GET /api/works/{work}/episodes/{episode}` を 1 回呼んでいた(`generateMetadata` と本文の 2 か所の呼び出しは、React がまとめていた)。Laravel の `api` グループはすべての経路でセッションを使う(ADR 0015)ので、ゲストの表示のたびに `sessions` に行が 1 つ増え、応答は 1 回およそ 30ms かかる(`/up` だけでも 16ms)。セッションを公開の経路から外すのは ADR 0015 の決定を変えるので、この issue ではしない。

## 決定

- 話ページ(本文の部品と `generateMetadata`)は、公開 API の応答を `frontend/lib/cache/publicEpisode.ts` の `cachedPublicEpisode` から読む。`"use cache"` で Next.js のサーバーのメモリに残し、`public-pages` タグを付ける。まだ公開されていない話の `null`(404)も残す。`frontend/lib/api/publicWorks.ts` の取得処理は `no-store` のまま変えない。
- キャッシュの寿命は `cacheLife({ revalidate: 60, expire: 300 })` にする。内容が変わったときは下の破棄で捨てるので、寿命は破棄の依頼が届かなかったときに古い表示が続く上限(5 分)になる。
- Laravel の `App\Caching\PublicPageCache::invalidate()` が、話ページに出る内容を変える処理の後に Next.js の `POST /internal/revalidate` を呼ぶ。呼ぶのは、話の公開(`PublishEpisode`)、作品の設定の保存(`WorkController::update`。話ページは作品のタイトルと紹介文を出す)、デモのリセット(`app:reset`。ADR 0031)。下書きの保存と作品の作成は公開ページの内容を変えないので呼ばない。
- 依頼は `DB::afterCommit` でトランザクションの確定後に送る。確定前に送ると、確定前の内容を読んだ描画が捨てた後のキャッシュに残る。巻き戻ったトランザクションでは送らない。Next.js のキャッシュの各項目は作り始めた時刻を持ち、それより後にタグが捨てられた項目は使わない。このため、確定後に送れば、確定前に Laravel を読み始めた描画が後から書き込んでも使われない。
- Next.js の `/internal/revalidate` は `revalidateTag("public-pages", { expire: 0 })` で、古い内容を返さずにすぐ捨てる。既定の stale-while-revalidate にすると、公開の直後の 1 回目に古い話ページが出る(AC-F4-4)。経路は、`proxy.ts` が Laravel へ転送する `/api/*` の外に置く。誰でも開けるオリジンにあるので、compose が `app` と `web` に渡す `REVALIDATE_SECRET` を `X-Revalidate-Secret` で確かめ、値が無い・違うときは 401 を返す。比べるときは長さを揃えるため SHA-256 を比べる。
- Laravel は宛先を `config/services.php` の `services.next.revalidate_url`(compose の `NEXT_REVALIDATE_URL`、既定 `http://web:3000`)から読み、未設定なら送らない。1 回 2 秒で打ち切り、100ms 空けて 3 回まで試す。それでも届かないときは、公開などの操作は確定済みなので失敗にせず、エラーをログに残す。
- 破棄はタグ 1 つで公開ページ全体をまとめて捨てる。話ごとに分けると、作品の変更やリセットで捨てる範囲を Laravel が数え上げる必要がある。公開や作品の変更は表示に比べて少なく、まとめて捨てても次の表示で 1 回ずつ読み直すだけで済む。
- ADR 0031 は、公開ページを `no-store` で読むので Next.js の再検証用の API は不要としていた。話ページをキャッシュするので、リセットもこの API を呼ぶ。新着と作品ページは `no-store` のまま変えない(話ページ以外の性能の作り込みは #133 の範囲外)。

## 結果

- 計測の条件と結果は `docs/performance.md` に残す。同じ条件(Next.js の本番ビルド、10 仮想ユーザー)で、話ページの p95 は 63ms から 47ms に、スループットは 193 から 264 リクエスト毎秒になった。キャッシュに当たった表示は Laravel を呼ばないので、ゲストの表示ごとにセッションの行が増えることもなくなった。
- Next.js のキャッシュは各サーバーのプロセスのメモリにある。Next.js を複数のプロセスで動かすときは、共有のキャッシュハンドラと、すべてのプロセスに届く破棄が要る。今は compose の 1 つの `web` だけなので作らない。
- 破棄の依頼が届かなかったとき(Next.js が落ちていた、など)は、最長 5 分、古い話ページが出る。ログの `Could not drop the Next.js public page cache.` で気づける。
- 話ページに出る内容を変える処理を足すときは、`PublicPageCache::invalidate()` を呼ぶ(`backend/AGENTS.md`)。
