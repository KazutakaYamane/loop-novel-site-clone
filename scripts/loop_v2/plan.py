"""正式な AC、依存関係、参照画像と変更予定パスを検査する。"""
from collections import Counter
from graphlib import TopologicalSorter, CycleError
import hashlib
import json
from pathlib import Path
import re

from agents import ROOT
from quota import Stop


def require(ok, reason):
    if not ok:
        raise Stop(reason)


def references():
    data = json.loads((ROOT / "docs/loop-v2/references.json").read_text())
    screens = {}
    for row in data["images"]:
        base = ROOT / data["root"]
        image = base / row["file"]
        require(hashlib.sha256(image.read_bytes()).hexdigest() == row["sha256"]
                and image.name in (base / row["notes"]).read_text(), image.name)
        screens.setdefault(row["screen"], set()).add(row["device"])
    require(all(v == {"pc", "sp"} for v in screens.values()), "参照の片幅が不足")
    return sorted(screens)


def requirements(root):
    return "\n".join(p.read_text() for p in [root / "docs/requirements.md",
                         *sorted((root / "docs/requirements/auto").glob("*.md"))])


def criteria():
    entries = re.findall(r"^- (AC-F\d+-\d+)", requirements(ROOT), re.M)
    require(entries and len(entries) == len(set(entries)), "要件書の AC が空または重複")
    return set(entries)


def overlap(a, b):
    shared = ("README.md", "backend/AGENTS.md", "frontend/AGENTS.md", "backend/routes/api.php")
    directories = ("docs/adr/", "docs/harness/", "docs/kakuyomu-reference/", "backend/database/migrations/")
    if a in shared or b in shared or a.startswith(directories) or b.startswith(directories):
        return False
    return a == b or any(x.endswith("/**") and y.startswith(x[:-2]) for x, y in ((a, b), (b, a)))


def valid_path(path):
    if not isinstance(path, str) or not path or path == "." or str(Path(path)) != path:
        return False
    literal = path.removesuffix("/**")
    parts = Path(literal).parts
    if Path(path).is_absolute() or ".." in parts or re.search(r"[?*\s\\\x00]", literal):
        return False
    # 新規ファイルでも [id] などのルート部分だけは既存ディレクトリに限定する。
    for i, part in enumerate(parts):
        if "[" not in part and "]" not in part:
            continue
        if parts[:2] != ("frontend", "app") or not re.fullmatch(r"\[[a-zA-Z_][a-zA-Z_0-9]*\]", part):
            return False
        if not ROOT.joinpath(*parts[:i+1]).is_dir():
            return False
    return True


def validate(rows, expected, refs, closed=(), *, before_grouping=False):
    ids = {r["id"] for r in rows}
    require(len(ids) == len(rows) and not ids.intersection(closed), "Issue ID 重複")
    require(Counter(ac for r in rows for ac in r["ac"]) == Counter(expected), "AC 重複、欠落または未承認")
    graph = {}
    for r in rows:
        require(type(r["id"]) is int and r["id"] > 0 and 1 <= len(r["ac"]) <= 6
                and r["files"] and r["scope"].strip() and r["title"].strip(), "Issue 書式不正")
        require(set(r["refs"]) <= set(refs) and (not r["ui"] or r["refs"]), "参照不足")
        for path in r["files"]:
            require(valid_path(path), "対象パス不正")
        require(set(r["depends"]) <= ids.union(closed), "依存先不明")
        graph[r["id"]] = set(r["depends"]) - set(closed)
    try:
        order = list(TopologicalSorter(graph).static_order())
    except CycleError:
        raise Stop("依存循環")
    by_id = {r["id"]: r for r in rows}
    if before_grouping:
        # 同じ編集先の小変更をまとめた後、最終案で全ファイルの競合を検査する。
        return [by_id[k] for k in order]
    ancestors = {}
    for key in order:
        deps = graph[key]
        ancestors[key] = deps.union(*(ancestors[k] for k in deps))
        for prev in ancestors.keys() - ancestors[key] - {key}:
            require(not any(overlap(a, b) for a in by_id[key]["files"] for b in by_id[prev]["files"]),
                    f"変更パス競合 {key} {prev}")
    return [by_id[k] for k in order]


