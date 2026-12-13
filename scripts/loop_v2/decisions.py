"""判断に必要な情報を、作業報告の長さに依存せず表示する。"""
import hashlib
import json
import re

PROMPT = """
status が decision または escalated の場合だけ、report と同じ階層の decision キーに次の形式の値を入れる。
{"question":"利用者が決めることを質問文で","why":"現状と進めない理由","options":[{"label":"方針","effect":"選んだ場合の具体的な挙動と影響"}]}
選択肢は独立した2〜3案を推奨順に書く。承認範囲を広げない。コマンド、HTML、秘密、ログは含めない。
"""


def text(value, limit):
    return (isinstance(value, str) and 0 < len(value.strip()) <= limit
            and not re.search(r"[<>\x00-\x1f\u202a-\u202e\u2066-\u2069]", value))


def structured(value):
    if not isinstance(value, dict) or not text(value.get("question"), 180) or not text(value.get("why"), 360):
        return
    options = value.get("options")
    if not isinstance(options, list) or not 2 <= len(options) <= 3:
        return
    if not all(isinstance(o, dict) and text(o.get("label"), 80) and text(o.get("effect"), 300) for o in options):
        return
    if len({o["label"].strip() for o in options}) != len(options):
        return
    return dict(question=value["question"], why=value["why"],
                options=[dict(label=o["label"], effect=o["effect"]) for o in options])


def describe(row, report):
    if row.get("isolated"):
        return dict(question="中断した作業の状態を確認してください", why=row["action"], options=[
            dict(label="状態を照合する", effect="保存コミットとリモートを調べ、安全に復旧できるか確認します。"),
            dict(label="隔離を維持", effect="この作業を止めたまま、独立した作業を続けます。")])
    if row.get("phase") == "replan" or "loop:replan" in row.get("tags", []):
        return dict(question="作業をどう分け直しますか？", why=row["action"], options=[
            dict(label="分割案を作る", effect="要件と予算を維持し、依存関係と作業範囲を再検証します。"),
            dict(label="保留する", effect="分割を見送り、この作業を保留します。")])
    request = report.partition("<!-- loop:test-change-request -->")[2].strip().split("\n\n")[0]
    if request:
        return dict(question="申請された既存テストの変更を認めますか？",
                    why="既存テストの変更にはファイル単位の許可が必要です。対象と変更理由を確認してください。",
                    request=request, options=[
                        dict(label="申請範囲だけ承認", effect="今回の PR に限り、下記ファイルの申請箇所だけ変更して再開します。"),
                        dict(label="変更せずに進める", effect="申請を認めず、既存テストを維持できる別案を検討します。")])
    details = structured(row.get("decision"))
    if details:
        return details
    if "public-work-detail" in report and "タブ切替" in report and "計測" in report:
        return dict(question="スマホで「詳細」を開いてから、作品情報を計測してよいですか？",
                    why="現在は目次と詳細を縦に並べ、両方を表示したまま計測します。本家と同じタブ式にすると、初期表示では詳細が隠れて計測できません。",
                    options=[
                        dict(label="タブ式に合わせて計測する", effect="初期表示は目次にし、詳細の計測前に「詳細」を選びます。計測手順を整えてからタブ切替だけを再調査します。"),
                        dict(label="タブ化を見送る", effect="現状の縦並びを維持し、この候補を保留します。既存の前後移動と目次復帰は変更しません。")])
    reason = report.strip() or row["action"]
    return dict(question="次の対応を選んでください", why=reason[-320:], options=[
        dict(label="既存の条件で再検討", effect="新しい権限を与えず、既存の要件と資料の範囲で別案を検討します。"),
        dict(label="保留する", effect="この件は進めず、ほかの独立した作業を続けます。")])


def card(row, report):
    value = describe(row, report)
    value.update(detail=report, title=row.get("title", ""))
    key = [row["id"], row.get("phase"), row.get("research"), row.get("revision"), value]
    value["key"] = hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()
    return value
