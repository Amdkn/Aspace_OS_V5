"""Regression tests for what a local gws version probe actually proves."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

from gws_lifeos_n8n_dispatcher import LIFE_OS_GWS_MAP, N8nFiveFamiliesEngine


class LifeOsCliProbeTests(unittest.TestCase):
    def setUp(self):
        self.vessels = list(LIFE_OS_GWS_MAP)

    def check_probe(self, action="live-probe", binary="/fake/gws", answer=None, error=None):
        with patch("gws_lifeos_n8n_dispatcher.shutil.which", return_value=binary):
            engine = N8nFiveFamiliesEngine("test", "ALL_6_VESSELS", action)
        with patch("gws_lifeos_n8n_dispatcher.subprocess.run", return_value=answer,
                   side_effect=error) as run:
            rows = engine.node_3_app_gws_dispatch(self.vessels)
        self.assertEqual([x["vessel_key"] for x in rows], self.vessels)
        self.assertTrue(all(not x["workspace_auth_tested"] for x in rows))
        self.assertTrue(all(not x["workspace_sync_performed"] for x in rows))
        return rows, run

    def test_missing_is_not_auth_or_ready(self):
        rows, run = self.check_probe(binary=None)
        run.assert_not_called()
        self.assertEqual({x["status"] for x in rows}, {"GWS_CLI_MISSING"})

    def test_unrequested_probe_does_not_spawn(self):
        rows, run = self.check_probe(action="sync-cockpit")
        run.assert_not_called()
        self.assertEqual({x["status"] for x in rows}, {"GWS_CLI_PRESENT_NOT_PROBED"})

    def test_success_once_for_all_six_vessels(self):
        rows, run = self.check_probe(answer=subprocess.CompletedProcess([], 0))
        run.assert_called_once_with(["/fake/gws", "--version"], stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, timeout=5)
        self.assertEqual({x["status"] for x in rows}, {"GWS_CLI_VERSION_OK"})

    def test_nonzero_is_failure(self):
        rows, run = self.check_probe(answer=subprocess.CompletedProcess([], 7))
        run.assert_called_once()
        self.assertEqual({(x["status"],x["cli_version_exit_code"]) for x in rows},
                         {("GWS_CLI_VERSION_FAILED",7)})

    def test_timeout(self):
        rows, run = self.check_probe(error=subprocess.TimeoutExpired("gws",5))
        run.assert_called_once()
        self.assertEqual({x["status"] for x in rows}, {"GWS_CLI_VERSION_TIMEOUT"})

    def test_disappearing_executable(self):
        rows, run = self.check_probe(error=FileNotFoundError("not for logs"))
        run.assert_called_once()
        self.assertEqual({x["status"] for x in rows}, {"GWS_CLI_VERSION_UNAVAILABLE"})

    def test_plan_hash_is_not_a_signed_execution_receipt(self):
        engine = N8nFiveFamiliesEngine("schedule", "ALL_6_VESSELS", "sync-cockpit")
        with patch("gws_lifeos_n8n_dispatcher.subprocess.run") as spawn:
            pipeline = engine.run()["pipeline"]
        spawn.assert_not_called()
        core = pipeline["2_core"]
        expected = hashlib.sha256(
            json.dumps(pipeline["1_trigger"], sort_keys=True).encode("utf-8")
        ).hexdigest()
        self.assertEqual(core["evidence_kind"], "PLAN_ONLY")
        self.assertEqual(core["unsigned_trigger_sha256"], expected)
        self.assertNotIn("canary_receipt_r10", core)
        self.assertNotIn("HMAC", core["logic"])
        self.assertTrue(all(not row["workspace_sync_performed"]
                            for row in pipeline["3_app_gws"]))

    def test_reject_unknown_route_in_engine_before_probing(self):
        for vessel, action in (("not-a-vessel", "sync-cockpit"),
                               ("ALL_6_VESSELS", "not-an-action")):
            with self.subTest(vessel=vessel, action=action):
                with patch("gws_lifeos_n8n_dispatcher.shutil.which") as lookup:
                    with self.assertRaises(ValueError):
                        N8nFiveFamiliesEngine("test", vessel, action)
                    lookup.assert_not_called()

    def test_cli_rejects_unknown_route_without_emitting_a_report(self):
        entry = Path(__file__).with_name("gws_lifeos_n8n_dispatcher.py")
        for option in ("--vessel", "--action"):
            with self.subTest(option=option):
                result = subprocess.run([sys.executable, str(entry), option, "unknown", "--stdout-only"],
                                        capture_output=True, text=True, timeout=5)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, "")
                self.assertIn("invalid choice", result.stderr)

    def test_cli_supports_each_known_vessel_in_isolation(self):
        entry = Path(__file__).with_name("gws_lifeos_n8n_dispatcher.py")
        for vessel in self.vessels:
            with self.subTest(vessel=vessel):
                result = subprocess.run([sys.executable, str(entry), "--vessel", vessel,
                                         "--action", "sync-cockpit", "--stdout-only"],
                                        capture_output=True, text=True, timeout=5, check=True)
                pipeline = json.loads(result.stdout)["pipeline"]
                self.assertEqual(pipeline["2_core"]["evidence_kind"], "PLAN_ONLY")
                self.assertEqual([row["vessel_key"] for row in pipeline["3_app_gws"]], [vessel])
