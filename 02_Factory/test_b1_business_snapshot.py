import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from b1_business_snapshot import build, ld01_roles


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

    def test_ceo_distinguishes_transitive_exposure_from_reported_blocker(self):
        data = fixture()
        data["reports"] = [
            report(0, depends_on=["domain-1"]),
            report(1, depends_on=["domain-2", "domain-3"]),
            {**report(2), "state": "blocked"},
        ]
        view = build(data)
        risk = view["dependency_view"]
        self.assertEqual(risk["reported_blocked_domains"], ["domain-2"])
        self.assertEqual(risk["dependency_exposure"][0], {
            "domain_id": "domain-0", "reported_blocked_prerequisites": ["domain-2"],
            "unreported_prerequisites": ["domain-3"],
        })
        self.assertEqual(view["domains"][0]["state"], "active")
        self.assertEqual(view["domains"][3]["state"], "unreported")
        self.assertEqual(risk["cycle_groups"], [])

    def test_cycles_are_grouped_without_hiding_unrelated_work(self):
        data = fixture()
        data["reports"] = [
            report(0, depends_on=["domain-1"]),
            report(1, depends_on=["domain-0"]),
            report(2, depends_on=["domain-0"]),
            report(4, depends_on=["domain-5"]),
            report(5, depends_on=["domain-4"]),
        ]
        view = build(data)
        self.assertEqual(view["dependency_view"]["cycle_groups"], [["domain-0", "domain-1"],
                                                                        ["domain-4", "domain-5"]])
        self.assertEqual(len(view["domains"]), 8)
        data["reports"].reverse()
        self.assertEqual(view, build(data))

    def test_b1_inverts_exposure_without_double_counting_diamond(self):
        data = fixture()
        data["reports"] = [
            report(0, depends_on=["domain-1", "domain-2"]),
            report(1, depends_on=["domain-3", "domain-5"]),
            report(2, depends_on=["domain-3"]),
            {**report(3), "state": "blocked"},
            {**report(4), "state": "blocked"},
            report(6, depends_on=["domain-4"]),
            {**report(7), "state": "blocked"},
        ]
        snapshot = build(data)
        view = snapshot["b1_arbitration"]
        self.assertEqual(view["reported_blocker_reach"], [
            {"domain_id": "domain-3", "label": "Domain 3",
             "dependent_domain_ids": ["domain-0", "domain-1", "domain-2"], "dependent_count": 3},
            {"domain_id": "domain-4", "label": "Domain 4",
             "dependent_domain_ids": ["domain-6"], "dependent_count": 1},
            {"domain_id": "domain-7", "label": "Domain 7",
             "dependent_domain_ids": [], "dependent_count": 0},
        ])
        self.assertEqual(view["missing_report_reach"], [
            {"domain_id": "domain-5", "label": "Domain 5",
             "dependent_domain_ids": ["domain-0", "domain-1"], "dependent_count": 2},
        ])
        self.assertEqual(snapshot["missing_reports"], ["domain-5"])
        self.assertEqual(snapshot["domains"][0]["state"], "active")
        data["reports"].reverse()
        self.assertEqual(snapshot, build(data))

    def test_b1_excludes_cycle_self_and_does_not_invent_missing_reach(self):
        self.assertEqual(build(fixture())["b1_arbitration"]["missing_report_reach"], [])
        data = fixture()
        data["reports"] = [
            {**report(0, depends_on=["domain-1"]), "state": "blocked"},
            report(1, depends_on=["domain-0"]),
            report(2, depends_on=["domain-0"]),
        ]
        view = build(data)
        self.assertEqual(view["b1_arbitration"]["reported_blocker_reach"][0]["dependent_domain_ids"],
                         ["domain-1", "domain-2"])
        self.assertEqual(view["dependency_view"]["cycle_groups"], [["domain-0", "domain-1"]])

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

    def test_selected_rock_keeps_all_eight_domains_and_distinguishes_links(self):
        data = fixture()
        data["rock"] = {"id": "rock-current", "title": "Raise renewal"}
        data["reports"] = [report(0, sprint={"id": "s-1", "rock_id": "rock-current"}),
                           report(1, sprint={"id": "s-2", "rock_id": "rock-prior"}),
                           report(2)]
        result = build(data)
        projection = result["rock_alignment"]
        self.assertEqual(projection["rock"], data["rock"])
        self.assertEqual([row["alignment"] for row in projection["domains"]],
                         ["linked", "different_rock", "unlinked"] + ["unreported"] * 5)
        self.assertEqual(projection["domains"][1]["sprint"]["id"], "s-2")
        self.assertEqual(result["domains"][0]["state"], "active")
        data["reports"].reverse()
        self.assertEqual(build(data), result)

    def test_no_sprint_without_explicit_rock_and_no_implicit_legacy_link(self):
        self.assertNotIn("rock_alignment", build(fixture()))
        bad = report(0, sprint={"id": "s-1", "rock_id": "rock-current"})
        with self.assertRaisesRegex(ValueError, "explicit B1 rock"):
            build(dict(fixture(), reports=[bad]))

    def test_catalog_mode_is_explicitly_ld01_governance(self):
        content = "\n".join(f"- `B2.{i}_Role{i}` (example)" for i in range(1, 9))
        self.assertEqual(len(ld01_roles(content)), 8)
        with self.assertRaises(ValueError):
            ld01_roles(content.replace("B2.3_", "B2.4_"))
        with tempfile.TemporaryDirectory() as tmp:
            catalog = Path(tmp) / "README.md"
            catalog.write_text(content, encoding="utf-8")
            cmd = [sys.executable, str(Path(__file__).with_name("b1_business_snapshot.py")),
                   "--ld01-role-catalog", str(catalog)]
            good = subprocess.run(cmd, input="[]", text=True, capture_output=True)
            self.assertEqual(good.returncode, 0)
            output = json.loads(good.stdout)
            self.assertEqual(output["mode"], "ld01_governance_role_snapshot")
            self.assertEqual(output["business_id"], "LD01-governance")
            self.assertEqual(len(output["missing_reports"]), 8)
            other = [{"business_id": "Marketplace", "domain_id": "B2.1_Role1", "state": "active"}]
            bad = subprocess.run(cmd, input=json.dumps(other), text=True, capture_output=True)
            self.assertEqual(bad.returncode, 2)
            self.assertEqual(bad.stdout, "")
