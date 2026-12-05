import json
import subprocess
import unittest
from unittest.mock import patch

import gws_tasks_road_to_market_activator as probe


class TaskEvidenceTest(unittest.TestCase):
    def test_missing_tool(self):
        with patch.object(probe.shutil, "which", return_value=None):
            self.assertEqual(probe.build_report()["tasklist_observation"], "CLI_UNAVAILABLE")

    def test_catalog_responses_never_claim_task_completion(self):
        target = {"id": "local-fixture", "title": probe.TASKLIST}
        rows = [
            ({"items": [target]}, "FOUND"),
            ({"items": [target, {**target, "id": "other"}]}, "AMBIGUOUS"),
            ({"items": [target], "nextPageToken": "opaque"}, "INCOMPLETE_LIST"),
            ({}, "NOT_FOUND"),
            ({"items": [{"id": "x", "title": "Other"}]}, "NOT_FOUND"),
            ({"items": [{"title": probe.TASKLIST, "id": ""}]}, "INVALID_RESPONSE"),
            ({"items": None}, "INVALID_RESPONSE"),
            ({"error": "opaque"}, "INVALID_RESPONSE"),
            ([], "INVALID_RESPONSE"),
        ]
        for payload, expected in rows:
            with self.subTest(expected=expected), patch.object(
                probe.shutil, "which", return_value="/test/gws"
            ), patch.object(probe.subprocess, "run", return_value=subprocess.CompletedProcess(
                [], 0, json.dumps(payload), ""
            )) as run:
                report = probe.build_report()
                self.assertEqual(report["tasklist_observation"], expected)
                self.assertEqual(report["remote_task_statuses"], "NOT_CHECKED")
                self.assertEqual(report["remote_writes_attempted"], 0)
                self.assertEqual(report["local_plan"]["classification"], "PLAN_ONLY")
                self.assertNotIn("local-fixture", json.dumps(report))
                run.assert_called_once()
                self.assertEqual(run.call_args.args[0], ["/test/gws", "tasks", "tasklists", "list"])

    def test_process_failure_and_invalid_json(self):
        with patch.object(probe.shutil, "which", return_value="/test/gws"):
            with patch.object(probe.subprocess, "run", side_effect=subprocess.TimeoutExpired("gws", 10)):
                self.assertEqual(probe.probe_tasklist(), "READ_FAILED")
            for rc, payload, expected in [(1, "{}", "READ_FAILED"), (0, "invalid", "INVALID_RESPONSE")]:
                with patch.object(probe.subprocess, "run", return_value=subprocess.CompletedProcess([], rc, payload, "")):
                    self.assertEqual(probe.probe_tasklist(), expected)


if __name__ == "__main__":
    unittest.main()
