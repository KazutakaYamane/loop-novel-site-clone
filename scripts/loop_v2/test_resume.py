import os
import unittest
from unittest.mock import patch

import fidelity
import loop
import plan
import symphony

CONFIG = dict(priority_labels=[])


class ResumeTests(unittest.TestCase):
    def resume(self, **changes):
        store = loop.Store(":memory:")
        self.addCleanup(store.db.close)
        row = dict(id=3, title="修正", ac=["AC-F99-1"], refs=[], ui=False, files=["backend/example.php"],
                   scope="範囲", exclude="対象外", depends=[])
        item = dict(number=3, title="修正", state="open", body=plan.body(row, {}), user=dict(login="KazutakaYamane"),
                    labels=[dict(name="loop:ready")], created_at="t")
        job = {**store.get(3), "issue": row, "phase": "escalated", "decision_after": "m", "attempts": 2,
               "reason": "制御器の CI 判定が原因", "head": "a", "reviewed": "a", "published": "a", **changes}
        store.save(job)
        with patch.dict(os.environ, LOOP_BOT="bot"), patch.object(symphony, "decisions", return_value=["回答"]), \
                patch.object(symphony, "remaining", return_value={"AC-F99-1"}), \
                patch.object(fidelity, "validate"), patch.object(symphony, "priority", return_value=0):
            queue, _, blocked = symphony.candidates(store, {3: item}, CONFIG, {})
        self.assertEqual(blocked, {})
        return queue[0][0]["resume_ci"]

    def test_an_answered_job_whose_reviewed_commit_is_published_resumes_at_ci(self):
        self.assertTrue(self.resume())

    def test_an_unpublished_commit_resumes_at_implementation(self):
        self.assertFalse(self.resume(published="b"))

    def test_an_unreviewed_commit_resumes_at_implementation(self):
        self.assertFalse(self.resume(reviewed="b"))

    def test_a_job_out_of_attempts_resumes_at_implementation(self):
        self.assertFalse(self.resume(attempts=8))


if __name__ == "__main__":
    unittest.main()
