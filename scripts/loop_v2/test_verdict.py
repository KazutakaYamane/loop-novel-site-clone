import unittest

import github as hub


def check(workflow, name, conclusion="SUCCESS", started="2026-12-12T22:37:10Z", status="COMPLETED", run=2):
    return dict(workflowName=workflow, name=name, status=status, conclusion=conclusion, startedAt=started,
                detailsUrl=f"https://github.com/o/r/actions/runs/{run}/job/1")


class VerdictTests(unittest.TestCase):
    def verdict(self, *extra, without=()):
        checks = [check(w, n) for w, names in hub.REQUIRED.items() for n in sorted(names) if (w, n) not in without]
        return hub.verdict(dict(headRefOid="h", state="OPEN", mergeStateStatus="CLEAN",
                                statusCheckRollup=[*extra, *checks]), "h")

    def test_a_cancelled_run_replaced_by_a_later_success_is_not_a_failure(self):
        old = check("AC coverage", "ac-coverage", "CANCELLED", "2026-12-12T22:37:08Z", run=1)
        self.assertEqual(self.verdict(old), ("green", []))

    def test_a_cancelled_latest_run_is_a_failure(self):
        new = check("AC coverage", "ac-coverage", "CANCELLED", "2026-12-12T22:37:14Z", run=3)
        self.assertEqual(self.verdict(new), ("failed", [new]))

    def test_a_cancelled_run_is_not_replaced_by_the_same_name_in_another_workflow(self):
        old = check("AC coverage", "guard", "CANCELLED", "2026-12-12T22:37:08Z", run=1)
        self.assertEqual(self.verdict(old, without={("AC coverage", "guard")}), ("failed", [old]))

    def test_an_earlier_failure_still_counts(self):
        old = check("CI", "e2e", "FAILURE", "2026-12-12T22:37:08Z", run=1)
        self.assertEqual(self.verdict(old), ("failed", [old]))

    def test_a_running_replacement_is_waited_for(self):
        old = check("CI", "e2e", "CANCELLED", "2026-12-12T22:37:08Z", run=1)
        new = check("CI", "e2e", "", "2026-12-12T22:37:14Z", status="IN_PROGRESS", run=3)
        self.assertEqual(self.verdict(old, new, without={("CI", "e2e")}), ("wait", []))

    def test_evidence_does_not_link_the_replaced_run(self):
        old = check("Guard", "guard", "CANCELLED", "2026-12-12T22:37:08Z", run=1)
        urls, _ = hub.evidence(dict(statusCheckRollup=[old, check("Guard", "guard")]), ui=False)
        self.assertEqual(urls, "https://github.com/o/r/actions/runs/2")

    def test_evidence_stays_the_same_when_editing_the_body_reruns_ac_coverage(self):
        checks = [check("CI", "backend", run=2), check("AC coverage", "ac-coverage", run=3)]
        rerun = check("AC coverage", "ac-coverage", started="2026-12-12T23:10:18Z", run=4)
        before = hub.evidence(dict(statusCheckRollup=checks), ui=False)
        self.assertEqual(hub.evidence(dict(statusCheckRollup=[*checks, rerun]), ui=False), before)
        self.assertIn("/runs/2", before[0])


if __name__ == "__main__":
    unittest.main()
