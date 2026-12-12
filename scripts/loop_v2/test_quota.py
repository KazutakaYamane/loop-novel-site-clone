"""実行: python3 -B -m unittest discover -s scripts/loop_v2"""
import datetime
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import quota

FAKE_CLAUDE = """#!{python}
import json, os, sys
from pathlib import Path
with open(os.environ["PROBE_CALLS"], "a") as calls:
    calls.write("x")
request = json.loads(sys.stdin.readline())
assert request["request"]["subtype"] == "get_usage"
print(json.dumps({{"type": "system", "subtype": "session_state_changed"}}))
print(json.dumps({{"type": "control_response", "response": {{
    "subtype": "success", "request_id": request["request_id"],
    "response": json.loads(os.environ["PROBE_USAGE"])}}}}))
"""


def window(used, hours=2):
    reset = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=hours)
    return {"utilization": used, "resets_at": reset.isoformat()}


class ClaudeAvailability(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        tmp = Path(sandbox.name)
        self.cache = tmp / "state/claude.json"
        self.calls = tmp / "calls"
        self.binary = tmp / "claude"
        self.binary.write_text(FAKE_CLAUDE.format(python=sys.executable))
        self.binary.chmod(0o755)
        for patch in (mock.patch.object(quota, "CLAUDE", self.cache),
                      mock.patch.dict(os.environ, PATH=f"{tmp}:/usr/bin:/bin", PROBE_CALLS=str(self.calls))):
            patch.start()
            self.addCleanup(patch.stop)
        self.usage(window(3), window(24, 48))

    def usage(self, five_hour, seven_day, **extra):
        os.environ["PROBE_USAGE"] = json.dumps({
            "rate_limits_available": True,
            "rate_limits": {"five_hour": five_hour, "seven_day": seven_day, "seven_day_opus": None, **extra}})

    def write_cache(self, age, used=10):
        reset = time.time() + 3600
        self.cache.parent.mkdir(exist_ok=True)
        self.cache.write_text(json.dumps(dict(time=time.time() - age, windows=dict(
            five_hour=[used, reset], seven_day=[used, reset]))))

    def test_missing_cache_is_filled_so_claude_is_selected(self):
        available = quota.claude_available()
        self.assertEqual(quota.select("implement", "claude", 10, available), (quota.OPUS, "medium"))
        self.assertEqual(quota.select("review", "codex", 10, available), (quota.OPUS, "high"))

    def test_expired_cache_is_refreshed(self):
        self.write_cache(age=3600, used=95)
        self.assertTrue(quota.claude_available())

    def test_recent_cache_is_used_without_asking_the_cli(self):
        self.write_cache(age=5)
        self.assertTrue(quota.claude_available())
        self.assertFalse(self.calls.exists())

    def test_session_window_that_has_not_started_counts_as_unused(self):
        self.usage({"utilization": 0, "resets_at": None}, window(24))
        self.assertTrue(quota.claude_available())

    def test_any_window_at_the_limit_blocks_claude(self):
        for usage in ((window(80), window(1)), (window(1), window(80))):
            self.cache.unlink(missing_ok=True)
            self.usage(*usage)
            self.assertFalse(quota.claude_available())
        self.cache.unlink(missing_ok=True)
        self.usage(window(1), window(1), seven_day_opus=window(80))
        self.assertFalse(quota.claude_available())

    def test_unknown_usage_blocks_claude(self):
        for usage in ((None, window(1)), ({"utilization": 5, "resets_at": None}, window(1))):
            self.cache.unlink(missing_ok=True)
            self.usage(*usage)
            self.assertFalse(quota.claude_available())
        self.binary.write_text("#!/bin/sh\nexit 1\n")
        self.assertFalse(quota.claude_available())

    def test_failed_refresh_keeps_a_value_that_is_still_valid(self):
        self.binary.write_text("#!/bin/sh\nexit 1\n")
        self.write_cache(age=200)
        self.assertTrue(quota.claude_available())
        self.write_cache(age=301)
        self.assertFalse(quota.claude_available())


if __name__ == "__main__":
    unittest.main()
