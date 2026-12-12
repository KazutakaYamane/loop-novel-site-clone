"""GitHub のキューを監視し、各 Issue の処理を独立したプロセスに割り当てる。"""
import datetime
import hashlib
import json
import multiprocessing
import os
import re
import signal
import subprocess
import time

from agents import ROOT, POLICY
import fidelity
import github as hub
import plan
import quota
import research
from plan import require
from quota import Stop

WORKFLOW = ROOT / "WORKFLOW.md"
CI = {"ci", "merging"}
HOLD = {"loop:planned", "loop:escalated", "loop:replan", "loop:canary", "loop:bootstrap"}


def workflow():
    header, settings, instructions = WORKFLOW.read_text().split("---", 2)
    config = json.loads(settings)
    require(not header.strip() and instructions.strip() and config["tracker"] == "github", "WORKFLOW.md の形式")
    limit = int(re.search(r"^PARALLELISM=(\d+)$", (POLICY / "config").read_text(), re.M)[1])
    for key, low, high in (("poll_seconds", 10, 300), ("max_workers", 1, limit), ("max_ci_waiting", 1, 20)):
        require(type(config[key]) is int and low <= config[key] <= high, "WORKFLOW.md " + key)
    priorities = config["priority_labels"]
    require(isinstance(priorities, list) and all(isinstance(p, str) for p in priorities), "優先順位が不正")
    return config, instructions.strip()


def version():
    return hashlib.sha256(WORKFLOW.read_bytes()).hexdigest()


def completed(items):
    return {n for n, i in items.items() if i["state"] == "closed" and i.get("state_reason") != "not_planned"}


def acs(item):
    body = re.sub(r"<!--.*?-->", "", item["body"] or "", flags=re.S)
    part = re.search(r"^## AC[ \t]*\r?$(.*?)(?=^## |\Z)", body, re.M | re.S)
    return re.findall(r"AC-F\d+-\d+", part[1]) if part else []


def remaining(items):
    return plan.criteria() - {ac for n in completed(items) for ac in acs(items[n])}


def conflict(a, b):
    return a["id"] % 500 == b["id"] % 500 or any(
        plan.overlap(x, y) for x in a["files"] for y in b["files"])


def priority(item, config):
    order = config["priority_labels"]
    rank = next((i for i, label in enumerate(order) if label in hub.labels(item)), len(order))
    return rank, item["created_at"], item["number"]


def permitted(item, phase):
    labels = hub.labels(item)
    if phase == "merging":
        return item["state"] == "closed" or ("loop:in-progress" in labels and not labels & HOLD)
    if item["state"] != "open":
        return False
    if phase == "reporting":
        return bool(labels & {"loop:in-progress", "loop:escalated", "loop:replan"})
    if labels & HOLD:
        return False
    if phase in ("new", "escalated", "replan"):
        return "loop:ready" in labels and "loop:in-progress" not in labels
    if phase == "claim":
        return bool(labels & {"loop:ready", "loop:in-progress"})
    return "loop:in-progress" in labels and "loop:ready" not in labels


def decisions(job):
    comments = json.loads(hub.gh("issue", "view", str(job["id"]), "--json", "comments"))["comments"]
    marker = max((i for i, c in enumerate(comments) if job["decision_after"] in c["body"]
                  and c["author"]["login"].removesuffix("[bot]") == os.environ["LOOP_BOT"].removesuffix("[bot]")),
                 default=-1)
    answers = [c["body"] for c in comments[marker+1:] if c["author"]["login"] == "KazutakaYamane"
               and ("<!-- loop:human-answer -->" in c["body"]
                    or "<!-- loop:test-change-approval -->" in c["body"])]
    require(marker >= 0 and answers, "オーナーの判断未確認")
    return answers


