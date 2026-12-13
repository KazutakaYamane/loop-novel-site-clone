import fcntl
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import monitor


class ActivityTests(unittest.TestCase):
    def read(self, jobs, tags=(), models=None, running=True, research=None):
        items = [dict(id=1, tags=list(tags))]
        with patch.object(monitor, "local", return_value=(running, jobs, research or {}, models or {}, 1)):
            return monitor.snapshot(None, None, dict(issues=items), {})

    def test_ready_including_answered_is_queued(self):
        for phase in ("new", "escalated", "replan"):
            data = self.read({1: dict(phase=phase)}, ["loop:ready"])
            self.assertEqual(data["activity"], "queued")
            self.assertFalse(data["actions"])

    def test_saved_phase_is_not_a_running_worker(self):
        self.assertEqual(self.read({1: dict(phase="review")})["activity"], "queued")
        self.assertEqual(self.read({1: dict(phase="ci", worker=True)})["activity"], "ci")
        self.assertEqual(self.read({1: dict(phase="retry")})["activity"], "retry")
        self.assertEqual(self.read({1: dict(phase="implement", retry_at=10**12)})["activity"], "retry")

    def test_worker_takes_priority_over_waits(self):
        data = self.read({1: dict(phase="ci"), 2: dict(phase="review", worker=True)})
        self.assertEqual(data["activity"], "working")
        self.assertEqual({row["id"]: row["activity"] for row in data["rows"]}, {1: "ci", 2: "working"})

    def test_stopped_and_isolated_are_not_working(self):
        job = dict(phase="implement", worker=True)
        self.assertEqual(self.read({1: job}, running=False)["activity"], "stopped")
        self.assertEqual(self.read({1: dict(job, isolated=True)})["activity"], "waiting")

    def test_research_needs_active_model(self):
        rows = {1: dict(research="investigating")}
        self.assertEqual(self.read({}, ["enhancement"], research=rows)["activity"], "queued")
        models = {1: {"plan": dict(active=True)}}
        self.assertEqual(self.read({}, ["enhancement"], models, research=rows)["activity"], "working")

    def test_worker_lock_file_alone_does_not_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "worker-1.lock"
            self.assertFalse(monitor.locked(path))
            with path.open("a") as worker:
                fcntl.flock(worker, fcntl.LOCK_EX)
                self.assertTrue(monitor.locked(path))
            self.assertFalse(monitor.locked(path))
