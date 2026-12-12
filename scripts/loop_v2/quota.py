"""モデル選択と利用枠の監視。会話や認証情報は記録しない。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

ASTRA = "gpt-6.3-astra"
OPUS = "claude-opus-5-5"
STATE = Path.home() / ".local/state/novel-loop-v2"
CLAUDE = STATE / "claude.json"


class Stop(RuntimeError):
    pass


def percentage(value):
    if type(value) not in (int, float) or not 0 <= value <= 100:
        raise Stop("利用率が不正")
    return value


def peak(windows):
    values = []
    for used, reset in windows:
        if type(reset) not in (int, float) or not time.time() < reset < float("inf"):
            raise Stop("利用枠が期限切れ")
        values.append(percentage(used))
    if not values:
        raise Stop("利用枠が不明")
    return max(values)


def codex_usage(response):
    if response.get("ordinaryUsageAllowed") is False:
        raise Stop("Codex の通常利用不可")
    limits = (response.get("rateLimitsByLimitId") or {}).get("codex") or response["rateLimits"]
    if limits.get("rateLimitReachedType"):
        raise Stop("Codex 利用制限中")
    return peak((w["usedPercent"], w["resetsAt"]) for w in
                (limits.get("primary"), limits.get("secondary")) if w is not None)


def record_claude(data):
    if "rate_limits" in data:
        windows = {k: [w["used_percentage"], w["resets_at"]]
                   for k, w in data["rate_limits"].items() if w}
    else:
        info = data["rate_limit_info"]
        if info.get("status") == "rejected" or info.get("isUsingOverage"):
            raise Stop("Claude 利用制限中")
        windows = {k: [percentage(w["utilization"] * 100), w["resetsAt"]]
                   for k, w in (info.get("unifiedWindows") or {}).items()}
        if "utilization" in info:
            windows["current"] = [percentage(info["utilization"] * 100), info["resetsAt"]]
    used = peak(windows.values())
    CLAUDE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=CLAUDE.parent, delete=False) as f:
        json.dump(dict(time=time.time(), windows=windows), f)
    os.replace(f.name, CLAUDE)
    return used


def claude_available():
    try:
        data = json.loads(CLAUDE.read_text())
        windows = data["windows"]
        keys = {key.lower().replace("_", "") for key in windows}
        return (0 <= time.time() - data["time"] < 300
                and {"fivehour", "sevenday"} <= keys and peak(windows.values()) < 80)
    except (Stop, OSError, ValueError, TypeError, KeyError, AttributeError):
        return False


def select(role, preferred, codex, claude):
    if percentage(codex) >= 90:
        raise Stop("Codex 90% 到達。ループ停止")
    if claude and (role != "implement" or preferred == "claude"):
        return OPUS, "medium" if role == "implement" else "high"
    return ASTRA, "low" if role == "implement" else "high"


def eligible(models, effort):
    return any(m["model"] == ASTRA and any(e["reasoningEffort"] == effort
               for e in m["supportedReasoningEfforts"]) for m in models)


def rpc(server, request_id, method, params):
    print(json.dumps(dict(id=request_id, method=method, params=params)), file=server.stdin, flush=True)
    for line in server.stdout:
        reply = json.loads(line)
        if reply.get("id") == request_id:
            if "result" not in reply:
                raise Stop(method + " を取得できません")
            return reply["result"]
    raise Stop("Codex 応答なし")


def probe(effort="low"):
    try:
        result = subprocess.run([sys.executable, "-B", __file__, effort], capture_output=True,
                                text=True, timeout=20)
    except subprocess.TimeoutExpired:
        raise Stop("Codex 利用枠の照会がタイムアウト")
    if result.returncode:
        raise Stop(result.stdout.strip() or "Codex 確認失敗")
    return percentage(json.loads(result.stdout))


def check(effort):
    # low は常に必須。レビュー時には同じ一覧で high も確認する。
    required = {"low", effort}
    with subprocess.Popen(["codex", "app-server"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as server:
        try:
            rpc(server, 0, "initialize", {"clientInfo": {"name": "novel-loop", "version": "2"}})
            cursor = None
            request_id = 1
            while required:
                page = rpc(server, request_id, "model/list", {"cursor": cursor})
                request_id += 1
                required = {level for level in required if not eligible(page["data"], level)}
                cursor = page.get("nextCursor")
                if required and not cursor:
                    raise Stop(f"{ASTRA} {sorted(required)} を利用できません。代替モデルなし")
            return codex_usage(rpc(server, request_id, "account/rateLimits/read", {}))
        finally:
            server.terminate()


if __name__ == "__main__":
    try:
        if sys.argv[1] == "statusline":
            print(f"Claude {record_claude(json.load(sys.stdin)):.1f}%")
        else:
            print(check(sys.argv[1]))
    except (Stop, ValueError, KeyError, TypeError, OSError, AttributeError) as error:
        if sys.argv[1] == "statusline":
            CLAUDE.unlink(missing_ok=True)
        print(str(error) if isinstance(error, Stop) else "利用枠の確認失敗")
        sys.exit(1)