def candidates(store, items, config, running, readonly=False):
    closed = completed(items)
    available = remaining(items)
    opened = [i for i in items.values() if i["state"] == "open" and any(
        label.startswith("loop:") for label in hub.labels(i))]
    assigned = {}
    for item in opened:
        for ac in acs(item):
            assigned.setdefault(ac, set()).add(item["number"])
    queue, occupied, blocked = [], [], {}
    unconfirmed = store.unconfirmed_merges()
    for item in items.values():
        n = item["number"]
        tags = hub.labels(item)
        if item["state"] == "closed" and n not in running:
            if n not in unconfirmed:
                continue
        elif not tags.intersection({"loop:ready", "loop:in-progress", "loop:escalated", "loop:replan"}) and n not in running:
            continue
        job = store.get(n)
        phase = job["phase"]
        if phase == "merged":
            continue
        if phase == "merging" and n in closed and n not in running:
            queue.append((job, job["issue"]))
            continue
        if n in running:
            occupied.append(running[n][1])
            continue
        if not permitted(item, phase):
            if "loop:in-progress" in tags and item["state"] == "open":
                require(job.get("issue"), f"別の制御器で作業中の Issue #{n}")
                occupied.append(job["issue"])
            continue
        try:
            require(item["user"]["login"] in ("KazutakaYamane", os.environ["LOOP_BOT"]), "発行者を確認できません")
            row = plan.parse(item)
            require(acs(item) == row["ac"] and len(set(row["ac"])) == len(row["ac"]), "AC 欄が不正")
            if "supplement" in row:
                require(research.accepted(store, item), "追補の発行記録が不一致")
                require(not set(row["ac"]).intersection(a for c in closed for a in acs(items[c])), "追補 AC は完了済み")
            else:
                require(set(row["ac"]) <= available, "完了済み・未承認の AC")
            require(all(assigned[a] == {n} for a in row["ac"]), "AC 重複")
            require(set(row["depends"]) <= closed, "依存待ち")
            plan.validate([row], set(row["ac"]), fidelity.TARGETS, closed)
            fidelity.validate(row)
            if phase not in ("new", "replan"):
                require(row == job["issue"], "予約後に Issue が変更されました")
            if phase == "new" and "loop:ready" in tags:
                require(not ("loop:in-progress" in tags), "他の制御器が予約済み")
            if phase == "escalated" and not readonly:
                job.update(answers=decisions(job), seconds=0, usd=0, errors=[], mismatches=0, last_mismatch_tree=None)
                store.save(job, "claim")
            if phase == "replan" and not readonly:
                require(row != job["issue"], "再計画内容が未変更")
                job.update(issue=row, differences=[], mismatches=0, last_mismatch_tree=None)
                store.save(job, "claim")
            queue.append((job, row))
        except (Stop, ValueError, KeyError, TypeError, AttributeError) as error:
            blocked[n] = str(error) if isinstance(error, Stop) else "Issue 書式不正"
            if "loop:in-progress" in tags and job.get("issue"):
                occupied.append(job["issue"])
    queue.sort(key=lambda pair: (pair[0]["phase"] == "new", priority(items[pair[1]["id"]], config)))
    return queue, occupied, blocked


class Tracker:
    def __init__(self):
        self.items = {}
        self.since = None

    def refresh(self):
        # 取得中の更新と秒境界を取りこぼさないよう取得範囲を重ねる。
        now = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=60)
        self.items.update(hub.issues(self.since))
        self.since = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        return self.items


def interrupted(*_):
    raise KeyboardInterrupt


