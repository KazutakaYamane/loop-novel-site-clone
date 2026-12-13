#!/usr/bin/env bash
# 制御器と監視画面を systemd のユーザーサービスとして常駐させる。専用の main のチェックアウトで実行する。
#
#   scripts/loop_v2/service.sh install   登録して起動する。監視画面やこのファイルの更新を反映するときも実行する
#   scripts/loop_v2/service.sh run       main を同期して制御器を起動する(novel-loop.service が呼ぶ)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
STATE="$HOME/.local/state/novel-loop-v2"
UNITS="$HOME/.config/systemd/user"
LOG="$STATE/loop.log"

unit() { # 名前 説明 再起動間隔 コマンド 追加設定
  cat >"$UNITS/$1.service" <<EOF
[Unit]
Description=$2

[Service]
WorkingDirectory=$ROOT
Environment=PATH=$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin
Environment=PYTHONUNBUFFERED=1
ExecStart=$4
Restart=always
RestartSec=$3
${5:-}
[Install]
WantedBy=default.target
EOF
}

case "${1:-}" in
  install)
    [ "$(git -C "$ROOT" branch --show-current)" = main ] || { echo "main のチェックアウトで実行してください" >&2; exit 1; }
    mkdir -p "$UNITS" "$STATE"
    # 制御器が先に子の作業を中断して状態を保存できるよう、停止の合図は制御器だけに送る。
    unit novel-loop "小説投稿サイトの開発ループ" 15min "\"$ROOT/scripts/loop_v2/service.sh\" run" \
"KillMode=mixed
TimeoutStopSec=60
StandardOutput=append:$LOG
StandardError=append:$LOG
"
    unit novel-loop-monitor "開発ループの監視画面と通知" 30s \
      "/usr/bin/python3 -B \"$ROOT/scripts/loop_v2/monitor.py\" --root \"$ROOT\" --log \"$LOG\""
    # ログイン前でも WSL の起動だけで動かす。利用者を省くと、ログインセッションの外では失敗する。
    loginctl enable-linger "$(id -un)"
    systemctl --user daemon-reload
    systemctl --user enable novel-loop novel-loop-monitor
    systemctl --user restart novel-loop-monitor
    # 作業中のモデルを中断しないよう、動作中の制御器は再起動しない。
    systemctl --user start novel-loop
    ;;
  run)
    cd "$ROOT"
    git fetch --quiet origin main && git merge --quiet --ff-only origin/main || echo "main を同期できません。現在の版で続けます"
    exec python3 -B scripts/loop_v2/loop.py watch
    ;;
  *) sed -n '2,5p' "$0" >&2; exit 64 ;;
esac
