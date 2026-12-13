import json
import subprocess
import sys
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().with_name("b1_business_snapshot.py")


class CharterViewTests(unittest.TestCase):
    def run_cli(self, charters):
        data = {"business_id": "example", "reports": [],
                "domains": [{"id": str(i), "label": f"Domain {i}"} for i in range(1, 9)],
                "charters": charters}
        return subprocess.run([sys.executable, str(CLI)], input=json.dumps(data),
                              capture_output=True, text=True, timeout=5)

    def charter(self, **updates):
        return {"business_id": "example", "domain_id": "1", "status": "draft",
                "source_ref": "example:charter-1", **updates}

    def test_charter_does_not_count_as_a_sprint_or_staffing_report(self):
        proc = self.run_cli([self.charter()])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        result = json.loads(proc.stdout)
        self.assertEqual(result["reported_count"], 0)
        self.assertEqual(len(result["missing_reports"]), 8)
        self.assertEqual(len(result["charter_view"]["domains"]), 8)
        self.assertEqual(result["charter_view"]["draft_count"], 1)
        self.assertFalse(result["charter_view"]["source_verified_by_snapshot"])
        self.assertEqual(result["charter_view"]["domains"][1]["status"], "not_supplied")

    def test_conflicting_scope_or_status_is_rejected(self):
        for refs in ([self.charter(business_id="other")], [self.charter(domain_id="9")],
                     [self.charter(status="approved")], [self.charter(), self.charter()]):
            with self.subTest(refs=refs):
                proc = self.run_cli(refs)
                self.assertEqual(proc.returncode, 2)
                self.assertFalse(proc.stdout)
