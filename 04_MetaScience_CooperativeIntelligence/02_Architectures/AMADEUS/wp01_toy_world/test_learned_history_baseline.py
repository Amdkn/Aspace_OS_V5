import unittest

from learned_history_baseline import REGIMES, TEST, TRAIN, evaluate, fit, samples


class LearnedHistoryBaselineTest(unittest.TestCase):
    def test_frozen_rule_answers_to_cue_not_the_test_label(self):
        self.assertTrue(set(TRAIN).isdisjoint(TEST))
        fixed, rules, counts = fit(samples(TRAIN, 8, "train"))
        self.assertEqual(fixed, "reassign")
        self.assertEqual(rules, {0: "repair", 1: "reassign"})
        self.assertEqual(sum(v.total() for v in counts.values()), 200)

    def test_shift_reverses_value_without_changing_success(self):
        fixed, rules, _ = fit(samples(TRAIN, 8, "train"))
        results = {name: evaluate(TEST, reliability, fixed, rules)
                   for name, reliability in REGIMES.items()}
        self.assertLess(results["aligned"]["delta_history_vs_current_pct"], 0)
        self.assertGreater(results["inverted"]["delta_history_vs_current_pct"], 0)
        for result in results.values():
            self.assertEqual(result["worlds"], 400)
            self.assertEqual(result["policies"]["current_only"]["committed"], 400)
            self.assertEqual(result["policies"]["history_frozen"]["committed"], 400)
