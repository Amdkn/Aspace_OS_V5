import unittest

from causal_history_control import EARLY, LATE, TRACE, measure, paired_world


class CausalHistoryControlTest(unittest.TestCase):
    def test_current_observation_cannot_reveal_condition(self):
        self.assertEqual(TRACE[EARLY][-1], TRACE[LATE][-1])
        self.assertEqual(paired_world(300, EARLY).observe(), paired_world(300, LATE).observe())

    def test_history_improves_over_both_fixed_actions_and_swapped_cue(self):
        report = measure()
        self.assertEqual(report, measure())
        self.assertEqual((report["matched_pairs"], report["worlds"], report["episodes"]), (3, 6, 24))
        self.assertGreater(report["history_saved_cost_vs_best_fixed_action"], 0)
        self.assertLess(report["totals"]["history"]["cost"], report["totals"]["swapped_history"]["cost"])
        for outcome in report["totals"].values():
            self.assertEqual(outcome["committed"], 6)
