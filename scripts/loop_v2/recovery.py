"""比較の進捗と復旧方針。再試行の判定は合格判定から独立させる。"""
import json
import os
import subprocess

import github as hub
from plan import require


GUIDANCE = """
revise では report に加え、差異のある画面ごとに visuals に現状、参照、修正箇所を書く。
位置・寸法の差は targets にも記載する。例 {"login-pc":{"#title":{"x":120,"y":250}}}。
画像キーとセレクタは下記の実測値と同じものを使い、値は参照画像換算の CSS px。
読み取れない値は省略。数値は進捗判定専用。改善中でも差し戻し対象の差異があれば revise を返す。
"""
FIRST = """
画面の差異は全画像ペアを最後まで比較し、この回答ですべて挙げる。1件見つけた時点で打ち切らない。
次回以降の比較では、今回の指摘の未解消と修正による悪化を中心に確認する。
"""
AGAIN = """
この画面比較は2回目以降。画面の差異の扱いは次を優先する。previous は前回比較したコミットと結果。
revise にする画面の差異は次に限る。前回の指摘の未解消、previous.head から HEAD までの変更で生じた差異と悪化、
decisions でオーナーが求めた差異、AC の不成立、操作できない・内容を読めない不具合。
それ以外に見つけた差異は revise の理由にせず、report に「残差」として画面・幅・位置を記載する。
コード、機能、AC の確認範囲は変えない。
"""


def scope(job):
    previous = job.get("compared")
    return AGAIN + json.dumps({"previous": previous}, ensure_ascii=False) if previous else FIRST


def record(job, head, result):
    visuals = result.get("visuals")
    job["compared"] = dict(head=head, report=result["report"], visuals=visuals if isinstance(visuals, dict) else {})


def geometry(images):
    return {k: {s: {p: round(v, 2) for p, v in values.items()
                    if p in ("x", "y", "width", "height") and type(v) in (int, float)}
                for s, values in image["measurements"].items()}
            for k, image in images.items()}


def progress(job, stage, images, differences, result):
    actual = geometry(images)
    targets = job.setdefault("targets", {})
    proposed = result.get("targets")
    for key, selectors in actual.items():
        screen = proposed.get(key) if isinstance(proposed, dict) else None
        for selector, values in selectors.items():
            refs = screen.get(selector) if isinstance(screen, dict) else None
            for prop in values:
                v = refs.get(prop) if isinstance(refs, dict) else None
                if type(v) in (int, float) and -100000 < v < 100000:
                    targets.setdefault(key, {}).setdefault(selector, {}).setdefault(prop, v)
    errors = {}
    for key, selectors in targets.items():
        for selector, props in selectors.items():
            for prop, target in props.items():
                value = actual.get(key, {}).get(selector, {}).get(prop)
                if value is not None:
                    errors[f"{key} {selector} {prop}"] = round(abs(value - target), 2)
    if stage == 0:
        for msg in differences:
            label, sep, values = msg.partition(" 実測=")
            if sep:
                try:
                    value, ref = map(float, values.split(" 参照="))
                except ValueError:
                    continue
                if -100000 < value < 100000 and -100000 < ref < 100000:
                    errors[label] = round(abs(value - ref), 2)
    visuals = result.get("visuals")
    details = {k: visuals[k][:800] for k in images if isinstance(visuals, dict)
               and isinstance(visuals.get(k), str) and visuals[k].strip()}
    count = len(details) or len(differences)
    history = job.setdefault("comparisons", [])
    prior = history[-1] if history else None
    improved = not prior or stage > prior["stage"]
    if prior and stage == prior["stage"]:
        previous = prior["errors"]
        improved = count < prior["count"]
        if previous and previous.keys() <= errors.keys():
            improved = (count <= prior["count"] and
                        (improved or sum(errors.values()) + 0.5 < sum(previous.values()))
                        and all(errors[k] <= v + 0.5 for k, v in previous.items()))
    history.append(dict(head=job["head"], stage=stage, errors=errors, count=count,
                        details=details, report=differences[:10], improved=improved))
    del history[:-8]
    differences.extend(f"{key} {text}" for key, text in details.items())
    job["stalled"] = 0 if improved else job.get("stalled", 0) + 1
    if job["stalled"] >= 2:
        switch(job, "比較が2回連続で停滞")
    else:
        job["recovery"] = "改善を確認・残差を修正" if prior and improved else "差分を再修正"


