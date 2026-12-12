"""参照とローカルの計測を、同一コミットの機能レビューに結び付ける。"""
import base64
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import subprocess

from agents import ROOT
from plan import references, require

HERE = Path(__file__).resolve().parent
TARGETS = json.loads((HERE / "targets.json").read_text())
SOURCES = ROOT / "docs/kakuyomu-reference"
CATALOG = ROOT / "docs/loop-v2/references.json"
DEVICES = ("pc", "sp")
MANDATORY = {
    "F1-5": ["login"], "F1-6": ["layout-header", "login"],
    "F2-1": ["layout-header"], "F2-5": ["episode-editor"],
    "F3-1": ["workspace-works"], "F3-2": ["work-settings"], "F3-3": ["work-settings"],
    "F4-1": ["episode-editor"], "F4-2": ["episode-editor"], "F4-8": ["workspace-episodes"],
    "F6-1": ["public-work", "public-work-detail"], "F6-2": ["reading-preview"],
    "F6-4": ["missing-page"], "F6-5": ["reading-preview"],
    "F7-1": ["new-arrivals"], "F7-2": ["new-arrivals", "public-work"],
    "F9-4": ["session-notice"],
    "F10-1": ["login"], "F10-2": ["work-settings"],
}


def needed(row):
    screens = set()
    for ac in row["ac"]:
        screens.update(MANDATORY.get(ac.removeprefix("AC-"), []))
        if ac.startswith("AC-F5-") and ac != "AC-F5-17":
            screens.add("reading-preview")
    return screens


def validate(row):
    require(type(row["ui"]) is bool, "ui は真偽値で指定")
    screens = set(row["refs"])
    required = needed(row)
    require(not required or row["ui"], "画面に関わる AC を UI 対象に含める")
    require(required <= screens, "必要な参照が不足 " + str(sorted(required - screens)))
    if row["ui"]:
        require(screens and screens <= TARGETS.keys(), "両幅で計測可能な画面が必要 " + str(sorted(screens - TARGETS.keys())))


