import json
from pathlib import Path
import unittest
from conflict_drift_brake import WINDOW
from sparse_history_rearm import (PROBE_STRIDE, RECOVERY_WINDOW, RestartableBrake,
                                  measure, STREAMS, PAIRS_PER_PHASE)


class SparseHistoryRearmTest(unittest.TestCase):
    def brake(self):
        gate = RestartableBrake("reassign", {0: "repair", 1: "reassign"})
        for i in range(WINDOW):
            gate.observe(gate.choose((0, 0)), 1, i)
        self.assertEqual(gate.trips, [WINDOW - 1])
        return gate

    def test_unselected_repair_cannot_rearm_and_evidence_can(self):
        gate = self.brake()
        i = WINDOW
        for burst in range(RECOVERY_WINDOW):
            for _ in range(PROBE_STRIDE - 1):
                self.assertEqual(gate.choose((0, 0)), "reassign")
                gate.observe("reassign", 0, i)
                i += 1
            self.assertEqual(gate.choose((0, 0)), "repair")
            gate.observe("repair", 0, i)
            i += 1
        self.assertEqual(gate.rearms, [i - 1])
        self.assertFalse(gate.repair_receipts)

    def test_bad_probes_do_not_rearm(self):
        gate = self.brake()
        for i in range(WINDOW, WINDOW + PROBE_STRIDE * 2 * RECOVERY_WINDOW):
            action = gate.choose((0, 0))
            gate.observe(action, int(action == "repair"), i)
        self.assertFalse(gate.rearms)

    def test_closed_loop_receipt_comparison(self):
        actual = measure()
        saved = Path(__file__).with_name("data") / "wp01_sparse_history_rearm.json"
        self.assertEqual(json.loads(json.dumps(actual)), json.loads(saved.read_text(encoding="utf-8")))
        report = actual["results"]
        self.assertEqual(report["temporary_inversion"]["phases"][:2],
                         report["persistent_inversion"]["phases"][:2])
        for scenario in report.values():
            for phase in scenario["phases"]:
                self.assertTrue(all(v["committed"] == STREAMS * 2 * PAIRS_PER_PHASE
                                    for v in phase.values()))


if __name__ == "__main__":
    unittest.main()