def switch(job, reason):
    last = next((r["agent"] for r in reversed(job.get("runs", []))
                 if r["run"] == "implement"), job["preferred"])
    job["repair_worker"] = "claude" if last == "codex" else "codex"
    job["recovery"] = reason + "・次の修正は " + job["repair_worker"] + " 優先"
    job["stalled"] = 0


def restore(path, branch, job):
    require(not path.is_symlink() and path.resolve() == path, "作業場所が不正")
    expected = job.get("head") or job.get("setup_head") or job["base"]
    require(hub.git("rev-parse", "--verify", "refs/heads/" + branch) == expected,
            "復元先のブランチと保存済みコミットが不一致")
    records = hub.git("worktree", "list", "--porcelain").split("\n\n")
    flag = []
    for record in records:
        lines = record.splitlines()
        if "branch refs/heads/" + branch in lines or lines[0] == "worktree " + str(path):
            require(lines[0] == "worktree " + str(path) and "branch refs/heads/" + branch in lines
                    and any(line.startswith("prunable") for line in lines)
                    and not any(line.startswith("locked") for line in lines), "既存の作業場所を確認してください")
            flag = ["--force"]
    require(not os.path.lexists(path), "既存の作業場所を上書きできません")
    path.parent.mkdir(parents=True, exist_ok=True)
    hub.git("worktree", "add", *flag, str(path), branch)


def refresh_mounts(number):
    project = f"loop-{number}-loop-v2"
    for service in ("nginx", "app", "web"):
        name = f"{project}-{service}-1"
        if hub.shell("docker", "ps", "-a", "--filter", f"name=^/{name}$", "--format", "{{.Names}}") == name:
            directory = hub.shell("docker", "inspect", "--format",
                                  '{{index .Config.Labels "com.docker.compose.project.working_dir"}}', name)
            require(directory == os.getcwd(), "既存コンテナの作業場所が不一致")
            subprocess.run(["docker", "rm", "-f", name], check=True, timeout=60)


def strategy(job, issue, invoke):
    case = dict(issue=issue, reason=job["reason"], previous=job.get("strategy", ""),
                diagnostics=job.get("diagnostics", []), differences=job.get("differences", []))
    prompt = """読み取り専用。技術的な中断について、原因、従来と異なる修正手順、AC ごとの検証を提案する。
既存 Issue の中で作業を小さな手順に分ける。AC、対象範囲、依存、変更予定パス、資料、上限を変更しない。
別 Issue への分割や範囲の変更が必要なら status=split と分割案、要件衝突・保護対象・追加予算は
status=escalated と必要な判断。それ以外は {"status":"planned","report":"具体的な手順"}。
""" + json.dumps(case, ensure_ascii=False)
    proposal = invoke("plan", prompt)
    report = proposal["report"].strip()
    require(report and proposal["status"] in ("planned", "split", "escalated"), "再計画の応答不正")
    if proposal["status"] != "planned":
        return proposal["status"], report
    check = invoke("critic", """読み取り専用。元 Issue と再計画を独立に検証。AC、対象範囲、検査、
保護規則を維持し、原因に対し新しい有効な修正手順があれば clean。計画不備は revise、
人間の判断が必要な要件・権限の問題は escalated。{"status":"clean","report":"根拠"}。
""" + json.dumps(dict(issue=issue, reason=job["reason"], proposal=report), ensure_ascii=False))
    require(check["status"] in ("clean", "revise", "escalated") and check["report"].strip(), "再計画の批評不正")
    return ("clean", report) if check["status"] == "clean" else (check["status"], check["report"])
