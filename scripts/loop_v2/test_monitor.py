from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree

import monitor

HOUR = 3600
REQUEST = """承認が必要です。
<!-- loop:test-change-request -->
- `e2e/a.spec.ts`: 表示
- `e2e/b.spec.ts`: 文言
"""


def issue(n, *tags):
    return dict(id=n, title=f"題名{n}", tags=list(tags))


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.log = Path(folder.name) / "loop.log"
        self.log.write_text("")

    def read(self, issues, running=True, jobs=None, research=None, windows=None):
        with patch.object(monitor, "local", return_value=(running, jobs or {}, research or {}, {}, 100)):
            return monitor.snapshot(None, self.log, dict(issues=issues, done=0, fetched=1), windows or {})

    def test_test_change_request_is_shown_as_a_count(self):
        got = self.read([issue(202, "loop:escalated")], jobs={202: dict(phase="escalated", report=REQUEST)})
        self.assertEqual(got["state"], "waiting")
        self.assertEqual(got["actions"], [dict(id=202, text="既存テスト2件の変更承認")])

    def test_answered_issue_is_work_not_an_action(self):
        got = self.read([issue(202, "loop:ready")], jobs={202: dict(phase="escalated", report=REQUEST)})
        self.assertEqual((got["state"], got["actions"]), ("working", []))

    def test_work_continues_while_another_issue_waits(self):
        got = self.read([issue(1, "loop:in-progress"), issue(2, "loop:escalated")],
                        jobs={1: dict(phase="ci"), 2: dict(phase="escalated", report="要件が矛盾\n詳細")})
        self.assertEqual(got["state"], "working")
        self.assertEqual(got["actions"], [dict(id=2, text="要件が矛盾")])

    def test_held_candidates_are_one_action(self):
        research = {3: dict(research="blocked", reason="画像不足"), 4: dict(research="blocked", reason="画像不足"),
                    5: dict(research="waiting", reason="依存待ち"), 6: dict(research="decision", reason="対象パス不正")}
        got = self.read([issue(n, "enhancement") for n in research], research=research)
        self.assertEqual(got["state"], "waiting")
        self.assertEqual(got["actions"], [dict(id=6, text="対象パス不正"), dict(id=None, text="調査候補2件が資料不足などで保留中")])

    def test_dependency_wait_needs_no_one(self):
        got = self.read([issue(5, "enhancement")], research={5: dict(research="waiting", reason="依存待ち")})
        self.assertEqual((got["state"], got["actions"]), ("idle", []))

    def test_finished_controller_is_stopped(self):
        self.log.write_text("実行可能な Issue なし\nFrom https://github.com/x\n")
        got = self.read([issue(2, "loop:escalated")], running=False)
        self.assertEqual(got["state"], "stopped")
        self.assertIn("実行可能な Issue なし", got["reason"])

    def test_quota_stop_tells_when_it_resumes(self):
        self.log.write_text("停止 Codex 90% 到達。ループ停止\n")
        got = self.read([], running=False, windows={"Codex": [[95, 1797152115], [51, 1797659224]]})
        self.assertIn("Codex 90% 到達", got["reason"])
        self.assertIn(monitor.clock(1797152115), got["reason"])

    def test_latest_stop_wins_over_old_quota_stop(self):
        self.log.write_text("停止 Codex 90% 到達。ループ停止\n停止 main に未保存変更\n")
        self.assertIn("main に未保存変更", self.read([], running=False)["reason"])


class ReminderTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "reminders.json"
        self.sent = []
        self.ok = True
        self.reminders = self.create()

    def create(self):
        return monitor.Reminders(self.path, lambda *message: self.sent.append(message) or self.ok)

    def tick(self, now, state="working", actions=(), reason="", reminders=None):
        (reminders or self.reminders).update(
            dict(state=state, reason=reason, actions=list(actions), fetched=1, now=now))

    def test_simultaneous_actions_are_sent_once_together(self):
        actions = [dict(id=1, text="承認"), dict(id=2, text="判断")]
        for now in range(0, HOUR, 60):
            self.tick(now, actions=actions)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("#1 承認\n#2 判断", self.sent[0][1])

    def test_single_action_opens_its_issue(self):
        self.tick(0, actions=[dict(id=7, text="承認")])
        self.assertTrue(self.sent[0][2].endswith("/issues/7"))

    def test_open_action_is_repeated_daily_even_after_restart(self):
        action = [dict(id=1, text="承認")]
        for now in range(0, 24 * HOUR, 60):
            self.tick(now, actions=action)
        self.assertEqual(len(self.sent), 1)
        restarted = self.create()
        self.tick(24 * HOUR - 30, actions=action, reminders=restarted)
        self.assertEqual(len(self.sent), 1)
        self.tick(24 * HOUR, actions=action, reminders=restarted)
        self.assertEqual(len(self.sent), 2)

    def test_failed_notification_is_retried_later(self):
        self.ok = False
        action = [dict(id=1, text="承認")]
        self.tick(0, actions=action)
        self.ok = True
        self.tick(10, actions=action)
        self.assertEqual(len(self.sent), 1)
        self.tick(600, actions=action)
        self.assertEqual(len(self.sent), 2)

    def test_stop_is_reported_after_thirty_minutes_despite_brief_restarts(self):
        for now in range(0, 1800, 10):
            self.tick(now, state="idle" if now % 900 < 20 else "stopped", reason="停止理由")
        self.assertEqual(self.sent, [])
        self.tick(1900, state="stopped", reason="停止理由")
        self.assertEqual(len(self.sent), 1)
        self.assertIn("停止理由", self.sent[0][1])

    def test_recovered_stop_is_silent(self):
        for now in range(0, 1000, 10):
            self.tick(now, state="stopped")
        for now in range(1000, 4000, 10):
            self.tick(now)
        self.assertEqual(self.sent, [])

    def test_no_work_is_reported_after_five_minutes(self):
        held = [dict(id=None, text="調査候補2件が資料不足などで保留中")]
        for now in range(0, 300, 10):
            self.tick(now, state="waiting", actions=held)
        self.assertEqual(self.sent, [])
        self.tick(300, state="waiting", actions=held)
        self.assertEqual(len(self.sent), 1)
        self.assertIn("調査候補2件", self.sent[0][1])

    def test_gap_between_jobs_is_silent(self):
        for now in range(0, 3000, 10):
            self.tick(now, state="idle" if now % 120 < 40 else "working")
        self.assertEqual(self.sent, [])

    def test_held_candidates_are_silent_while_working(self):
        for now in range(0, 1000, 10):
            self.tick(now, actions=[dict(id=None, text="調査候補2件が資料不足などで保留中")])
        self.assertEqual(self.sent, [])


class ToastTests(unittest.TestCase):
    def test_issue_text_stays_text(self):
        body = "'); rm </text><b>&\x1b $(x)"
        root = ElementTree.fromstring(monitor.toast("題名", body, "https://example.com/?a=1&b=2"))
        self.assertEqual(root.get("launch"), "https://example.com/?a=1&b=2")
        self.assertEqual([t.text for t in root.iter("text")], ["題名", body.replace("\x1b", "")])


if __name__ == "__main__":
    unittest.main()
