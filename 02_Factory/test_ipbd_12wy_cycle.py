"""End-to-end contract tests for an offline Sheets → 12WY → DEAL preview."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from ipbd_4d_chronos_cascade import preview_12wy_cycle


def cycle_fixture():
    ids = [f"LD{i:02d}" for i in range(1, 9)]
    return {
        "scores": {area: .70 for area in ids},
        "calendar": [
            {"week_index": week, "area_code": area,
             "vision_pike_horizon": "H1_12WEEKS_CURIE",
             "ikigai_pillar": "MASTERY_SKILL",
             "planning_una_timeblocks_hours": 2 if week == 1 else 4,
             "planned_execution_rate": .4 if week == 1 else .95}
            for week in range(1, 13) for area in ids
        ],
    }


class CycleContractTests(unittest.TestCase):
    def test_distinct_weeks_and_complete_coverage(self):
        payload = cycle_fixture()
        # Anchor each weekly calculation to its own covariates, regardless of order.
        expected = preview_12wy_cycle(payload)
        payload["calendar"].reverse()
        self.assertEqual(preview_12wy_cycle(payload), expected)
        self.assertEqual([w["week_index"] for w in expected["weeks"]], list(range(1, 13)))
        self.assertEqual([len(w["domains"]) for w in expected["weeks"]], [8] * 12)
        one, twelve = [expected["weeks"][i]["domains"][0] for i in (0, 11)]
        self.assertEqual(one["chronos2_q50_median_trajectory"], .81)
        self.assertEqual(twelve["chronos2_q50_median_trajectory"], .9425)
        self.assertFalse(one["muse_review_candidate"])
        self.assertTrue(twelve["muse_review_candidate"])
        self.assertTrue(all(not d["muse_liberation_unlocked"]
                            for w in expected["weeks"] for d in w["domains"]))

    def test_snapshot_identity_is_order_invariant_but_binds_each_input(self):
        baseline = cycle_fixture()
        baseline["scores"]["LD01"] = 0
        digest = preview_12wy_cycle(baseline)["unsigned_snapshot_sha256"]
        self.assertRegex(digest, r"^[0-9a-f]{64}$")
        reordered = deepcopy(baseline)
        reordered["scores"] = dict(reversed(list(reordered["scores"].items())))
        reordered["scores"]["LD01"] = -0.0
        reordered["calendar"].reverse()
        for row in reordered["calendar"]:
            row["planning_una_timeblocks_hours"] = float(row["planning_una_timeblocks_hours"])
        self.assertEqual(preview_12wy_cycle(reordered)["unsigned_snapshot_sha256"], digest)
        for kind in ("score", "calendar"):
            changed = deepcopy(baseline)
            if kind == "score":
                changed["scores"]["LD08"] = 0.71
            else:
                changed["calendar"][-1]["planned_execution_rate"] = 0.951
            self.assertNotEqual(preview_12wy_cycle(changed)["unsigned_snapshot_sha256"], digest)

    def test_cli_declines_nested_input_without_traceback_or_output(self):
        script = Path(__file__).with_name("ipbd_4d_chronos_cascade.py")
        run_with_small_stack = (
            "import runpy, sys; sys.setrecursionlimit(250); "
            "script = sys.argv.pop(1); runpy.run_path(script, run_name='__main__')"
        )
        proc = subprocess.run([sys.executable, "-c", run_with_small_stack, str(script), "--cycle-stdin"],
                              input="[" * 1000 + "]" * 1000, text=True, capture_output=True)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(proc.stdout, "")
        self.assertRegex(proc.stderr, "cycle JSON nesting is too deep|expected scores and calendar")
        self.assertNotIn("Traceback", proc.stderr)

    def test_rejects_gaps_and_duplicate_cells(self):
        payload = cycle_fixture()
        for replacement in (None, deepcopy(payload["calendar"][1])):
            with self.subTest(replacement=replacement):
                broken = deepcopy(payload)
                broken["calendar"].pop(0)
                if replacement is not None:
                    broken["calendar"].append(replacement)
                with self.assertRaises(ValueError):
                    preview_12wy_cycle(broken)

    def test_rejects_invalid_numeric_or_week_values(self):
        for name, val in (("planned_execution_rate", float("nan")),
                          ("planning_una_timeblocks_hours", 169),
                          ("week_index", True), ("week_index", 13)):
            with self.subTest(field=name):
                payload = cycle_fixture()
                payload["calendar"][0][name] = val
                with self.assertRaises(ValueError):
                    preview_12wy_cycle(payload)

    def test_cli_renders_without_writes(self):
        script = Path(__file__).with_name("ipbd_4d_chronos_cascade.py").resolve()
        payload = cycle_fixture()
        with TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, str(script), "--cycle-stdin"],
                                    input=json.dumps(payload), cwd=tmp, text=True, encoding="utf-8",
                                    capture_output=True, check=True)
            self.assertEqual(list(Path(tmp).iterdir()), [])
        data = json.loads(result.stdout)
        self.assertEqual(data, preview_12wy_cycle(payload))
        self.assertEqual(data["delegations_dispatched"], 0)
        self.assertFalse(data["workspace_synced"])
        self.assertFalse(data["canonical_state_written"])

    def test_cli_rejects_duplicate_json_fields(self):
        script = Path(__file__).with_name("ipbd_4d_chronos_cascade.py").resolve()
        result = subprocess.run([sys.executable, str(script), "--cycle-stdin"],
                                input='{"scores": {}, "scores": {}, "calendar": []}',
                                text=True, encoding="utf-8", capture_output=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("duplicate JSON field", result.stderr)

    def test_identifies_missing_calendar_cells_without_guessing(self):
        payload = cycle_fixture()
        payload["calendar"] = [cell for cell in payload["calendar"]
                               if (cell["week_index"], cell["area_code"])
                               not in ((1, "LD02"), (12, "LD08"))]
        with self.assertRaisesRegex(ValueError, r"^calendar missing 2 cell\(s\): S01: LD02; S12: LD08$"):
            preview_12wy_cycle(payload)

    def test_reports_scores_without_disclosing_unknown_keys_or_values(self):
        payload = cycle_fixture()
        del payload["scores"]["LD01"]
        payload["scores"]["LD02"] = "not-a-score"
        payload["scores"]["not-a-domain"] = 1
        with self.assertRaisesRegex(ValueError, r"^scores: missing LD01; invalid LD02; 1 unknown domain key\(s\)$"):
            preview_12wy_cycle(payload)

    def test_duplicate_calendar_diagnostic_uses_canonical_key(self):
        payload = cycle_fixture()
        payload["calendar"][-1] = deepcopy(payload["calendar"][0])
        with self.assertRaisesRegex(ValueError, r"^duplicate calendar cell S01/LD01$"):
            preview_12wy_cycle(payload)
