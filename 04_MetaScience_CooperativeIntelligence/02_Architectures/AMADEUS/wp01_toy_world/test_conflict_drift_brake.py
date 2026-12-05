import unittest
from conflict_drift_brake import DriftBrake, WINDOW, measure


class DriftBrakeTest(unittest.TestCase):
    def test_unobserved_or_unselected_outcomes_cannot_trip(self):
        gate = DriftBrake("reassign", {0: "repair", 1: "reassign"})
        for i in range(30):
            gate.observe("reassign", 1, i)
        self.assertIsNone(gate.tripped_at)
        for i in range(WINDOW):
            gate.observe("repair", 1, i)
        self.assertEqual(gate.tripped_at, WINDOW - 1)
        self.assertEqual(gate.choose((0, 0)), "reassign")

    def test_reproducible_stable_and_shift_outcomes(self):
        report = measure()
        self.assertIsNone(report["stable"]["trip_at_zero_based_episode"])
        shifted = report["inverted_then_restored"]
        self.assertTrue(400 <= shifted["trip_at_zero_based_episode"] < 800)
        self.assertLess(shifted["phases"][1]["policies"]["history_braked"]["cost"],
                        shifted["phases"][1]["policies"]["history_frozen"]["cost"])
        for run in (report["stable"], shifted):
            for phase in run["phases"]:
                self.assertTrue(all(v["committed"] == 400 for v in phase["policies"].values()))