def signature():
    paths = [CATALOG, HERE / "targets.json", HERE / "measure.cjs", HERE / "fidelity.py",
             ROOT / "docs/requirements.md", *sorted((ROOT / "docs/requirements/auto").glob("*.md")), *sorted(SOURCES.glob("*.md")),
             *sorted(SOURCES.rglob("*.png"))]
    stamps = []
    for path in paths:
        info = path.stat()
        stamps.append((path, info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
    return _signature(tuple(stamps))


@lru_cache(maxsize=1)
def _signature(stamps):
    # 監視プロセスと fork した子で共有し、参照が変更されたら台帳を再照合する。
    refs = references()
    require(TARGETS.keys() <= set(refs), "画像台帳と計測対象が不一致")
    paths = [p for p, *_ in stamps if p.suffix != ".png" or p.parent == SOURCES / "2026-12-12"]
    return hashlib.sha256(b"".join(hashlib.sha256(p.read_bytes()).digest() for p in paths)).hexdigest()


def compare(screen, device, values):
    errors = []
    for selector, properties in TARGETS[screen].items():
        measured = values.get(selector, {})
        if measured.get("visible") is not True:
            errors.append(f"{selector} 非表示")
        for key, expected in properties.items():
            target = expected[DEVICES.index(device)] if isinstance(expected, list) else expected
            actual = measured.get(key)
            tolerance = 0.5 if key in ("font", "line") else 0 if key == "weight" else 2
            if isinstance(target, str):
                ok = actual == target
            else:
                ok = type(actual) in (int, float) and abs(actual - target) <= tolerance
            if not ok:
                errors.append(f"{selector} {key} 実測={actual} 参照={target}")
    return errors


def measure(screens, directory):
    directory.mkdir(parents=True, exist_ok=True)
    selectors = {name: list(TARGETS[name]) for name in sorted(set(screens))}
    result = subprocess.run(["docker", "compose", "run", "--rm", "--no-deps", "-T", "e2e",
                             "node", "-", json.dumps(selectors)], input=(HERE / "measure.cjs").read_text(),
                            text=True, stdout=subprocess.PIPE, timeout=120 + len(selectors) * 150, check=True)
    images = {}
    errors = []
    expected = {f"{s}-{d}" for s in selectors for d in DEVICES}
    for line in result.stdout.splitlines():
        row = json.loads(line)
        screen, device = row["screen"], row["device"]
        key = f"{screen}-{device}"
        require(key in expected, "計測応答が重複または未登録")
        expected.remove(key)
        if "error" in row:
            errors.append(key + " " + row["error"])
            continue
        image = directory / (key + ".png")
        image.write_bytes(base64.b64decode(row["png"], validate=True))
        images[key] = dict(local=str(image), reference=str(SOURCES / image.name),
                           measurements=row["values"], sha256=hashlib.sha256(image.read_bytes()).hexdigest())
        errors.extend(key + " " + msg for msg in compare(screen, device, row["values"]))
    require(not expected, "計測応答不足 " + str(expected))
    report = dict(images=images, differences=errors)
    (directory / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def check_features(issue, directory):
    tagged = set()
    for spec in Path("e2e/tests").rglob("*.spec.*"):
        tagged.update(re.findall(r"@(AC-F\d+-\d+)\b", spec.read_text()))
    selected = sorted(tagged.intersection(issue["ac"]))
    if not selected:
        # ブラウザで確認できない AC は独立レビューと CI のタグ検査で扱う。
        return []
    directory.mkdir(parents=True, exist_ok=True)
    pattern = "@(?:" + "|".join(selected) + r")(?!\d)"
    log = directory / "playwright.log"
    with log.open("w") as out:
        result = subprocess.run(["scripts/e2e.sh", "--project=dev", "--grep", pattern],
                                stdout=out, stderr=subprocess.STDOUT, timeout=1200)
    if result.returncode:
        return ["対象 AC の E2E 失敗 " + ", ".join(selected) + " ログ " + str(log)]
    return []


def review_prompt(issue, head, images, base, decisions, tests):
    pairs = {key: {k: pair[k] for k in ("reference", "local")} for key, pair in images.items()}
    return """該当する画面計測とブラウザ試験は制御器が実施済み。ブラウザ試験のない AC は理由と代替試験の妥当性を確認。同じ検査を再実行せず、
試験の内容、数値化されていない画面差分、操作の意味を確認する。
docs/kakuyomu-reference/features.md、採取メモ、正式要件、Issue、差分、AC タグ付き試験を読む。
全 AC で本家の操作・遷移・状態・拒否時の挙動と実装の対応を確認する。UI は全画像ペアを
実際に確認する。添付順は images の各キーにつき参照、ローカルの順。配置、余白、部品、文字組、折返し、操作導線を別々に比較。マスクは空白の仕様にしない。
課金・運営・個人情報設定を除き、正式要件で指定された相違（デモ認証等）だけ理由付きで認める。
未確認、資料不足、要件や ADR の衝突は escalated、分割不備は replan、修正可能な差異は revise。
差異を見落としたまま clean にしない。clean の場合は全 AC を features、全画像キーを visuals に
それぞれ具体的根拠付きで記載する。画像がない場合の visuals は空オブジェクト。
{"status":"clean","features":{"AC-F1-1":"操作・実装箇所・試験根拠"},"visuals":{"login-pc":"比較内容"},"report":"まとめと差分"}
""" + json.dumps(dict(issue=issue, base=base, head=head, decisions=decisions, tests=tests,
                      images=pairs), ensure_ascii=False, separators=(",", ":"))


def certify(job, issue, result, images, head, source):
    require(result["status"] == "clean" and result["report"].strip(), "独立比較が未完了")
    for group, required in (("features", issue["ac"]), ("visuals", images)):
        notes = result[group]
        require(isinstance(notes, dict) and set(notes) == set(required)
                and all(isinstance(note, str) and note.strip() for note in notes.values()), "比較記録不足 " + group)
    job["comparison"] = dict(head=head, source=source, result=result,
                             images={k: (v["local"], v["sha256"]) for k, v in images.items()})


def verify(job, issue, head):
    certificate = job.get("comparison", {})
    require(certificate.get("head") == head and certificate.get("source") == signature(),
            "比較以降の変更または比較未実施")
    expected = {f"{s}-{d}" for s in issue["refs"] for d in DEVICES} if issue["ui"] else set()
    require(set(certificate["images"]) == expected, "比較画像が不足")
    for path, digest in certificate["images"].values():
        require(hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest, "比較画像の変更")
    result = certificate["result"]
    return "\n".join([f"本家比較 `{head}`", result["report"],
                      *(f"- {k}  {v}" for k, v in {**result["features"], **result["visuals"]}.items())])


def implementation_images(issue, job):
    pairs = {f"{screen}-{device}": SOURCES / f"{screen}-{device}.png"
             for screen in dict.fromkeys(issue["refs"]) for device in DEVICES} if issue["ui"] else {}
    if not pairs or not job.get("result"):
        return pairs
    # 計測器が特定した画面・幅だけを再送する。自然言語のレビュー指摘は推測しない。
    if job.get("measurement_keys"):
        selected = set(job["measurement_keys"])
        if selected <= pairs.keys():
            return {k: v for k, v in pairs.items() if k in selected}
    checks = job.get("diagnostics", [])
    if checks and all(c["name"] in {"backend", "guard", "ac-coverage"} for c in checks):
        return {}
    return pairs
