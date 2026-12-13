"""GitHub App でのみ Issue と PR を操作する。"""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys

from agents import POLICY, ROOT
from plan import require

REQUIRED = {"CI": {"backend", "frontend", "e2e", "mutation", "visual", "guard"},
            "AC coverage": {"ac-coverage", "guard"}, "Guard": {"guard"}}


def shell(*args, stdin=None):
    return subprocess.run(args, check=True, input=stdin, stdout=subprocess.PIPE,
                          text=True, timeout=180).stdout.strip()


def git(*args):
    return shell("git", *args)


def gh(*args):
    return shell(str(POLICY / "bin/gh"), *args)


def login(state):
    checks = re.search(r'^REQUIRED_CHECKS="([^"]+)"', (POLICY / "config").read_text(), re.M)
    require(checks and set(checks[1].split()) == set.union(*REQUIRED.values()), "必須チェック不一致")
    require(git("remote", "get-url", "--push", "origin").removesuffix(".git")
            == "https://github.com/KazutakaYamane/loop-novel-site-clone", "HTTPS origin を確認してください")
    key = os.environ.get("LOOP_APP_KEY_FILE") or str(ROOT.parent / (ROOT.name + ".loop") / "app-key.pem")
    for name in ("GH_TOKEN", "GITHUB_TOKEN", "GH_REPO", "GH_HOST", "GH_ENTERPRISE_TOKEN",
                 "GITHUB_ENTERPRISE_TOKEN", "GIT_ASKPASS"):
        os.environ.pop(name, None)
    auth = [sys.executable, "-I", str(POLICY / "app_token.py")]
    os.environ.pop("LOOP_GITHUB_API", None)
    os.environ.update(LOOP_APP_REPO="KazutakaYamane/loop-novel-site-clone", LOOP_APPROVED_TESTS="", LOOP_APP_ID="5946117", LOOP_APP_KEY_FILE=key, LOOP_REAL_GH=shutil.which("gh"),
                      LOOP_APP_TOKEN_CACHE=str(state / "token.json"), GH_CONFIG_DIR=str(state / "gh"),
                      PATH=str(POLICY / "bin") + os.pathsep + os.environ["PATH"],
                      LOOP_MODE="normal", LOOP_REPO_ROOT=str(ROOT), LOOP_WT_DIR=str(state / "trees"),
                      LOOP_DEFAULT_REF="origin/main", GIT_TERMINAL_PROMPT="0", GIT_CONFIG_COUNT="2",
                      GIT_CONFIG_KEY_0="credential.https://github.com.helper", GIT_CONFIG_VALUE_0="",
                      GIT_CONFIG_KEY_1="credential.https://github.com.helper",
                      GIT_CONFIG_VALUE_1="!" + shlex.join([*auth, "credential"]))
    _, name, email = shell(*auth, "identity").splitlines()
    os.environ.update(LOOP_BOT=name, GIT_AUTHOR_NAME=name, GIT_AUTHOR_EMAIL=email,
                      GIT_COMMITTER_NAME=name, GIT_COMMITTER_EMAIL=email)


def issues(since=None):
    endpoint = "repos/{owner}/{repo}/issues?state=all&per_page=100"
    if since:
        endpoint += "&since=" + since
    pages = json.loads(gh("api", "--paginate", "--slurp", endpoint))
    return {i["number"]: i for page in pages for i in page if "pull_request" not in i}


def issue(number):
    return json.loads(gh("api", "repos/{owner}/{repo}/issues/" + str(number)))


def labels(issue):
    return {x["name"] for x in issue["labels"]}


def relabel(number, old, new):
    gh("issue", "edit", str(number), "--remove-label", old, "--add-label", new)


def pr(branch):
    rows = json.loads(gh("pr", "list", "--head", branch, "--base", "main", "--state", "all",
                         "--json", "number,state,headRefOid,baseRefOid,body,statusCheckRollup,mergeStateStatus,isCrossRepository"))
    require(len(rows) <= 1 and not any(r["isCrossRepository"] for r in rows), "PR を一意に特定できません")
    return rows[0] if rows else None


def current(checks):
    # PR 本文の更新などで同じ検査が再起動すると、concurrency が先の実行を取り消し、両方が一覧に残る。
    def replaced(job):
        return job.get("conclusion") == "CANCELLED" and job.get("startedAt") and any(
            (other.get("workflowName"), other.get("name")) == (job.get("workflowName"), job.get("name"))
            and (other.get("startedAt") or "") > job["startedAt"] for other in checks)
    return [job for job in checks if not replaced(job)]


def verdict(row, reviewed):
    require(row and reviewed and row["headRefOid"] == reviewed, "レビュー済み SHA 不一致")
    require(row["state"] == "OPEN", "PR は open ではありません")
    expected = {(w, name) for w, names in REQUIRED.items() for name in names}
    found = set()
    failed = []
    for job in current(row["statusCheckRollup"] or []):
        key = job.get("workflowName"), job.get("name")
        if key not in expected:
            continue
        if job["status"] != "COMPLETED":
            return "wait", []
        found.add(key)
        if job["conclusion"] != "SUCCESS":
            failed.append(job)
    if failed:
        return "failed", failed
    if found != expected or row["mergeStateStatus"] != "CLEAN":
        return "wait", []
    return "green", []


def evidence(row, ui):
    urls = set()
    artifacts = {}
    for job in current(row["statusCheckRollup"]):
        # AC coverage は PR 本文の編集でも起動する。載せると本文の更新と再実行が終わらなくなる。
        if job.get("workflowName") not in REQUIRED.keys() - {"AC coverage"}:
            continue
        url = job["detailsUrl"].split("/job/")[0]
        urls.add(url)
        if ui and job.get("name") in ("visual", "e2e"):
            run = int(url.rsplit("/", 1)[1])
            data = json.loads(gh("api", f"repos/{{owner}}/{{repo}}/actions/runs/{run}/artifacts"))
            for item in data["artifacts"]:
                if item["name"].startswith("playwright-") and not item["expired"]:
                    artifacts[item["name"]] = url + "/artifacts/" + str(item["id"])
    require(not ui or {"playwright-e2e", "playwright-visual"} <= artifacts.keys(), "画面成果物不足")
    return "\n".join(sorted(urls)), "\n".join(artifacts.values()) or "対象外"


def description(issue, result, review, ci="未確認", artifacts="未確認"):
    coverage = result["tests"]
    require(set(coverage) == set(issue["ac"]) and all(v.strip() for v in coverage.values()), "AC 対応不足")
    table = "\n".join(f"| {ac} | {coverage[ac]} |" for ac in issue["ac"])
    template = (ROOT / ".github/pull_request_template.md").read_text()
    text = re.sub(r"<!--.*?-->", "", template, flags=re.S)
    text = text.replace("Closes #", f'Closes #{issue["id"]}').replace("AC: ", "AC: " + ", ".join(issue["ac"]))
    text = text.replace("|---|---|", "|---|---|\n" + table)
    text = text.replace("## CI", "## CI\n\n" + ci).replace("## Playwright の記録(UI を変えたとき)",
            "## Playwright の記録(UI を変えたとき)\n\n" + artifacts)
    return text.strip() + "\n\n" + result["docs"] + "\n\n## Review\n\n" + review
