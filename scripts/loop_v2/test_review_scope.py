import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import agents
import github as hub
import loop
import quota


class CommandTests(unittest.TestCase):
    def test_claude_never_loads_the_account_connectors(self):
        with patch.dict(os.environ, LOOP_BUDGET="30"):
            for readonly in (True, False):
                self.assertIn("--strict-mcp-config", agents.command(quota.OPUS, "high", readonly))


class ReviewScopeTests(unittest.TestCase):
    def setUp(self):
        self.store = loop.Store(":memory:")
        self.addCleanup(self.store.db.close)
        self.issue = dict(id=12, ui=True, refs=["form"], ac=["AC-F99-1"])
        self.job = dict(self.store.get(12), phase="review", preferred="codex", issue=self.issue,
                        source="sig", base="base", rounds=0, result={"tests": {}})

    def review(self, head, **response):
        local = Path(self.enterContext(tempfile.TemporaryDirectory())) / "local.png"
        local.write_bytes(b"png")
        measured = dict(differences=[], images={"form-pc": dict(
            reference="ref", local=str(local), sha256="hash", measurements={"input": dict(y=1)})})
        self.job.update(head=head, phase="review")
        with patch.object(loop.research, "verify"), patch.object(loop.fidelity, "signature", return_value="sig"), \
                patch.object(loop.fidelity, "check_features", return_value=[]), \
                patch.object(loop.fidelity, "measure", return_value=measured), \
                patch.object(loop, "invoke", return_value=response) as invoke, \
                patch.object(hub, "git", side_effect=["", "tree" + head, "", head, "", head, ""]):
            loop.review_candidate(self.store, self.job, self.issue, head)
        return invoke.call_args.args[3]

    def test_the_first_review_must_list_every_difference(self):
        prompt = self.review("one", status="revise", report="要修正", visuals={"form-pc": "余白"})
        self.assertIn("すべて挙げる", prompt)
        self.assertNotIn('"previous"', prompt)

    def test_later_reviews_receive_the_complete_previous_findings(self):
        note = "余白" * 600 + "末尾の指摘"
        self.review("one", status="revise", report="要修正", visuals={"form-pc": note})
        prompt = self.review("two", status="revise", report="要修正", visuals={"form-pc": "見出し"})
        self.assertIn('"previous"', prompt)
        self.assertIn('"head": "one"', prompt)
        self.assertIn("末尾の指摘", prompt)
        self.assertNotIn("すべて挙げる", prompt)
        self.assertIn('"head": "two"', self.review("three", status="revise", report="要修正", visuals={}))

    def test_a_review_after_a_clean_one_does_not_restart_the_comparison(self):
        self.review("one", status="clean", report="差分なし", features={"AC-F99-1": "根拠"},
                    visuals={"form-pc": "一致"})
        self.assertEqual(self.job["phase"], "push")
        self.assertIn('"head": "one"', self.review("two", status="revise", report="要修正", visuals={}))

    def test_a_review_that_only_fixed_code_does_not_count_as_a_comparison(self):
        with patch.object(loop.recovery, "record") as record, patch.object(loop, "invoke") as invoke, \
                patch.object(loop.research, "verify"), patch.object(loop.fidelity, "signature", return_value="sig"), \
                patch.object(loop.fidelity, "check_features", return_value=[]), \
                patch.object(loop.fidelity, "measure", return_value=dict(images={}, differences=[])), \
                patch.object(hub, "git", side_effect=["", "tree", "", "one", "", "fix", "", "newtree"]):
            invoke.return_value = dict(status="fixed", report="修正")
            self.job.update(head="one")
            loop.review_candidate(self.store, self.job, self.issue, "one")
            record.assert_not_called()


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.store = loop.Store(":memory:")
        self.addCleanup(self.store.db.close)
        self.addCleanup(os.chdir, Path.cwd())
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        path = self.root / "trees/12-loop-v2"
        path.mkdir(parents=True)
        os.chdir(path)
        for key in ("AUTHOR", "COMMITTER"):
            self.enterContext(patch.dict(os.environ, {f"GIT_{key}_NAME": "fixture",
                                                      f"GIT_{key}_EMAIL": "fixture@example.invalid"}))
        hub.git("init", "-q", "-b", "main")
        self.base = self.commit("README.md", "a\n")
        hub.git("switch", "-q", "-c", "12-loop-v2")
        self.reviewed = self.commit("frontend/app/page.tsx", "x\n")

    def commit(self, name, text):
        Path(name).parent.mkdir(parents=True, exist_ok=True)
        Path(name).write_text(text)
        hub.git("add", "-A")
        hub.git("commit", "-q", "-m", name)
        return hub.git("rev-parse", "HEAD")

    def integrate(self, *names, source="sig", **changes):
        hub.git("switch", "-q", "main")
        for name in names:
            latest = self.commit(name, "main\n")
        hub.git("switch", "-q", "12-loop-v2")
        issue = dict(id=12, ui=False, refs=[], ac=[])
        job = dict(self.store.get(12), issue=issue, phase="integrate", base=self.base, head=self.reviewed,
                   reviewed=self.reviewed, integrating=latest, rounds=1, tree="old",
                   comparison=dict(head=self.reviewed, source="sig", images={},
                                   result=dict(report="確認済み", features={}, visuals={})), **changes)
        with patch.object(loop, "STATE", self.root), patch.object(loop.fidelity, "validate"), \
                patch.object(loop.fidelity, "signature", return_value=source):
            loop.advance(self.store, job, issue, "codex")
            saved = self.store.get(12)
            self.assertEqual(saved["base"], latest)
            self.assertEqual(saved["head"], hub.git("rev-parse", "HEAD"))
            if saved["phase"] == "push":
                self.assertEqual(saved["reviewed"], saved["head"])
                self.assertIn(self.reviewed, loop.fidelity.verify(saved, issue, saved["head"]))
        return saved["phase"]

    def test_a_main_update_outside_the_product_keeps_the_review(self):
        self.assertEqual(self.integrate("scripts/loop_v2/agents.py", "docs/loop-v2/run.md"), "push")

    def test_a_product_update_is_reviewed_again(self):
        self.assertEqual(self.integrate("docs/loop-v2/run.md", "frontend/app/other.tsx"), "review")

    def test_rules_and_shared_scripts_are_reviewed_again(self):
        for name in ("AGENTS.md", "docs/adr/0099-x.md", "docs/requirements.md", "scripts/e2e.sh"):
            with self.subTest(name):
                self.setUp()
                self.assertEqual(self.integrate(name), "review")

    def test_a_file_moved_out_of_the_product_is_reviewed_again(self):
        hub.git("switch", "-q", "main")
        self.base = self.commit("frontend/lib/a.ts", "same content\n")
        hub.git("switch", "-q", "12-loop-v2")
        hub.git("merge", "-q", "--no-edit", "main")
        self.reviewed = hub.git("rev-parse", "HEAD")
        hub.git("switch", "-q", "main")
        Path("docs/harness").mkdir(parents=True)
        hub.git("mv", "frontend/lib/a.ts", "docs/harness/a.ts")
        hub.git("commit", "-q", "-m", "move")
        self.assertEqual(self.integrate("docs/harness/b.md"), "review")

    def test_a_file_changed_on_both_sides_is_reviewed_again(self):
        lines = [f"{n}\n" for n in range(20)]
        hub.git("switch", "-q", "main")
        self.base = self.commit("docs/harness/README.md", "".join(lines))
        hub.git("switch", "-q", "12-loop-v2")
        hub.git("merge", "-q", "--no-edit", "main")
        self.reviewed = self.commit("docs/harness/README.md", "".join(["branch\n", *lines[1:]]))
        hub.git("switch", "-q", "main")
        self.commit("docs/harness/README.md", "".join([*lines[:-1], "main\n"]))
        self.assertEqual(self.integrate("docs/harness/x.md"), "review")

    def test_changed_references_are_reviewed_again(self):
        self.assertEqual(self.integrate("docs/loop-v2/run.md", source="new"), "review")


if __name__ == "__main__":
    unittest.main()
