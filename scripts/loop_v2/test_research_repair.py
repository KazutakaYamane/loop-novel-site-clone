import unittest
from unittest.mock import patch

import fidelity
import loop
import plan
import research
from quota import Stop


class PathTests(unittest.TestCase):
    def validate(self, name):
        row = dict(id=10, ac=["AC-F1-1"], title="題", scope="内容", refs=[], ui=False, files=[name], depends=[])
        return plan.validate([row], set(row["ac"]), [])

    def test_new_file_below_existing_literal_route(self):
        for name in ("frontend/app/works/[workId]/_components/WorkSectionTabs/WorkSectionTabs.tsx",
                     "frontend/app/works/[workId]/episodes/[episodeId]/NewFile.tsx"):
            self.assertEqual(self.validate(name)[0]["files"], [name])

    def test_invalid_paths_are_still_rejected(self):
        for name in ("frontend/app/works/[missing]/New.tsx", "frontend/app/works/[workId]/../New.tsx",
                     "frontend/app/works/[workId]/*.tsx", "frontend/app/works/[workId]/[bad]",
                     "frontend/app/works/[workId]/new/[id]/New.tsx", "frontend/app//x", "/tmp/x",
                     "e2e/tests/[abc]/test.ts", "frontend/app/works/[workId]/x?.tsx"):
            with self.subTest(name=name), self.assertRaises(Stop):
                self.validate(name)


class RepairTests(unittest.TestCase):
    def setUp(self):
        self.store = loop.Store(":memory:")
        self.addCleanup(self.store.db.close)
        self.item = dict(number=8, title="[M3 B07] 作品", state="open", body="候補", comments=0,
                         labels=[dict(name="enhancement")], user=dict(login="KazutakaYamane"))
        for mock in (patch.object(research, "inventory", return_value=[(8,"M3 B07","作品","作品トップ","確認",[])]),
                     patch.object(plan, "references", return_value=["public-work"]),
                     patch.object(fidelity, "signature", return_value="sig")):
            mock.start()
            self.addCleanup(mock.stop)
        self.run_once()
        self.sig = self.store.db.execute("SELECT signature FROM research WHERE id=8").fetchone()[0]

    def run_once(self, invoke=None):
        return research.research_next(self.store, {8: self.item}, invoke)

    def test_legacy_path_failure_replans_with_critique(self):
        research.save(self.store,8,"decision","計画形式の検証失敗 対象パス不正",self.sig)
        self.run_once()
        calls = []
        def invoke(store, job, role, prompt, images=()):
            calls.append((role,prompt))
            return dict(status="proposal",files=["bad"]) if role=="plan" else dict(status="decision",report="要件矛盾")
        with patch.object(research, "proposal", side_effect=[Stop("対象パス不正"), (dict(refs=["public-work"]), "本文")]):
            self.assertTrue(self.run_once(invoke))
        self.assertEqual([r for r,_ in calls], ["plan","plan","critic"])
        self.assertIn("対象パス不正", calls[1][1])
        self.assertFalse(self.run_once(invoke))

    def test_repeated_invalid_paths_stop_without_republishing(self):
        calls = []
        def invoke(store, job, role, prompt, images=()):
            calls.append(role)
            return dict(status="proposal",files=["bad"])
        with patch.object(research, "proposal", side_effect=Stop("対象パス不正")):
            self.assertTrue(self.run_once(invoke))
            self.assertFalse(self.run_once(invoke))
        self.assertEqual(calls, ["plan"]*3)
        self.assertEqual(self.store.db.execute("SELECT status FROM research WHERE id=8").fetchone()[0], "blocked")

    def test_interruption_does_not_reset_repair_limit(self):
        calls = []

        def invoke(store, job, role, prompt, images=()):
            calls.append(role)
            if len(calls) == 2:
                raise Stop("利用枠停止")
            return dict(status="proposal", files=["bad"])

        with patch.object(research, "proposal", side_effect=Stop("対象パス不正")):
            with self.assertRaisesRegex(Stop, "利用枠停止"):
                self.run_once(invoke)
            self.run_once()
            self.run_once(invoke)
        self.assertEqual(len(calls), 4)
        self.assertFalse(self.run_once(invoke))

    def test_real_decision_is_untouched(self):
        research.save(self.store,8,"decision","要件矛盾",self.sig)
        self.assertFalse(self.run_once(lambda *args: self.fail("再開不可")))
