"""Regression tests for what a local gws version probe actually proves."""
import subprocess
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
