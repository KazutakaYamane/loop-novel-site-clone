"""メインの作業コピーを読み取るローカル専用の運用画面。"""
import argparse
import fcntl
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import threading
import time

import quota

HERE = Path(__file__).resolve().parent
REPO = "KazutakaYamane/loop-novel-site-clone"
DATA = {"alerts": [], "loading": True}
ACTIVE = {"loop:retry", "loop:in-progress", "loop:ready", "loop:planned", "loop:replan", "loop:escalated"}


def codex_windows():
    with subprocess.Popen(["codex", "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True) as server:
        try:
            quota.rpc(server, 0, "initialize", {"clientInfo": {"name": "novel-monitor", "version": "1"}})
            response = quota.rpc(server, 1, "account/rateLimits/read", {})
            limits = (response.get("rateLimitsByLimitId") or {}).get("codex") or response["rateLimits"]
            return [[quota.percentage(w["usedPercent"]), int(w["resetsAt"])]
                    for w in (limits.get("primary"), limits.get("secondary")) if w]
        finally:
            server.terminate()


def github():
    pages = json.loads(subprocess.check_output([
        "gh", "api", "--paginate", "--slurp", f"repos/{REPO}/issues?state=all&per_page=100"],
        timeout=35, text=True))
    issues = []
    done = 0
    for page in pages:
        for row in page:
            if "pull_request" in row:
                continue
            tags = {label["name"] for label in row["labels"]}
            if row["state"] == "closed":
                if row.get("state_reason") != "not_planned" and re.search(r"(?m)^## AC\s*$", row["body"] or ""):
                    done += 1
                    issues.append(dict(id=row["number"], title=row["title"][:100], tags=[], phase="merged"))
            elif tags & ACTIVE:
                issues.append(dict(id=row["number"], title=row["title"][:100], tags=sorted(tags & ACTIVE)))
            elif "enhancement" in tags:
                issues.append(dict(id=row["number"], title=row["title"][:100], tags=["enhancement"]))
    return dict(issues=issues, done=done, fetched=int(time.time()))


def local(state):
    with (state / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            running = False
        except BlockingIOError:
            running = True
    db = sqlite3.connect((state / "state.sqlite").as_uri() + "?mode=ro", uri=True)
    try:
        jobs, models = {}, {}
        for n, raw in db.execute("SELECT id,data FROM jobs"):
            j = json.loads(raw)
            history = {}
            for run in j.get("runs", []):
                history[run["run"]] = {k: run.get(k) for k in ("model", "reasoning_effort", "reason")}
            if running and j.get("active_model") and not j.get("isolated"):
                run = j["active_model"]
                history[run["run"]] = dict(model=run["model"], reasoning_effort=run["reasoning_effort"],
                                            reason=run["reason"], active=True)
            if history:
                models[abs(n)] = history
            if n <= 0:
                continue
            jobs[n] = dict(phase=j["phase"], attempts=j["attempts"], restored=j.get("restored", 0),
                           recovery=j.get("recovery"), isolated=j.get("isolated", False),
                           mismatches=j.get("mismatches", 0), stalled=j.get("stalled", 0),
                           last_comparison=(j.get("comparisons") or [None])[-1])
        research = {}
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='research'").fetchone():
            for n, status, reason in db.execute("SELECT id,status,reason FROM research"):
                research[n] = dict(research=status, reason=reason[:400])
        return running, jobs, research, models
    finally:
        db.close()


def diagnosis(log):
    if not log:
        return "ログで終了理由を確認してください"
    with log.open("rb") as stream:
        stream.seek(max(0, os.fstat(stream.fileno()).st_size - 16000))
        lines = stream.read().decode(errors="replace").splitlines()
    for line in reversed(lines):
        if "90% 到達" in line or "80% 到達" in line:
            return "利用枠の上限です。リセット後に doctor で確認してください"
        if "停止" in line and "CalledProcessError" not in line and "の処理を中断" not in line:
            return "制御器が停止しました。作業ログと Issue のコメントを確認してください"
        if re.search(r"container loop-\d+-loop-v2-\w+-1 is unhealthy", line):
            return line[:120] + " ／ Docker のヘルスチェックと権限を確認"
        if line.startswith("exit=") and line != lines[-1]:
            break
    return "作業ログと直前の段階を確認してください"


def snapshot(state, log, remote):
    running, jobs, research, models = local(state)
    rows = {i["id"]: dict(i) for i in remote.get("issues", [])}
    alerts = []
    pending = False
    for n, j in jobs.items():
        if j["phase"] != "merged" or n in rows:
            rows.setdefault(n, dict(id=n, title="", tags=[])).update(j)
    for n, info in research.items():
        if n in rows and "enhancement" in rows[n]["tags"]:
            rows[n].update(info)
    for n, row in rows.items():
        row["models"] = models.get(n, {})
        phase = row.get("phase")
        if row.get("isolated"):
            alerts.append(f"#{n} {row['recovery']}")
        elif row.get("research") == "decision":
            alerts.append(f"#{n} 要件の判断待ち。調査結果を確認してください")
        elif row.get("research") == "investigating":
            pending = True
        elif "loop:escalated" in row["tags"] or phase == "escalated":
            alerts.append(f"#{n} オーナーの判断待ち。Issue のコメントを確認してください")
        elif phase in ("retry", "replanning"):
            pending = True
        elif phase == "replan" or (not phase and "loop:replan" in row["tags"]):
            alerts.append(f"#{n} 再計画待ち")
        elif phase != "merged" and (phase or "loop:in-progress" in row["tags"]):
            pending = True
    if pending and not running:
        alerts.insert(0, "処理が中断しています。 " + diagnosis(log))
    if remote.get("offline"):
        alerts.append("GitHub の更新に失敗しました。最終取得時刻を確認してください")
    return dict(**{key: value for key, value in remote.items() if key != "issues"}, running=running, stopped=pending and not running, rows=list(rows.values()),
                alerts=alerts, planning=models.get(0, {}), now=int(time.time()))


def collect(state, log):
    global DATA
    remote, windows, previous = {}, {}, set()
    refresh = 0
    retry = 0
    while True:
        if time.monotonic() >= refresh:
            refresh = time.monotonic() + 90
            try:
                remote = github()
            except Exception:
                remote["offline"] = True
            try:
                windows["Codex"] = json.loads(subprocess.check_output(
                    [sys.executable, "-B", __file__, "--usage"], timeout=15, text=True))
            except Exception:
                windows["Codex"] = []
        status = quota.claude_status()
        if status["refresh"] and time.monotonic() >= retry:
            status = quota.claude_decision()
            retry = time.monotonic() + 60
        windows["Claude"] = status["windows"]
        try:
            current = snapshot(state, log, remote)
        except Exception as error:
            current = dict(alerts=["監視情報を取得できません " + type(error).__name__], now=int(time.time()))
        current["windows"] = windows.copy()
        current["claude"] = dict(reason=status["reason"], time=status["time"])
        for message in set(current["alerts"]) - previous:
            print(message, flush=True)
        previous = set(current["alerts"])
        DATA = current
        time.sleep(10)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        port = self.server.server_port
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return self.send_error(403)
        if self.path == "/":
            content = (HERE / "monitor.html").read_bytes()
            kind = "text/html"
        elif self.path == "/status":
            content = json.dumps(DATA, ensure_ascii=False).encode()
            kind = "application/json"
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=HERE.parents[1])
    parser.add_argument("--log", type=Path)
    parser.add_argument("--port", type=int, default=17651)
    parser.add_argument("--usage", action="store_true")
    args = parser.parse_args()
    if args.usage:
        print(json.dumps(codex_windows()))
        sys.exit()
    os.umask(0o077)
    state = quota.STATE / hashlib.sha256(str(args.root.resolve()).encode()).hexdigest()[:16]
    if not (state / "state.sqlite").is_file():
        parser.error("対象 checkout の state.sqlite がありません")
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        threading.Thread(target=collect, args=(state, args.log), daemon=True).start()
        server.serve_forever()
