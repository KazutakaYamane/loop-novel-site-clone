"""モデルに渡す要件・調査先と失敗箇所を作業ツリーごとに抽出する。"""
import json
from pathlib import Path
import re
import subprocess

import fidelity
import github as hub
from plan import require


def clip(text, limit):
    return text if len(text) <= limit else text[:limit - 1] + "…"


LOCATION = re.compile(r"[\w./@\[\]-]+\.(?:php|[cm]?[jt]sx?|py|sh)(?::\d+|\(\d+)")
ERROR = re.compile(r"\b(?:fail(?:ed|ures?)?|errors?|exception|fatal|panic|expected|received|assertionerror|TS\d{4})\b|✗|×", re.I)


def excerpt(log, limit=1200):
    lines = []
    hits = []
    for raw in log.splitlines():
        text = re.sub(r"\x1b\[[0-9;]*m", "", raw)
        text = re.sub(r"^.*?\d{4}-\d\d-\d\dT[\d:.]+Z\s+", "", text).strip()
        if not text:
            continue
        if re.search(r"token|password|secret|authorization|private.key|cookie|bearer|github_pat_|gh[opsru]_", text, re.I):
            text = "[非表示]"
        if LOCATION.search(text) or ERROR.search(text):
            hits.append(len(lines))
        lines.append(clip(text, 260))
    # 長いスタックトレースでは先頭の失敗名と末尾の診断を優先する。
    selected = hits[:5] + hits[-2:] if hits else []
    indexes = list(dict.fromkeys(selected))
    for index in selected:
        indexes.extend(i for i in (index - 1, index + 1) if 0 <= i < len(lines))
    if not indexes:
        indexes = list(range(max(0, len(lines) - 5), len(lines)))
    kept = {}
    remaining = limit
    for i in indexes:
        if remaining <= 0:
            break
        if lines[i] not in kept:
            kept[lines[i]] = i, clip(lines[i], remaining)
            remaining -= len(kept[lines[i]][1]) + 1
    return "\n".join(value for _, value in sorted(kept.values()))


def matching_tests(ids):
    result = subprocess.run(
        ["git", "grep", "-l", "-E", "(" + "|".join(ids) + ")([^0-9]|$)", "--",
         "backend/tests", "frontend/**/*.test.*", "frontend/**/*.spec.*", "e2e/**/*.spec.*"],
        text=True, stdout=subprocess.PIPE, check=False)
    require(result.returncode in (0, 1), "関連テストの検索に失敗")
    return result.stdout.splitlines()


def guide(issue, base):
    ac = issue["ac"]
    refs = set(issue["refs"])
    related = {"AC-" + key for key, screens in fidelity.MANDATORY.items() if refs.intersection(screens)} - set(ac)
    spec = Path("docs/requirements.md").read_text()
    definitions = {m[1]: f"{i} {line}" for i, line in enumerate(spec.splitlines(), 1)
                   if (m := re.match(r"^- (AC-F\d+-\d+)", line))}
    require(set(ac) <= definitions.keys(), "作業ツリーの正式 AC が不足")
    ids = set(ac) | related
    notes = sorted({x["notes"] for x in json.loads(fidelity.CATALOG.read_text())["images"]
                    if x["screen"] in refs})
    adrs = []
    for path in sorted(Path("docs/adr").glob("[0-9]*.md")):
        content = path.read_text()
        if ids.intersection(re.findall(r"AC-F\d+-\d+", content)) or any(
                name in content for name in issue["files"] if not name.endswith("/**")):
            adrs.append(path.name)
    changes = hub.git("diff", "--name-only", base + "...HEAD").splitlines()
    tests = matching_tests(ac)
    if related and len(tests) < 8:
        tests += sorted(set(matching_tests(sorted(related))) - set(tests))
    sources = [f for f in issue["files"] if f.startswith(("frontend/", "backend/"))]
    siblings = set()
    for source in sources:
        path = Path(source.removesuffix("/**"))
        folder = path if source.endswith("/**") else path.parent
        if folder.is_dir() and not folder.is_symlink():
            siblings.update(str(f) for f in folder.iterdir() if f.is_file() and not f.is_symlink()
                            and f.suffix in {".php", ".ts", ".tsx", ".css"}
                            and ".test." not in f.name and ".spec." not in f.name)
    siblings = sorted(siblings - set(sources))
    tests.sort(key=lambda test: not any(Path(test).parent == Path(f).parent for f in sources))
    return dict(requirements=[definitions[k] for k in ac],
                related=sorted(related), notes=notes, nearby=siblings[:6],
                adr=adrs[:6], tests=tests[:8], changed=changes[:12],
                more=len(siblings) > 6 or len(adrs) > 6 or len(tests) > 8 or len(changes) > 12)


def repair(job):
    checks = job.get("diagnostics", [])
    if not checks:
        return job.get("links", []) if "diagnostics" not in job else []
    locations = {m[0].split(":")[0].split("(")[0] for check in checks
                 for m in LOCATION.finditer(check["excerpt"])}
    files = hub.git("diff", "--name-only", job["base"] + "...HEAD").splitlines()
    matched = [f for f in files if any(f == loc or f.endswith("/" + loc)
                                      or loc.endswith("/" + f) for loc in locations)]
    # パッチ本体には自由入力や認証情報が含まれ得るので、変更行の範囲だけを渡す。
    hunks = {}
    for path in matched[:3]:
        diff = hub.git("--literal-pathspecs", "diff", "-U0", job["base"] + "...HEAD", "--", path)
        hunks[path] = re.findall(r"^@@ ([-+0-9, ]+) @@", diff, re.M)[:6]
    return dict(failed=checks, changed_lines=hunks, failed_head=job.get("published"))
