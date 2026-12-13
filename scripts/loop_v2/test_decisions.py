import unittest
from unittest.mock import patch

import decisions
import monitor
import plan
import research


class DecisionTests(unittest.TestCase):
    def snapshot(self, status, reason, decision=None):
        saved = {167: dict(research=status, reason=reason, decision=decision)}
        remote = dict(issues=[dict(id=167, title="作品トップ", tags=["enhancement"])])
        with patch.object(monitor, "local", return_value=(True, {}, saved, {}, 1)):
            return monitor.snapshot(None, None, remote, {})

    def test_legacy_question_after_long_report(self):
        report = "報告" * 300 + "public-work-detail のタブ切替の計測"
        card = self.snapshot("decision", report)["rows"][0]["card"]
        self.assertIn("詳細", card["question"])
        self.assertEqual(card["detail"], report)
        self.assertEqual(len(card["options"]), 2)

    def test_held_is_informational(self):
        result = self.snapshot("blocked", "未観測")
        self.assertEqual(result["activity"], "idle")
        self.assertNotIn("card", result["rows"][0])

    def test_structured_options_or_safe_fallback(self):
        value = dict(question="どうしますか？", why="根拠不足",
                     options=[dict(label=k, effect=k) for k in ["再調査", "保留"]])
        card = self.snapshot("decision", "報告", value)["rows"][0]["card"]
        self.assertEqual(card["options"], value["options"])
        for label in ["保留", "<script>", ""]:
            value["options"][0]["label"] = label
            self.assertIsNone(decisions.structured(value))

    def test_request_overrides_generated_options(self):
        request = "- `e2e/a.spec.ts`: 表示"
        card = decisions.describe({}, "<!-- loop:test-change-request -->\n" + request)
        self.assertEqual(card["request"], request)
        self.assertIn("申請範囲", card["options"][0]["label"])

    @patch.object(plan, "criteria", lambda: set())
    def test_research_needs_both_views(self):
        draft = dict(title="作品トップのタブ切替", scope="同じ作品の目次と詳細をスマホで切り替える",
                     definitions=["スマホでは目次から詳細に切り替えられる。"],
                     evidence=["public-work.md:11"], refs=["public-work"],
                     files=["frontend/app/works/[workId]/_components/PublicWorkContent.tsx"])
        with self.assertRaisesRegex(research.Stop, "詳細タブ"):
            research.proposal(167, draft, "public-work", plan.references(), [])
        draft["refs"].append("public-work-detail")
        row, _ = research.proposal(167, draft, "public-work", plan.references(), [])
        self.assertEqual(row["refs"], draft["refs"])
