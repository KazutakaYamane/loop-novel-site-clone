"""独立批評を経た App 発行 Issue と、PR が追加する要件追補を照合する。"""
import json
import re
import subprocess
import sys
from pathlib import Path

BOT = "loopnovlesiteclone[bot]"


def document(parent, definitions):
    if type(parent) is not int or parent <= 0 or not isinstance(definitions, list) or not 1 <= len(definitions) <= 6:
        raise ValueError("追補の調査元または件数が不正")
    lines = [f"# 調査 Issue #{parent} の受け入れ条件", ""]
    for i, text in enumerate(definitions, 1):
        if (not isinstance(text, str) or not 10 <= len(text.strip()) <= 500 or len(text.splitlines()) != 1
                or re.search(r"AC-F\d+-\d+|[<>\r\n]", text)):
            raise ValueError("追補の要件本文が不正")
        lines.append(f"- AC-F9{parent}-{i}: {text}")
    return f"docs/requirements/auto/{parent}.md", "\n".join(lines) + "\n"


def verify(base, issue):
    changed = subprocess.check_output(["git", "diff", "--no-renames", "--name-only", "-z",
                                       base + "...HEAD", "--", "docs/requirements/auto"]).decode().split("\0")[:-1]
    body = issue.get("body") or ""
    if not changed and '"supplement"' not in body:
        return ""
    if issue.get("user", {}).get("login") != BOT or "pull_request" in issue:
        raise ValueError("追補には GitHub App が発行した Issue が必要です")
    notes = json.loads(body.replace("\r", "").split("## Notes\n")[-1])
    spec = notes["supplement"]
    path, expected = document(spec["parent"], spec["definitions"])
    if changed != [path] or Path(path).is_symlink() or Path(path).read_bytes() != expected.encode():
        raise ValueError("追補が検証済み Issue と一致しません")
    if subprocess.run(["git", "cat-file", "-e", f"{base}:{path}"], stderr=subprocess.DEVNULL).returncode == 0:
        raise ValueError("既存の追補は変更できません")
    return expected


if __name__ == "__main__":
    source = Path(sys.argv[2])
    sys.stdout.write(verify(sys.argv[1], json.loads(source.read_text()) if source.exists() else {}))
