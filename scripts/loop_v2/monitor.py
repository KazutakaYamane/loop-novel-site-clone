"""メインの作業コピーを読み取るローカル専用の運用画面。"""
import argparse
import base64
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
from xml.etree import ElementTree

import quota
import decisions

HERE = Path(__file__).resolve().parent
REPO = "KazutakaYamane/loop-novel-site-clone"
DATA = {"alerts": [], "loading": True}
ACTIVE = {"loop:retry", "loop:in-progress", "loop:ready", "loop:planned", "loop:replan", "loop:escalated"}
ISSUES = f"https://github.com/{REPO}/issues/"
PAGE = "http://127.0.0.1:17651/"
POWERSHELL = Path("/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe")
# 未登録の AppUserModelID を指定した通知は表示されないため、Windows が登録済みの PowerShell の ID を使う。
APP_ID = r"{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe"
DAY = 86400


def codex_windows():
    with subprocess.Popen(quota.CODEX_SERVER, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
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


def locked(path):
    try:
        with path.open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True
    return False


def local(state):
    running = locked(state / "lock")
    db = sqlite3.connect((state / "state.sqlite").as_uri() + "?mode=ro", uri=True)
    try:
        jobs, models = {}, {}
        for n, raw in db.execute("SELECT id,data FROM jobs"):
            j = json.loads(raw)
            history = {}
            for run in j.get("runs", []):
                history[run["run"]] = {k: run.get(k) for k in ("model", "reasoning_effort", "reason")}
            worker = running and n > 0 and j["phase"] != "merged" and locked(state / f"worker-{n}.lock")
            if running and (n <= 0 or worker) and j.get("active_model") and not j.get("isolated"):
                run = j["active_model"]
                history[run["run"]] = dict(model=run["model"], reasoning_effort=run["reasoning_effort"],
                                            reason=run["reason"], active=True)
            if history:
                models[abs(n)] = history
            if n <= 0:
                continue
            jobs[n] = dict(phase=j["phase"], attempts=j["attempts"], restored=j.get("restored", 0),
                           decision=j.get("decision"), revision=j.get("decision_after"),
                           worker=worker, retry_at=j.get("retry_at", 0), report=j.get("reason", ""),
                           recovery=j.get("recovery"), isolated=j.get("isolated", False),
                           mismatches=j.get("mismatches", 0), stalled=j.get("stalled", 0),
                           last_comparison=(j.get("comparisons") or [None])[-1])
        research = {}
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='research'").fetchone():
            for n, status, reason, sig, payload in db.execute("SELECT id,status,reason,signature,payload FROM research"):
                research[n] = dict(research=status, reason=reason)
                if status == "decision":
                    research[n].update(decision=json.loads(payload or "null"), revision=sig)
        progressed = db.execute("SELECT max(at) FROM events").fetchone()[0]
        return running, jobs, research, models, progressed
    finally:
        db.close()


def clock(seconds):
    return time.strftime("%m/%d %H:%M", time.localtime(seconds))


def diagnosis(log, windows):
    lines = []
    if log and log.is_file():
        with log.open("rb") as stream:
            stream.seek(max(0, os.fstat(stream.fileno()).st_size - 16000))
            lines = stream.read().decode(errors="replace").splitlines()
    for line in reversed(lines):
        if line.startswith("停止。"):
            return "停止操作で終了しました"
        if line.startswith("停止 "):
            reason = line.removeprefix("停止 ")[:200]
            resets = [reset for used, reset in windows.get("Codex") or [] if used >= 90]
            if "90% 到達" in line and resets:
                reason += f"。枠のリセットは {clock(max(resets))}"
            return reason
        if line == "実行可能な Issue なし":
            return line
        if re.search(r"container loop-\d+-loop-v2-\w+-1 is unhealthy", line):
            return line[:120] + " ／ Docker のヘルスチェックと権限を確認"
    return "理由の記録なし。作業ログを確認してください"


def summary(report):
    requested = report.partition("<!-- loop:test-change-request -->")[2]
    files = re.findall(r"(?m)^- `", requested)
    if files:
        return f"既存テスト{len(files)}件の変更承認"
    return next((line.strip()[:80] for line in report.splitlines() if line.strip()),
                "判断待ち。Issue のコメントを確認してください")


def needed(row):
    """人の対応が必要な理由。不要なら None。"""
    phase, tags = row.get("phase"), row["tags"]
    if row.get("isolated"):
        return row.get("recovery") or "作業を隔離中"
    if row.get("research") == "decision":
        return summary(row["reason"])
    # 回答すると ready に変わるが、制御器が拾うまで保存段階は判断待ちのまま残る。
    answered = "loop:ready" in tags
    if "loop:escalated" in tags or (phase == "escalated" and not answered):
        return summary(row.get("report", ""))
    if (phase == "replan" and not answered) or (not phase and "loop:replan" in tags):
        return row.get("recovery") or "再計画待ち"
    return None


def activity(row, now):
    phase = row.get("phase")
    if row["action"]:
        return "waiting"
    if phase == "merged":
        return "merged"
    if phase == "retry" or row.get("retry_at", 0) > now:
        return "retry"
    if phase == "ci":
        return "ci"
    if row.get("worker") or any(m.get("active") for m in row["models"].values()):
        return "working"
    if row.get("research") in ("available", "investigating", "publishing"):
        return "queued"
    if phase or {"loop:ready", "loop:in-progress", "loop:retry"} & set(row["tags"]):
        return "retry" if "loop:retry" in row["tags"] else "queued"
    return "idle"


def snapshot(state, log, remote, windows):
    running, jobs, research, models, progressed = local(state)
    rows = {i["id"]: dict(i) for i in remote.get("issues", [])}
    for n, j in jobs.items():
        if j["phase"] != "merged" or n in rows:
            rows.setdefault(n, dict(id=n, title="", tags=[])).update(j)
    for n, info in research.items():
        if n in rows and "enhancement" in rows[n]["tags"]:
            rows[n].update(info)
    now = int(time.time())
    actions, pending, held = [], False, 0
    for n, row in sorted(rows.items()):
        row["models"] = models.get(n, {})
        row["action"] = needed(row)
        row["activity"] = activity(row, now)
        row.pop("worker", None)
        report = row.pop("report", "") or row.get("reason", "")
        if row["action"]:
            row["card"] = decisions.card(row, report)
        row.pop("revision", None)
        row.pop("decision", None)
        if row["action"]:
            actions.append(dict(id=n, text=row["action"]))
        elif row.get("research"):
            held += row["research"] == "blocked"
            pending |= row["research"] in ("available", "investigating", "publishing")
        elif row.get("phase") != "merged":
            pending |= bool(row.get("phase") or {"loop:in-progress", "loop:ready"} & set(row["tags"]))
    if held:
        actions.append(dict(id=None, text=f"調査候補{held}件が資料不足などで保留中"))
    status = "stopped" if not running else "working" if pending else "waiting" if actions else "idle"
    # 通知の state は着手可能な仕事も含む。画面には実際の作業を優先して表示する。
    current = {row["activity"] for row in rows.values()}
    if any(m.get("active") for m in models.get(0, {}).values()):
        current.add("working")
    display = next((k for k in ("working", "retry", "ci", "queued") if k in current),
                   "waiting" if any(row["action"] for row in rows.values()) else "idle")
    alerts = ["GitHub の更新に失敗しました。最終取得時刻を確認してください"] if remote.get("offline") else []
    return dict(**{key: value for key, value in remote.items() if key != "issues"}, state=status,
                activity=display if running else "stopped",
                reason="" if running else diagnosis(log, windows), actions=actions, progressed=progressed,
                rows=list(rows.values()), alerts=alerts, planning=models.get(0, {}), now=now)


def toast(title, body, url):
    root = ElementTree.Element("toast", activationType="protocol", launch=url)
    binding = ElementTree.SubElement(ElementTree.SubElement(root, "visual"), "binding", template="ToastGeneric")
    for text in (title, body):
        # XML 1.0 で使えない制御文字が混じると Windows 側の読み込みが失敗する。
        ElementTree.SubElement(binding, "text").text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    return ElementTree.tostring(root, encoding="unicode")


def notify(title, body, url):
    print(title, body.replace("\n", " ／ "), flush=True)
    if not POWERSHELL.is_file():
        return True
    payload = base64.b64encode(toast(title, body, url).encode()).decode()
    script = f"""$ErrorActionPreference = 'Stop'
[void][Windows.UI.Notifications.ToastNotificationManager,Windows.UI.Notifications,ContentType=WindowsRuntime]
[void][Windows.Data.Xml.Dom.XmlDocument,Windows.Data.Xml.Dom,ContentType=WindowsRuntime]
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{payload}')))
$notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{APP_ID}')
$notifier.Show((New-Object Windows.UI.Notifications.ToastNotification $xml))"""
    try:
        subprocess.run([str(POWERSHELL), "-NoProfile", "-NonInteractive", "-EncodedCommand",
                        base64.b64encode(script.encode("utf-16-le")).decode()],
                       check=True, timeout=30, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except (OSError, subprocess.SubprocessError) as error:
        print("Windows の通知に失敗 " + type(error).__name__, flush=True)
        return False


class Reminders:
    """続いている用件を一度だけ通知し、解消しなければ1日ごとに繰り返す。"""

    def __init__(self, path, send):
        self.path, self.send = path, send
        try:
            self.seen = json.loads(path.read_text())
        except (OSError, ValueError):
            self.seen = {}

    def due(self, key, now, delay=0, grace=180):
        """grace 秒以内の途切れは同じ用件の継続とみなす。"""
        entry = self.seen.get(key)
        if not entry or now - entry["last"] > grace:
            entry = self.seen[key] = dict(first=now, sent=None)
        entry["last"] = now
        return now - entry["first"] >= delay and (entry["sent"] is None or now - entry["sent"] >= DAY)

    def deliver(self, keys, now, *message):
        sent = now if self.send(*message) else now - DAY + 600
        for key in keys:
            self.seen[key]["sent"] = sent

    def update(self, data):
        now, state = data["now"], data["state"]
        issues = [a for a in data["actions"] if a["id"]]
        held = [a["text"] for a in data["actions"] if not a["id"]]
        keys = {f"#{a['id']} {a['text']}": a["id"] for a in issues}
        due = [key for key in keys if self.due(key, now)]
        if due:
            lines = due[:3] + ([f"ほか{len(due) - 3}件"] if len(due) > 3 else []) + (held if state == "waiting" else [])
            self.deliver(due, now, f"開発ループ：返事が必要です（{len(due)}件）", "\n".join(lines),
                         ISSUES + str(keys[due[0]]) if len(due) == 1 else PAGE)
        # 再起動の試行中は数秒だけ稼働中に見えるため、停止時間の計測を続ける。
        if state == "stopped" and self.due("stopped", now, 1800):
            self.deliver(["stopped"], now, "開発ループ：30分以上停止しています", data["reason"], PAGE)
        # 工程の切り替え直後も作業なしに見えるため、途切れなく続いたときだけ数える。
        if state not in ("waiting", "idle"):
            self.seen.pop("idle", None)
        elif data.get("fetched") and not issues and self.due("idle", now, 300):
            self.deliver(["idle"], now, "開発ループ：進められる仕事がありません",
                         "\n".join(held) or "残りは依存先の完了待ちです", PAGE)
        self.seen = {key: entry for key, entry in self.seen.items() if now - entry["last"] <= 180}
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.seen, ensure_ascii=False))
        temporary.replace(self.path)


def collect(state, log):
    global DATA
    remote, windows, previous = {}, {}, set()
    reminders = Reminders(state / "reminders.json", notify)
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
            current = snapshot(state, log, remote, windows)
        except Exception as error:
            current = dict(state="stopped", reason="監視情報を取得できません " + type(error).__name__,
                           actions=[], rows=[], alerts=[], now=int(time.time()))
        current["windows"] = windows.copy()
        current["claude"] = dict(reason=status["reason"], time=status["time"])
        for message in set(current["alerts"]) - previous:
            print(message, flush=True)
        previous = set(current["alerts"])
        DATA = current
        reminders.update(current)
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
        threading.Thread(target=server.serve_forever, daemon=True).start()
        # 収集が異常終了したらプロセスごと終わらせ、systemd に起動し直させる。
        collect(state, args.log)
