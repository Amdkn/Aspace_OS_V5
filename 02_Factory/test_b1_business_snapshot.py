import json
import subprocess
import sys
import unittest
from pathlib import Path

from b1_business_snapshot import build


def fixture():
    return {"business_id": "sample", "domains": [
        {"id": f"domain-{i}", "label": f"Domain {i}"} for i in range(8)
    ], "reports": []}


def report(i=1, **changes):
    return {"business_id": "sample", "domain_id": f"domain-{i}", "state": "active", **changes}


class TestBusinessSnapshot(unittest.TestCase):
    def test_all_eight_remain_visible_and_unreported(self):
        view = build(fixture())
        self.assertEqual(len(view["domains"]), 8)
        self.assertEqual(len(view["missing_reports"]), 8)
        self.assertEqual(view["reported_count"], 0)

    def test_decisions_and_unverified_results(self):
        data = fixture()
        data["reports"] = [
            report(decision="B1 arbitration", depends_on=["domain-2"]),
            {**report(2), "state": "reported_done", "evidence": "source receipt"},
        ]
        view = build(data)
        self.assertEqual(view["domains"][2]["state"], "reported_done")
        self.assertEqual(view["domains"][1]["depends_on"], ["domain-2"])
        self.assertEqual(view["decisions_for_b1"], [{"domain_id": "domain-1", "decision": "B1 arbitration"}])
        self.assertEqual(view["reported_count"], 2)

    def test_no_cross_business_or_duplicate_report(self):
        for reports in [[{**report(), "business_id": "another"}], [report(), report()]]:
            with self.subTest(reports=reports), self.assertRaises(ValueError):
                build({**fixture(), "reports": reports})

    def test_invalid_taxonomy_dependency_or_state(self):
        data = fixture()
        for bad in [
            {**data, "domains": data["domains"][:-1]},
            {**data, "domains": [data["domains"][0]] * 8},
            {**data, "reports": [report(depends_on=["unknown"])]},
            {**data, "reports": [{**report(), "state": "verified"}]},
        ]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                build(bad)

    def test_cli_is_order_independent_and_rejects_invalid_input(self):
        cmd = [sys.executable, str(Path(__file__).with_name("b1_business_snapshot.py"))]
        data = fixture()
        data["reports"] = [report(0), report(4)]
        def run(payload):
            return subprocess.run(cmd, input=json.dumps(payload), text=True, capture_output=True)
        first = run(data)
        data["reports"].reverse()
        second = run(data)
        self.assertEqual((first.returncode, second.returncode), (0, 0))
        self.assertEqual(first.stdout, second.stdout)
        rejected = run({"business_id": "sample", "reports": []})
        self.assertEqual(rejected.returncode, 2)
        self.assertEqual(rejected.stdout, "")