def child(store_class, database, row, preferred, advance):
    os.setsid()
    signal.signal(signal.SIGTERM, interrupted)
    n = row["id"]
    store = store_class(database)
    try:
        job = store.get(n)
        item = hub.issue(n)
        require(permitted(item, job["phase"]) and plan.parse(item) == row, "予約状態が変わりました")
        require(job.get("workflow") == version() and job.get("source") == fidelity.signature(),
                "作業中の手順・参照変更")
        os.environ["LOOP_APP_TOKEN_CACHE"] = str(database.parent / f"token-{n}.json")
        advance(store, job, row, preferred)
    except KeyboardInterrupt:
        raise SystemExit(130)
    except (Stop, OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        print(f"#{n} 停止", exc if isinstance(exc, Stop) else type(exc).__name__, flush=True)
        raise SystemExit(1)
    finally:
        store.db.close()


def cancel(process):
    if process.is_alive():
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            process.terminate()
    process.join(timeout=10)
    require(not process.is_alive(), "ワーカーの停止を確認できません")


def dispatch(store, state, preferred, action, advance):
    research.init(store)
    config, _ = workflow()
    revision = version()
    source = fidelity.signature()
    tracker = Tracker()
    running, delayed = {}, {}
    ctx = multiprocessing.get_context("fork")
    signal.signal(signal.SIGTERM, interrupted)
    last_poll = 0
    failures = 0
    once = action == "step"
    watch = action == "watch"
    try:
        while True:
            now = time.monotonic()
            for n, (process, row, phase) in list(running.items()):
                if process.is_alive():
                    continue
                process.join()
                del running[n]
                require(process.exitcode == 0, f"#{n} の処理を中断。状態を保持しました")
                if once:
                    return
                if phase == "ci" and store.get(n)["phase"] == "ci":
                    delayed[n] = now + config["poll_seconds"]
                tracker.items[n] = hub.issue(n)
                if store.get(n)["phase"] == "merged":
                    last_poll = 0
            if not last_poll or now - last_poll >= config["poll_seconds"]:
                require(version() == revision and fidelity.signature() == source, "手順または参照が更新されました。再起動してください")
                if action != "queue":
                    quota.select("implement", preferred, quota.probe(), False)
                try:
                    tracker.refresh()
                    failures = 0
                except subprocess.SubprocessError:
                    failures += 1
                    if failures >= 3:
                        raise Stop("GitHub のキュー照会に3回失敗")
                    time.sleep(2 ** failures)
                    continue
                last_poll = now
                for n, (process, row, _) in list(running.items()):
                    item = tracker.items[n]
                    phase = store.get(n)["phase"]
                    if phase in ("merged", "escalated", "replan"):
                        continue
                    if not permitted(item, phase) or plan.parse(item) != row:
                        cancel(process)
                        del running[n]
                        print(f"#{n} 予約解除または内容変更のため停止", flush=True)
            queue, occupied, blocked = candidates(store, tracker.items, config, running, action == "queue")
            if action == "queue":
                for job, row in queue:
                    print(f'#{row["id"]}', job["phase"], row["title"])
                for n, reason in blocked.items():
                    print(f"#{n} 保留 {reason}")
                return
            busy = sum(phase not in CI for _, _, phase in running.values())
            landing = any(phase in CI for _, _, phase in running.values())
            waiting = sum(job["phase"] in CI for job, _ in queue) + int(landing)
            active = [r for j, r in queue if j["phase"] != "new"]
            refreshed = False
            for job, row in queue:
                n, phase = row["id"], job["phase"]
                if once and running:
                    break
                if delayed.get(n, 0) > now:
                    continue
                if phase in CI:
                    if landing:
                        continue
                elif busy >= config["max_workers"]:
                    continue
                if any(conflict(r, row) for r in occupied):
                    continue
                if phase == "new":
                    if waiting >= config["max_ci_waiting"] or any(conflict(r, row) for r in active):
                        continue
                    if not refreshed:
                        hub.git("fetch", "origin", "main")
                        refreshed = True
                    job.update(source=source, workflow=revision, preferred=(
                        ("codex", "claude")[store.count() % 2] if preferred == "mixed" else preferred))
                    store.save(job)
                require(job.get("source") == source and job.get("workflow") == revision, f"#{n} の比較基準または手順が変更されました")
                print(f"#{n} {phase}", flush=True)
                process = ctx.Process(target=child, args=(type(store), state / "state.sqlite", row,
                                                          job["preferred"], advance))
                process.start()
                running[n] = process, row, phase
                occupied.append(row)
                if phase in CI:
                    landing = True
                else:
                    busy += 1
            if not running and not any(delayed.get(r["id"], 0) > now for _, r in queue):
                if not watch:
                    for n, reason in blocked.items():
                        print(f"#{n} 保留 {reason}")
                    print("実行可能な Issue なし")
                    return
            time.sleep(1 if running else min(config["poll_seconds"], 5))
    finally:
        for process, _, _ in running.values():
            cancel(process)
