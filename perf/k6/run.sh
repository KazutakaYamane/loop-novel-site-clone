#!/usr/bin/env bash
# 話ページを k6 で測る。worktree の Docker Compose(scripts/worktree-setup.sh で起動済み)に対して動かす。
#   perf/k6/run.sh            # 話ページ(Next.js の本番ビルド)を測る
#   TARGET=api perf/k6/run.sh # Laravel の公開 API だけを測る
#   VUS=20 DURATION=60s WARMUP=15s perf/k6/run.sh
# 開発用の web(next dev)は描画のたびにコンパイルや検査を挟み、本番の速さを表さない。
# そこで web のイメージで next build と next start を別のコンテナで動かし、そこを測る。
# .next は匿名のボリュームにして、開発用の web の .next(next_cache)を書き換えない。
# node_modules は開発用の web と共有するので、ここで npm ci しない(動いている next dev の依存を消すため)。
set -euo pipefail

root="$(git rev-parse --show-toplevel)"
cd "$root"

project="$(docker compose config --format json | sed -n 's/^  "name": "\(.*\)",$/\1/p')"
network="${project}_app"
server="${project}-perf-web"
k6_image="grafana/k6:1.3.0"
target="${TARGET:-page}"

stop_server() {
  docker rm -f -v "$server" >/dev/null 2>&1 || true
}

if [ "$target" = "page" ]; then
  stop_server
  trap stop_server EXIT
  docker compose run -d --rm --no-deps --name "$server" -v /app/.next \
    web sh -c "npx next build && npx next start -H 0.0.0.0 -p 3000" >/dev/null
  echo "run.sh: Next.js の本番ビルドを待つ($server)" >&2
  # localhost は IPv6 に解決され、0.0.0.0 で待つ Next.js に届かない
  until docker exec "$server" wget -q -O /dev/null http://127.0.0.1:3000/favicon.ico >/dev/null 2>&1; do
    if ! docker inspect "$server" >/dev/null 2>&1; then
      echo "run.sh: $server が止まった(next build の失敗など)。run.sh の docker compose run から -d を外すと理由が見える" >&2
      exit 1
    fi
    sleep 3
  done
fi

docker run --rm --network "$network" \
  -v "$root/perf/k6:/scripts:ro" \
  -e TARGET="$target" \
  -e BASE_URL="http://$server:3000" \
  -e API_URL="http://nginx:8080" \
  -e VUS="${VUS:-10}" \
  -e WARMUP="${WARMUP:-10s}" \
  -e DURATION="${DURATION:-30s}" \
  "$k6_image" run --quiet /scripts/episode-page.js
