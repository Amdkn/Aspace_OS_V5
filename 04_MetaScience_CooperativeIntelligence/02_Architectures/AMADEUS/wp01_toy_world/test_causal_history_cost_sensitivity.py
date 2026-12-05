import unittest
from fractions import Fraction

from causal_history_control import measure
from causal_history_cost_sensitivity import sensitivity


class HistoryCostSensitivityTest(unittest.TestCase):
    def test_exact_tie_and_information_budget(self):
        report = sensitivity(measure())
        self.assertEqual(report["free_signal_break_even_accuracy"], "2/3")
        self.assertEqual(report["perfect_signal_fee_for_tie"], "1/2")
        rows = {r["signal_accuracy"]: r["fee_headroom_for_tie"] for r in report["rows"]}
        self.assertEqual(rows, {"1/2": "-1/4", "2/3": "0", "3/4": "1/8",
                                "9/10": "7/20", "1": "1/2"})

    def test_rejects_invalid_domain_or_mismatched_success(self):
        original = measure()
        with self.assertRaises(ValueError):
            sensitivity(original, [Fraction(3, 2)])
        original["totals"]["history"]["committed"] = 0
        with self.assertRaises(ValueError):
            sensitivity(original)
