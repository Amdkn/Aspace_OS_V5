"""Offline guardrails for the Life OS heuristic preview."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ipbd_4d_chronos_cascade import Ipbd4DCascader


class IpbdPreviewTests(unittest.TestCase):
    def test_projection_is_pure_and_candidate_does_not_unlock(self):
        engine = Ipbd4DCascader()
        with patch("pathlib.Path.write_text", side_effect=AssertionError("file write")), \
             patch("subprocess.run", side_effect=AssertionError("external execution")):
            result = engine.project_3d_sheets_to_4d_calendar({"LD01": 0.95, "LD02": 0.10}, [])
        self.assertEqual([r.area_code for r in result], [f"LD{i:02d}" for i in range(1,9)])
        self.assertTrue(result[0].muse_review_candidate)
        self.assertEqual(result[0].deal_stage, "3_AUTOMATE_ZERO")
        self.assertFalse(result[1].muse_review_candidate)
        self.assertEqual(result[1].deal_stage, "2_ELIMINATE_ROKTAHK")
        for row in result:
            self.assertFalse(row.muse_liberation_unlocked)
            self.assertNotEqual(row.deal_stage, "4_LIBERATE_MUSE_GWYN")
            self.assertLessEqual(row.chronos2_q10_maintenance_floor, row.chronos2_q50_median_trajectory)
            self.assertLessEqual(row.chronos2_q50_median_trajectory, row.chronos2_q90_upside_horizon)

    def test_cli_sample_replays_without_overwriting_existing_state(self):
        here = Path(__file__).resolve().parent
        with TemporaryDirectory() as d:
            root = Path(d)
            script = root / "02_Factory" / "ipbd_4d_chronos_cascade.py"
            script.parent.mkdir()
            shutil.copyfile(here / script.name, script)
            state = root / "00_Memoire/bundle/areas_os/J1_Jerry_Macro_CrossOS/IPBD_4D_CHRONOS_STATE.json"
            state.parent.mkdir(parents=True)
            sentinel = b'{"classification":"fixture-old-state"}\n'
            state.write_bytes(sentinel)
            first = subprocess.check_output([sys.executable, str(script)])
            second = subprocess.check_output([sys.executable, str(script)])
            self.assertEqual(first, second)
            self.assertEqual(state.read_bytes(), sentinel)
        report = json.loads(first)
        self.assertEqual(report["input_kind"], "SAMPLE_DATA")
        self.assertEqual(report["calculation_kind"], "HEURISTIC_NOT_MODEL_INFERENCE")
        self.assertFalse(report["canonical_state_written"])
        self.assertFalse(report["workspace_synced"])
        self.assertEqual(report["delegations_dispatched"], 0)
        self.assertTrue(all(not p["muse_liberation_unlocked"] for p in report["projections_4d"]))
