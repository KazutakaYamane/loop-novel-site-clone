"""CLI を別プロセス群で動かし、使用率と実行予算を監視する。"""
import json
import os
from pathlib import Path
import queue
import shlex
import signal
import subprocess
import sys
import threading
import time

import quota
from quota import Stop

ROOT = Path(__file__).resolve().parents[2]
POLICY = ROOT / "scripts/loop"
# Claude Opus 5.5 の100万トークン当たりの USD。キャッシュの書き込みは CLI が使う1時間保持の単価。
# https://platform.claude.com/docs/en/about-claude/pricing
PRICES = dict(input_tokens=4, output_tokens=20, cache_creation_input_tokens=8, cache_read_input_tokens=0.2)
# stream-json の assistant イベントの output_tokens は応答開始時の値で、実際の量は最後の result にしか出ない。
ASSUMED_OUTPUT = 2000
UNSEEN_COST = 1.0


def command(model, effort, readonly):
    if model == quota.ASTRA:
        # リポジトリ指定の保護 hook の検証だけを既存の信頼境界に委ねる。
        sys.path.insert(0, str(POLICY))
        try:
            from codex_agent import guarded_args
            args = guarded_args()
        finally:
            sys.path.pop(0)
        roots = [subprocess.check_output(["git", "rev-parse", *opts], text=True).strip()
                 for opts in (["--absolute-git-dir"], ["--path-format=absolute", "--git-common-dir"])]
        return [*args, *quota.CODEX_FLAGS, "-c", f'model_reasoning_effort="{effort}"', "-c", 'approval_policy="never"',
                "-c", "sandbox_workspace_write.writable_roots=" + json.dumps(roots),
                "-c", "sandbox_workspace_write.network_access=true",
                "-c", "shell_environment_policy.ignore_default_excludes=true",
                "-c", "tool_output_token_limit=2000",
                "exec", "--json", "--model", model, "--sandbox",
                "read-only" if readonly else "workspace-write", "-"]
    hook = shlex.join([sys.executable, "-I", str(POLICY / "guard-hook.py")])
    settings = {"hooks": {"PreToolUse": [{"matcher": "Edit|Write|MultiEdit|NotebookEdit|Bash|Read|Grep|Glob",
                                         "hooks": [{"type": "command", "command": hook}]}]}}
    # 利用者のアカウントに接続した Gmail 等のツールを渡さない。--tools の指定時は全定義が毎回の入力に載る。
    return ["claude", "-p", "--strict-mcp-config", "--model", model, "--effort", effort, "--verbose",
            "--output-format", "stream-json", "--settings", json.dumps(settings),
            "--permission-mode", "auto", "--max-budget-usd", os.environ["LOOP_BUDGET"],
            *(["--tools", "Read,Grep,Glob"] if readonly else [])]


def pump(stream, messages):
    try:
        for line in stream:
            messages.put(line)
    finally:
        messages.put(None)


def terminate(p):
    try:
        os.killpg(p.pid, signal.SIGTERM)
        p.wait(timeout=4)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()
    except ProcessLookupError:
        pass


def price(usage):
    return sum((usage.get(key) or 0) * rate for key, rate in PRICES.items()) / 1_000_000


def interrupted_cost(responses):
    """result を受け取れなかった実行の費用を、少なく見積もらないように概算する。"""
    costs = [price({**usage, "output_tokens": max(usage.get("output_tokens") or 0, ASSUMED_OUTPUT)})
             for usage in responses.values()]
    # 中断した時点で処理中の応答は通知されないので、最も高い応答1回分を加える。
    return sum(costs) + max(costs) if costs else UNSEEN_COST


