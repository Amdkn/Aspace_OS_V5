import json
import subprocess
import sys
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().with_name("gws_lifeos_n8n_dispatcher.py")


def fixture():
    return {
        "schema": "aspace.lifeos.curie.plan-source-projection.v1",
        "source": {"url": "https://docs.google.com/document/d/example",
                   "revision": "r1", "modified_time": "2026-01-01T00:00:00Z"},
        "read_only": True, "calendar_updates": 0, "delegations": 0,
        "quantitative_ipbd_cells_inferred": 0,
        "cards": [{"key": "S01-O1", "week": "S01", "objective": "Synthetic objective",
                   "status": "PLAN_SOURCE_ONLY", "text": "Synthetic tactic",
                   "source": {"tableRow": 2, "tableColumn": 2}}],
    }


class CuriePreviewTests(unittest.TestCase):
    def call(self, data, *args):
        return subprocess.run([sys.executable, str(CLI), "--action", "curie-plan-preview", *args],
                              input=json.dumps(data).encode(), capture_output=True, timeout=5)

    def test_real_entry_point_keeps_provenance_separate_from_execution(self):
        proc = self.call(fixture(), "--vessel", "23_12WY_SNW")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertFalse(result["source_verified_by_preview"])
        self.assertEqual(result["quantitative_ipbd_cells_inferred"], 0)
        self.assertEqual(result["weeks"][0]["objectives"][0]["source"]["tableRow"], 2)

    def test_refuses_duplicate_ids_or_claims_of_execution(self):
        for case in ("duplicate", "executed", "inferred"):
            with self.subTest(case=case):
                data = fixture()
                if case == "duplicate":
                    data["cards"] *= 2
                elif case == "executed":
                    data["cards"][0]["status"] = "DONE"
                else:
                    data["quantitative_ipbd_cells_inferred"] = 1
                proc = self.call(data)
                self.assertEqual(proc.returncode, 2)
                self.assertFalse(proc.stdout)

    def test_refuses_unrelated_vessel(self):
        self.assertEqual(self.call(fixture(), "--vessel", "21_Ikigai_Orville").returncode, 2)