def body(row, mapping):
    def bullets(values):
        return "\n".join("- " + v for v in values) or "- なし"
    sections = {"AC": bullets(row["ac"]), "Depends on": bullets(["#" + str(mapping[n]) for n in row["depends"]]),
                "Likely files": bullets(row["files"]), "Scope": row["scope"],
                "Out of scope": row["exclude"], "Notes": json.dumps({k: row[k] for k in ("refs", "ui", "supplement") if k in row}, ensure_ascii=False)}
    return "\n\n".join(f"## {key}\n\n{value}" for key, value in sections.items())


def parse(issue):
    text = re.sub(r"<!--.*?-->", "", issue["body"].replace("\r", ""), flags=re.S)
    parts = re.split(r"^## (.+?)[ \t]*$", text, flags=re.M)
    require(parts[1::2] == ["AC", "Depends on", "Likely files", "Scope", "Out of scope", "Notes"],
            "Issue テンプレートの見出しが不正")
    sections = dict(zip(parts[1::2], parts[2::2], strict=True))
    def items(name):
        return [s.strip().strip(chr(96)) for s in re.findall(r"^- (.+)$", sections[name], re.M)
                if s.strip() != "なし"]
    notes = json.loads(sections["Notes"].strip())
    require(isinstance(notes, dict) and isinstance(notes.get("refs"), list)
            and all(isinstance(name, str) for name in notes["refs"])
            and type(notes.get("ui")) is bool, "Notes の refs と ui が不正")
    require(sections["Out of scope"].strip(), "対象外を明記してください")
    return dict(id=issue["number"], title=issue["title"], ac=items("AC"),
                depends=[int(v.removeprefix("#")) for v in items("Depends on")],
                files=items("Likely files"), scope=sections["Scope"].strip(),
                exclude=sections["Out of scope"].strip(), refs=notes["refs"], ui=notes["ui"],
                **({"supplement": notes["supplement"]} if "supplement" in notes else {}))


def consolidate(rows):
    """同じ操作として明示された小さな未発行案をまとめる。"""
    groups = {}
    output = []
    aliases = {}
    for draft in rows:
        row = draft.copy()
        group = row.pop("small_group", None)
        require(isinstance(row.get("exclude"), str) and row["exclude"].strip(), "対象外を明記してください")
        deps = {aliases.get(n, n) for n in row["depends"]}
        row["depends"] = sorted(deps)
        key = None
        if (isinstance(group, str) and group.strip() and len(row["ac"]) <= 2
                and 0 < len(row["files"]) <= 6
                and not any("/migrations/" in f or f.endswith("/**") for f in row["files"])):
            features = {ac.rsplit("-", 1)[0] for ac in row["ac"]}
            if len(features) == 1:
                key = (group.strip(), features.pop(), row["ui"], frozenset(row["refs"]), row["exclude"])
        previous = groups.get(key)
        if previous and (deps - {previous["id"]} == set(previous["depends"])
                         and len(previous["ac"]) + len(row["ac"]) <= 6
                         and len(set(previous["files"] + row["files"])) <= 8
                         and ((row["ui"] and row["refs"]) or any(overlap(a, b) for a in previous["files"] for b in row["files"]))):
            aliases[row["id"]] = previous["id"]
            previous["title"] = "・".join(dict.fromkeys([previous["title"], row["title"]]))
            previous["ac"] = previous["ac"] + row["ac"]
            previous["files"] = list(dict.fromkeys(previous["files"] + row["files"]))
            previous["scope"] += "\n\n" + row["scope"]
        else:
            output.append(row)
            if key:
                groups[key] = row
    return output
