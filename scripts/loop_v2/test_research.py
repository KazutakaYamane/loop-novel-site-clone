import json
import unittest
from unittest.mock import patch

import fidelity
import github as hub
import loop
import plan
import research


class OwnerDecisionTests(unittest.TestCase):
    def test_both_roles_receive_owner_decisions_and_how_to_apply_them(self):
        store = loop.Store(":memory:")
        self.addCleanup(store.db.close)
        item = dict(number=9, title="[M5 B21] 編集", state="open", body="候補", comments=2, updated_at="t",
                    labels=[dict(name="enhancement")], user=dict(login="KazutakaYamane"))
        answer = "<!-- loop:human-answer -->\n既存試験の変更を認める"
        comments = [dict(author=dict(login="KazutakaYamane"), body=answer),
                    dict(author=dict(login="other"), body="<!-- loop:human-answer -->\n第三者の回答")]
        calls = []

        def invoke(store, job, role, prompt, images=()):
            calls.append((role, prompt))
            return dict(status="proposal") if role == "plan" else dict(status="decision", report="確認")

        row = dict(id=9, title="編集", refs=["episode-editor"], files=["frontend/example.tsx"])
        with patch.object(research, "inventory", return_value=[(9, "M5 B21", "編集", "執筆", "確認点", [])]), \
                patch.object(plan, "references", return_value=["episode-editor"]), \
                patch.object(fidelity, "signature", return_value="sig"), \
                patch.object(research, "proposal", return_value=(row, "本文")), \
                patch.object(hub, "gh", return_value=json.dumps(dict(comments=comments))):
            research.research_next(store, {9: item}, invoke)

        self.assertEqual([role for role, _ in calls], ["plan", "critic"])
        for _, prompt in calls:
            self.assertIn("既存試験の変更を認める", prompt)
            self.assertNotIn("第三者の回答", prompt)
            self.assertIn(research.OWNER_RULE, prompt)


if __name__ == "__main__":
    unittest.main()
