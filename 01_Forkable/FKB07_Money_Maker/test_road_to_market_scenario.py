import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import aspace_road_to_market_engine as engine


class ScenarioEvidenceTest(unittest.TestCase):
    def test_projection_preserves_plan_without_claiming_execution(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            with patch.object(engine, "RTM_STATE_OUT", path):
                plan = engine.build_road_to_market_plan()
            data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["execution_status"], "PLAN_ONLY")
        self.assertEqual(data["dispatch_basis"], "NOT_VERIFIED")
        self.assertEqual(data["projection_basis"], "DECLARED_SCENARIOS_NOT_FORECASTS")
        self.assertEqual(data["total_target_accounts"], 100)
        self.assertEqual([c["planned_paid_accounts"] for c in data["campaigns"]], [4, 4, 6, 4, 3])
        for c in data["campaigns"]:
            self.assertEqual(c["expected_conversion_rate"], c["planned_paid_accounts"] / c["target_accounts_count"])
            self.assertEqual(c["projected_mrr_usd"], c["monthly_price_usd"] * c["planned_paid_accounts"])
        self.assertEqual(data["total_projected_mrr_usd"], 5594)
        self.assertEqual(data["total_projected_arr_usd"], 67128)
        self.assertEqual(data, plan.to_dict())
        self.assertFalse(any("timesfm" in k for k in data))

    def test_invalid_paid_count_is_rejected(self):
        with self.assertRaises(ValueError):
            engine.GtmCampaign("x", "offer", "segment", "engine", 0, 10, "asset", 1, 2)
