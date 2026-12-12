import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import github as hub
import loop
import quota
import recovery
import symphony


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        store = self.store = loop.Store(":memory:")
        self.addCleanup(store.db.close)
        self.job = dict(store.get(12), phase="review", preferred="codex", head="abc")

    def compare(self, x, y, target=564):
        differences = ["要修正"]
        recovery.progress(self.job, 2, {"form-pc": {"measurements": {"input": dict(x=x, y=y)}}},
                          differences, {"targets": {"form-pc": {"input": dict(x=target, y=595)}},
                                        "visuals": {"form-pc": "入力位置を確認"}})
        self.assertIn("form-pc 入力位置を確認", differences)

    def test_improvement_keeps_worker_and_reference(self):
        self.compare(408, 566)
        self.compare(564, 566, 500)
        self.compare(564, 604)
        self.assertEqual(self.job["stalled"], 0)
        self.assertNotIn("repair_worker", self.job)
        self.assertEqual(self.job["comparisons"][-1]["errors"]["form-pc input y"], 9)

    def test_stall_switches_only_repair_and_respects_limits(self):
        for _ in range(3):
            self.compare(400, 566)
        worker = self.job["repair_worker"]
        self.assertEqual(worker, "claude")
        self.assertEqual(self.job["preferred"], "codex")
        self.assertEqual(quota.select("implement", worker, 89, True), (quota.OPUS, "medium"))
        self.assertEqual(quota.select("implement", worker, 89, False), (quota.ASTRA, "low"))
        with self.assertRaises(quota.Stop):
            quota.select("implement", worker, 90, True)

    def test_measurement_uses_error_not_just_count(self):
        for width in (700, 690, 685):
            recovery.progress(self.job, 0, {}, [f"form-pc input width 実測={width} 参照=682"], {})
        self.assertEqual(self.job["stalled"], 0)

    def test_worker_failure_is_bounded_and_does_not_change_other_job(self):
        self.store.save(self.job)
        for _ in range(2):
            symphony.retry_worker(self.store, 12, "review", 1)
            self.assertIn("retry_at", self.store.get(12))
        symphony.retry_worker(self.store, 12, "review", 1)
        self.assertTrue(self.store.get(12)["isolated"])
        self.assertEqual(self.store.get(13)["phase"], "new")
        with self.assertRaises(quota.Stop):
            symphony.retry_worker(self.store, 12, "review", 90)

    def test_unknown_merge_never_retried(self):
        self.store.save(self.job, "merging")
        symphony.retry_worker(self.store, 12, "merging", 1)
        self.assertTrue(self.store.get(12)["isolated"])

    def test_behind_uses_real_main_even_with_stale_base(self):
        issue = dict(id=12, ui=False, refs=[], ac=[])
        self.job.update(issue=issue, phase="ci", reviewed="abc", base="old", wait_since=0)
        row = dict(headRefOid="abc", state="OPEN", baseRefOid="old", mergeStateStatus="BEHIND")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "trees/12-loop-v2").mkdir(parents=True)
            cwd = Path.cwd()
            try:
                with patch.object(loop, "STATE", root), patch.object(loop.fidelity, "validate"), \
                     patch.object(hub, "pr", return_value=row), \
                     patch.object(hub, "git", side_effect=["12-loop-v2", "abc", "", "", "latest"]):
                    loop.advance(self.store, self.job, issue, "codex")
            finally:
                os.chdir(cwd)
        self.assertEqual(self.store.get(12)["phase"], "integrate")
        self.assertEqual(self.store.get(12)["integrating"], "latest")

    def test_only_matching_missing_worktree_is_restored(self):
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path.cwd()
            try:
                os.chdir(tmp)
                hub.git("init", "-q")
                hub.git("-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid",
                        "commit", "--allow-empty", "-m", "fixture")
                path = Path.cwd() / "trees/12-loop-v2"
                branch = path.name
                hub.git("worktree", "add", "-b", branch, str(path))
                shutil.rmtree(path)
                with self.assertRaises(quota.Stop):
                    recovery.restore(path, branch, self.job)
                self.job["head"] = hub.git("rev-parse", "HEAD")
                recovery.restore(path, branch, self.job)
                self.assertEqual(hub.git("-C", str(path), "branch", "--show-current"), branch)
                with self.assertRaises(quota.Stop):
                    recovery.restore(path, branch, self.job)
            finally:
                os.chdir(cwd)

    def test_improving_review_returns_to_implementation_after_third_round(self):
        issue = dict(id=12, ui=True, refs=["form"])
        self.job.update(issue=issue, source="sig", base="base", rounds=0, result={"tests": {}})
        with patch.object(loop.research, "verify"), patch.object(loop.fidelity, "signature", return_value="sig"), \
             patch.object(loop.fidelity, "check_features", return_value=[]), \
             patch.object(loop.fidelity, "measure") as measure, patch.object(loop, "invoke") as invoke, \
             patch.object(loop, "halt") as halt, patch.object(hub, "git") as git:
            for n, y in enumerate((550, 570, 604)):
                head = str(n)
                self.job.update(head=head, phase="review")
                git.side_effect = ["", "tree" + head, "", head, "", head, ""]
                measure.return_value = dict(differences=[], images={"form-pc": dict(
                    reference="ref", local="local", measurements={"input": dict(y=y)})})
                invoke.return_value = dict(status="revise", report="要修正", visuals={"form-pc": "縦位置"},
                                           targets={"form-pc": {"input": dict(y=595)}})
                loop.review_candidate(self.store, self.job, issue, head)
                saved = self.store.get(12)
                self.assertEqual(saved["phase"], "implement")
                self.assertIn("form-pc 縦位置", saved["differences"])
                self.assertNotIn("reviewed", saved)
            halt.assert_not_called()
            self.assertEqual(saved["mismatches"], 3)
            self.assertEqual(saved["stalled"], 0)

    def test_release_does_not_override_approval_or_live_process(self):
        for phase in ("escalated", "replan"):
            self.job.update(isolated=True)
            self.store.save(self.job, phase)
            with self.assertRaises(quota.Stop):
                symphony.release(self.store, 12)
        self.job.update(active_model={"run": "review"})
        self.store.save(self.job, "review")
        with self.assertRaises(quota.Stop):
            symphony.release(self.store, 12)
        self.job.pop("active_model")
        self.store.save(self.job)
        symphony.release(self.store, 12)
        self.assertNotIn("isolated", self.store.get(12))
        self.assertEqual(self.store.get(12)["phase"], "review")
