import json
import os
import unittest
from unittest.mock import patch

import github as hub
import loop
import plan
import quota
import symphony


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.store = loop.Store(":memory:")
        self.addCleanup(self.store.db.close)
        self.row = dict(id=3, title="修正", ac=["AC-F99-1"], refs=[], ui=False, files=["backend/example.php"],
                        scope="範囲", exclude="対象外", depends=[])
        self.item = dict(number=3, title="修正", state="open", body=plan.body(self.row, {}),
                         labels=[dict(name="loop:in-progress")])
        self.job = dict(self.store.get(3), issue=self.row, attempts=3, seconds=52, phase="review")
        for mock in (patch.object(hub, "issue", return_value=self.item),
                     patch.object(hub, "gh", return_value=json.dumps(dict(comments=[]))),
                     patch.object(hub, "relabel", side_effect=self.relabel)):
            mock.start()
            self.addCleanup(mock.stop)

    def relabel(self, n, old, new):
        self.assertEqual(hub.labels(self.item), {old})
        self.item["labels"] = [dict(name=new)]

    def test_retry_returns_only_to_ci(self):
        loop.halt(self.store, self.job, "CI待ち", "retry")
        self.assertEqual(hub.labels(self.item), {"loop:retry"})
        self.assertFalse(symphony.permitted(self.item, "new"))
        self.assertGreater(self.job["retry_at"], 0)
        with patch.object(loop, "invoke") as model:
            loop.resume_technical(self.store, self.job, self.row)
            model.assert_not_called()
        self.assertEqual(self.job["phase"], "ci")
        self.assertEqual(self.job["attempts"], 3)
        self.assertEqual(self.job["seconds"], 52)
        self.assertEqual(hub.labels(self.item), {"loop:in-progress"})

    def test_replan_uses_separate_critique_and_keeps_limits(self):
        loop.halt(self.store, self.job, "同一 CI エラー3回", "replan")
        self.assertTrue(symphony.permitted(self.item, "replanning"))
        with patch.object(loop, "invoke", side_effect=[dict(status="planned", report="別の修正案"),
                                                       dict(status="clean", report="検証済み")]) as model:
            loop.resume_technical(self.store, self.job, self.row)
        self.assertEqual([call.args[2] for call in model.call_args_list], ["plan", "critic"])
        self.assertEqual(self.job["strategy"], "別の修正案")
        self.assertEqual(self.job["phase"], "implement")
        self.assertEqual(self.job["attempts"], 3)
        self.assertEqual(self.job["seconds"], 52)

    def test_rejected_plan_is_bounded(self):
        loop.halt(self.store, self.job, "再計画", "replan")
        with patch.object(loop, "invoke", side_effect=[dict(status="planned", report="案"),
                                                       dict(status="revise", report="修正必要")] * 2):
            for _ in range(2):
                loop.resume_technical(self.store, self.job, self.row)
        self.assertEqual(self.job["phase"], "replan")
        self.assertEqual(hub.labels(self.item), {"loop:replan"})
        self.assertFalse(symphony.permitted(self.item, "replan"))

    def test_owner_hold_cannot_be_overridden(self):
        loop.halt(self.store, self.job, "再計画", "replan")
        self.item["labels"].append(dict(name="loop:escalated"))
        with self.assertRaises(quota.Stop):
            loop.resume_technical(self.store, self.job, self.row)
        with patch.dict(os.environ, LOOP_BOT="bot"), self.assertRaises(quota.Stop):
            symphony.decisions(self.job)

    def test_budget_exhausted_requires_owner(self):
        loop.halt(self.store, self.job, "再計画", "replan")
        self.job["usd"] = 30
        with patch.object(loop, "invoke") as model:
            loop.resume_technical(self.store, self.job, self.row)
            model.assert_not_called()
        self.assertEqual(self.job["phase"], "escalated")
        self.assertEqual(hub.labels(self.item), {"loop:escalated"})
