"""モデル選択と利用枠の監視。会話や認証情報は記録しない。"""
import datetime
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

CODEX_FLAGS = ("--disable", "apps", "--disable", "plugins")
CODEX_SERVER = ("codex", *CODEX_FLAGS, "app-server")
ASTRA = "gpt-6.3-astra"
OPUS = "claude-opus-5-5"
STATE = Path.home() / ".local/state/novel-loop-v2"
CLAUDE = STATE / "claude.json"
CLAUDE_VALID_SECONDS = 300
# 実行中の照会が一時的に失敗しても、期限切れまでに再試行できるよう早めに更新する。
CLAUDE_REFRESH_SECONDS = 120


class Stop(RuntimeError):
    pass


class CodexUnavailable(Stop):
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
    # 単一枠だけの通知では他の枠の有効期限を延長しない。
    if not {"fivehour", "sevenday"} <= {k.lower().replace("_", "") for k in windows}:
        used = peak(windows.values()) if windows else 0
        if used >= 80:
            store_claude(windows)
        return used
    return store_claude(windows)


def store_claude(windows):
    used = peak(windows.values())
    CLAUDE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=CLAUDE.parent, delete=False) as f:
        json.dump(dict(time=time.time(), windows=windows), f)
    os.replace(f.name, CLAUDE)
    return used


def claude_windows(limits):
    windows = {}
    for key in ("five_hour", "seven_day", "seven_day_opus"):
        window = limits.get(key)
        if not window:
            continue
        used, reset = window["utilization"], window["resets_at"]
        if reset is not None:
            reset = datetime.datetime.fromisoformat(reset).timestamp()
        elif used == 0:
            # 枠は最初の利用で始まるため、未使用の間はリセット時刻がない。
            reset = time.time() + CLAUDE_VALID_SECONDS
        windows[key] = [used, reset]
    return windows


def refresh_claude():
    """モデルを呼ばずに Claude CLI へ使用率を照会し、キャッシュを更新する。"""
    request = dict(type="control_request", request_id="usage", request=dict(subtype="get_usage"))
    result = subprocess.run(
        ["claude", "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
         "--no-session-persistence", "--setting-sources", "", "--strict-mcp-config"],
        input=json.dumps(request) + "\n", capture_output=True, text=True, timeout=20)
    for line in result.stdout.splitlines():
        event = json.loads(line)
        if event.get("type") == "control_response" and event["response"]["request_id"] == "usage":
            response = event["response"]["response"]
            if response.get("rate_limits_available") is False:
                raise Stop("Claude 利用枠を取得できません")
            windows = claude_windows(response["rate_limits"])
            if not {"five_hour", "seven_day"} <= windows.keys() and peak(windows.values()) < 80:
                raise Stop("Claude の利用枠が不足")
            store_claude(windows)
            return
    raise Stop("Claude 応答なし")


def claude_status():
    """選択・監視・起動診断で同じ判定を使う。"""
    try:
        data = json.loads(CLAUDE.read_text())
        windows = {k.lower().replace("_", ""): v for k, v in data["windows"].items()}
        age = time.time() - data["time"]
        if not 0 <= age < CLAUDE_VALID_SECONDS:
            raise Stop("Claude 使用率の期限切れ")
        used = peak(windows.values())
        complete = {"fivehour", "sevenday"} <= windows.keys()
        if used >= 80:
            reason = "Claude 上限到達（80%以上）"
        elif not complete:
            reason = "Claude 取得失敗（片方の枠が未確認）"
        else:
            reason = "Claude 利用可"
        return dict(available=complete and used < 80, reason=reason, time=data["time"],
                    windows=[windows.get(key) for key in ("fivehour", "sevenday", "sevendayopus")],
                    refresh=age >= CLAUDE_REFRESH_SECONDS or (not complete and used < 80))
    except (Stop, OSError, ValueError, TypeError, KeyError, AttributeError):
        return dict(available=False, reason="Claude 取得失敗・有効な値なし", time=None, windows=[], refresh=True)


def claude_decision():
    state = claude_status()
    if not state["refresh"]:
        return state
    try:
        CLAUDE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with CLAUDE.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            state = claude_status()
            if state["refresh"]:
                refresh_claude()
    except (Stop, OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError) as error:
        print("Claude の使用率を照会できません", type(error).__name__, file=sys.stderr, flush=True)
        state = claude_status()
        if state["time"]:
            state["reason"] += "（再照会失敗・有効な前回値）"
        return state
    return claude_status()


def claude_available():
    return claude_decision()["available"]


def selection_reason(role, preferred, status):
    if role == "implement" and preferred != "claude":
        return "実装担当設定で Codex を選択"
    if not status["available"]:
        return status["reason"] + "のため Codex に切替"
    return "Claude 優先設定" if role == "implement" else "計画・レビューは Claude 優先"


def select(role, preferred, codex, claude):
    if percentage(codex) >= 90:
        raise CodexUnavailable("Codex 90% 到達。ループ停止")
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
        return _probe(effort)
    except (Stop, OSError, ValueError) as error:
        raise CodexUnavailable(str(error)) from error


def _probe(effort):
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
    with subprocess.Popen(CODEX_SERVER, stdin=subprocess.PIPE,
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
