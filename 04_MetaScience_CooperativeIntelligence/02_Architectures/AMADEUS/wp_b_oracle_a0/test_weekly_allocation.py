"""Offline synthetic coverage; no personal, calendar or Oracle rows."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from weekly_allocation import DOMAINS, OPERATING_SYSTEMS, allocate_week


def candidate(domain, rank, minutes, *, cid=None, os="Tech", when="2026-12-06"):
    return dict(domain=domain, os=os, rank=rank, minutes=minutes,
                candidate_id=cid or domain, evidence_ref=f"synthetic:{domain}",
                owner_ref=f"synthetic:owner:{domain}", action="synthetic:verify_delivery",
                observed_on=when)


def document(items, *, budget=30):
    return dict(as_of="2026-12-06", capacity_minutes=budget,
                freshness_days=7, candidates=items)


class AllocationTests(unittest.TestCase):
    def test_empty_context_researches_every_domain(self):
        p = allocate_week(document([]))
        self.assertEqual(tuple(row["domain"] for row in p["domains"]), DOMAINS)
        self.assertTrue(all(row["state"] == "seek_evidence" for row in p["domains"]))
        self.assertEqual(p["unused_minutes"], 30)
        self.assertEqual(set(p["by_os"]), set(OPERATING_SYSTEMS))

    def test_budget_and_each_os(self):
        items = [candidate("LD01", 1, 10), candidate("LD02", 2, 10, os="Life"),
                 candidate("LD03", 3, 11, os="Areas/Business"),
                 candidate("LD04", 4, 8, os="Areas/Business")]
        p = allocate_week(document(items))
        self.assertEqual(p["by_os"], {"Tech": 10, "Life": 10, "Areas/Business": 8})
        self.assertEqual(p["unused_minutes"], 2)
        self.assertEqual(p["domains"][2]["state"], "not_allocated_capacity")
        self.assertEqual(p, allocate_week(document(list(reversed(items)))))

    def test_multiple_candidates_do_not_spend_twice_on_one_domain(self):
        items = [candidate("LD01", 1, 8, cid="A"), candidate("LD01", 2, 8, cid="B"),
                 candidate("LD02", 3, 8)]
        p = allocate_week(document(items, budget=16))
        self.assertEqual([r.get("candidate_id") for r in p["domains"][:2]], ["A", "LD02"])
        self.assertEqual(p["unused_minutes"], 0)

    def test_stale_input_does_not_stop_independent_work(self):
        p = allocate_week(document([candidate("LD01", 1, 8, when="2026-11-21"),
                                    candidate("LD08", 2, 8)]))
        self.assertEqual(p["domains"][0]["state"], "seek_evidence")
        self.assertEqual(p["domains"][7]["candidate_id"], "LD08")

    def test_malformed_time_authority_and_cost_are_rejected(self):
        for item in [candidate("LD00", 1, 8), candidate("LD01", 1, True),
                     candidate("LD01", 1, 8, os="Other"),
                     candidate("LD01", 1, 8, when="2026-12-07")]:
            with self.subTest(item=item), self.assertRaises(ValueError):
                allocate_week(document([item]))

    def test_duplicate_id_is_rejected(self):
        with self.assertRaises(ValueError):
            allocate_week(document([candidate("LD01", 1, 8, cid="same"),
                                    candidate("LD02", 2, 8, cid="same")]))

    def test_command_line_bounded_projection(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "inputs.json"
            item = candidate("LD01", 1, 8)
            item["not_part_of_the_projection"] = "not for output"
            src.write_text(json.dumps(document([item])), encoding="utf-8")
            exe = Path(__file__).with_name("weekly_allocation.py")
            report = json.loads(subprocess.check_output([sys.executable, str(exe), str(src)], text=True))
        self.assertEqual(report["mode"], "observation_only")
        self.assertEqual(report["domains"][0]["allocated_minutes"], 8)
        self.assertEqual(report["domains"][0]["owner_ref"], "synthetic:owner:LD01")
        self.assertEqual(report["domains"][1]["next_action"], "collect_current_domain_evidence")
        self.assertNotIn("not for output", json.dumps(report))


if __name__ == "__main__":
    unittest.main()
