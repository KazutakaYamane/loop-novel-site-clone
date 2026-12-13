import json
import os
import sys
import unittest
from unittest.mock import patch

import agents
import quota

USAGE = dict(input_tokens=8, cache_creation_input_tokens=142962, cache_read_input_tokens=223095, output_tokens=4454)
FULL = 1.277427


def assistant(message, **usage):
    return dict(type="assistant", message=dict(id=message, usage=usage))


class CostTests(unittest.TestCase):
    def run_claude(self, *events):
        script = "import sys\nsys.stdin.read()\n" + "".join(f"print({json.dumps(json.dumps(e))}, flush=True)\n" for e in events)
        budget = dict(seconds=0, usd=1.0)
        with patch.object(agents, "command", return_value=[sys.executable, "-c", script]), \
                patch.object(quota, "claude_decision", return_value=dict(available=True)), \
                patch.object(quota, "probe", return_value={}), \
                patch.object(quota, "select", return_value=("claude-opus-5-5", "high")), \
                patch.object(quota, "selection_reason", return_value="試験"), \
                patch.object(quota, "record_claude", return_value=80), patch.dict(os.environ):
            try:
                agents.run("review", "", "claude", budget, lambda: None)
            except quota.Stop as error:
                return budget, str(error)
        return budget, None

    def test_prices_reproduce_a_recorded_cost(self):
        self.assertAlmostEqual(agents.price(USAGE), FULL, places=6)

    def test_an_interrupted_run_is_charged_an_estimate_instead_of_the_whole_budget(self):
        first = dict(input_tokens=2, cache_creation_input_tokens=100000, cache_read_input_tokens=0, output_tokens=2)
        second = dict(input_tokens=2, cache_creation_input_tokens=1000, cache_read_input_tokens=100000, output_tokens=2)
        budget, error = self.run_claude(assistant("a", **first), assistant("a", **first), assistant("b", **second),
                                        dict(type="rate_limit_event"))
        one = 0.8 + 0.000008 + agents.ASSUMED_OUTPUT * 20e-6
        two = 0.028 + 0.000008 + agents.ASSUMED_OUTPUT * 20e-6
        self.assertEqual(error, "Claude 80% 到達")
        self.assertAlmostEqual(budget["usd"], 1.0 + one * 2 + two, places=6)
        self.assertTrue(budget["runs"][-1]["cost_estimated"])

    def test_a_run_interrupted_before_any_response_is_still_charged(self):
        budget, _ = self.run_claude(dict(type="rate_limit_event"))
        self.assertAlmostEqual(budget["usd"], 1.0 + agents.UNSEEN_COST)

    def test_a_finished_run_is_charged_the_reported_cost(self):
        budget, error = self.run_claude(assistant("a", **USAGE), dict(
            type="result", result="{}", is_error=False, total_cost_usd=0.5, usage=USAGE))
        self.assertIsNone(error)
        self.assertAlmostEqual(budget["usd"], 1.5)
        self.assertNotIn("cost_estimated", budget["runs"][-1])


if __name__ == "__main__":
    unittest.main()