def run(role, prompt, preferred, budget, persist, images=()):
    if budget["seconds"] >= 1800 or budget["usd"] >= 30:
        raise Stop("実行予算上限")
    status = quota.claude_decision()
    available = status["available"]
    required = "high" if role != "implement" and not available else "low"
    model, effort = quota.select(role, preferred, quota.probe(required), available)
    codex = model == quota.ASTRA
    reason = quota.selection_reason(role, preferred, status)
    print(role, model, effort, reason, flush=True)
    os.environ.update(LOOP_AGENT="codex" if codex else "claude",
                      LOOP_BUDGET=str(30 - budget["usd"]))
    args = command(model, effort, role in ("plan", "critic", "compare"))
    if images:
        if codex:
            for path in images:
                args[-1:-1] = ["--image", str(path)]
        else:
            if role == "implement":
                prompt += "\nRead で次の参照画像を順に確認する。\n" + "\n".join(map(str, images))
            for parent in sorted({str(Path(path).parent) for path in images}):
                args.extend(["--add-dir", parent])
    start = time.monotonic()
    last = start
    result = None
    complete = False
    cost = None
    usage = {}
    responses = {}
    turns = 0
    messages = queue.Queue()
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          text=True, start_new_session=True,
                          env={**os.environ, "LOOP_DIR": str(POLICY),
                               **({} if codex else {"BASH_MAX_OUTPUT_LENGTH": "6000"})}) as p:
        try:
            budget["active_model"] = dict(run=role, model=model, reasoning_effort=effort, reason=reason)
            persist()
            threading.Thread(target=pump, args=(p.stdout, messages), daemon=True).start()
            p.stdin.write(prompt)
            p.stdin.close()
            while True:
                now = time.monotonic()
                if codex and budget["seconds"] + now - start >= 1800:
                    raise Stop("Codex 実行時間上限")
                if now - last >= 30:
                    quota.select(role, preferred, quota.probe(), False)
                    if not codex:
                        current = quota.claude_decision()
                        if not current["available"]:
                            raise Stop(current["reason"])
                    last = now
                try:
                    line = messages.get(timeout=1)
                except queue.Empty:
                    continue
                if line is None:
                    break
                event = json.loads(line)
                kind = event["type"]
                if kind == "rate_limit_event" and not codex:
                    try:
                        used = quota.record_claude(event)
                    except Exception:
                        quota.CLAUDE.unlink(missing_ok=True)
                        raise
                    if used >= 80:
                        raise Stop("Claude 80% 到達")
                if kind == "assistant":
                    responses[event["message"]["id"]] = event["message"]["usage"]
                if kind == "item.completed" and event["item"]["type"] == "agent_message":
                    result = event["item"]["text"]
                if kind in ("turn.completed", "result"):
                    usage = {k: v for k, v in (event.get("usage") or {}).items()
                             if k.endswith("_tokens") and type(v) is int}
                    turns = event.get("num_turns", 1)
                if kind == "turn.completed":
                    complete = True
                if kind == "result" and not codex:
                    result = event.get("result")
                    complete = not event.get("is_error", True)
                    cost = quota.percentage(event["total_cost_usd"])
                if kind in ("turn.failed", "error"):
                    raise Stop("モデル実行失敗")
            if p.wait(timeout=10) or not complete or not result:
                raise Stop("モデル応答が不完全")
        finally:
            if p.poll() is None:
                terminate(p)
            if codex:
                budget["seconds"] += time.monotonic() - start
            else:
                estimated = cost is None
                if estimated:
                    cost = interrupted_cost(responses)
                budget["usd"] += cost
            budget.pop("active_model", None)
            budget.setdefault("runs", []).append(dict(reason=reason,
                run=role, agent="codex" if codex else "claude", model=model,
                reasoning_effort=effort, usage=usage, api_equivalent_cost_usd=cost,
                duration_ms=int((time.monotonic() - start) * 1000), num_turns=turns, resumes=0,
                **({"cost_estimated": True} if not codex and estimated else {})))
            persist()
    if budget["seconds"] >= 1800 or budget["usd"] >= 30:
        raise Stop("実行予算上限")
    quota.select(role, preferred, quota.probe(), False)
    return json.loads(result)
