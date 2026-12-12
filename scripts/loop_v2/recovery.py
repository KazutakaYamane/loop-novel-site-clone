"""比較の進捗と復旧方針。再試行の判定は合格判定から独立させる。"""
import os
import subprocess

import github as hub
from plan import require


GUIDANCE = """
revise では report に加え、差異のある画面ごとに visuals に現状、参照、修正箇所を書く。
位置・寸法の差は targets にも記載する。例 {"login-pc":{"#title":{"x":120,"y":250}}}。
画像キーとセレクタは下記の実測値と同じものを使い、値は参照画像換算の CSS px。
読み取れない値は省略。数値は進捗判定専用。改善中でも差異があれば revise を返す。
"""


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
