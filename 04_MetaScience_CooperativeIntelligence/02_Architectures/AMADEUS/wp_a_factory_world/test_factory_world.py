"""Unit tests for AMADEUS WP-A Factory World (offline, stdlib only).

Run: python3 -m unittest -v test_factory_world.py   (from this directory)
"""
import copy
import json
import math
import re
import shutil
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import baselines  # noqa: E402
import build_dataset as bd  # noqa: E402

DATA = HERE / "data"
SPLIT_ORDER = {"train": 0, "calibration": 1, "holdout": 2}


def ts(v):
    return datetime.strptime(v, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def load_rows(family):
    return [json.loads(x) for x in (DATA / f"{family}.jsonl").read_text("utf-8").splitlines()]


def truncate_prs(prs, t):
    """Independent re-implementation of 'the world as seen at t': PRs opened after t
    do not exist; merges/closures after t have not happened."""
    out = []
    for p in prs:
        if ts(p["created_at"]) > t:
            continue
        q = copy.deepcopy(p)
        for k in ("merged_at", "closed_at"):
            if q[k] is not None and ts(q[k]) > t:
                q[k] = None
        # fields that only exist in the final state are wiped as well
        for k in ("draft", "changed_files", "additions", "deletions", "check_runs_total",
                  "check_run_conclusions", "title", "head_sha"):
            q[k] = None
        out.append(q)
    return out


class FactoryWorldTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((DATA / "manifest.json").read_text("utf-8"))
        cls.snapshot = json.loads((DATA / "raw_snapshot.json").read_text("utf-8"))
        cls.rows = {f: load_rows(f) for f in bd.FAMILIES}

    # ---------------------------------------------------- reproducibility --
    def test_manifest_sha_reproducible(self):
        files, manifest = bd.build()
        files2, manifest2 = bd.build()
        self.assertEqual(files, files2)
        self.assertEqual(manifest, manifest2)
        self.assertEqual(manifest, self.manifest)
        for family, meta in self.manifest["families"].items():
            on_disk = (DATA / meta["file"]).read_bytes()
            self.assertEqual(files[meta["file"]], on_disk, family)
            self.assertEqual(bd.sha256_bytes(on_disk), meta["sha256"], family)
        raw = (DATA / "raw_snapshot.json").read_bytes()
        self.assertEqual(bd.sha256_bytes(raw), self.manifest["snapshot"]["sha256"])

    def test_baseline_metrics_reproducible(self):
        fresh = json.loads(json.dumps(baselines.run_all(), sort_keys=True))
        committed = json.loads((DATA / "baseline_results.json").read_text("utf-8"))
        self.assertEqual(fresh, committed)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_metrics_match_decision_eval_mjs(self):
        committed = json.loads((DATA / "baseline_results.json").read_text("utf-8"))
        check = baselines.crosscheck(committed)
        self.assertEqual(check["status"], "PASS", check)

    def test_python_metric_mirror_on_decision_eval_fixture(self):
        rows = [{"probabilities": [.8, .2], "target": 0}, {"probabilities": [.6, .4], "target": 1}]
        r = baselines.evaluate(rows, 10, .7)
        self.assertAlmostEqual(r["accuracy"], .5)
        self.assertAlmostEqual(r["brier"], .4)
        self.assertAlmostEqual(r["ece"], .4)
        self.assertAlmostEqual(r["coverage"], .5)
        self.assertAlmostEqual(r["selectiveRisk"], 0)
        self.assertAlmostEqual(r["nll"], -math.log(.32) / 2)
        for bad in ([.8, .8], [float("nan"), 0], [-.2, 1.2]):
            with self.assertRaises(ValueError):
                baselines.evaluate([{"probabilities": bad, "target": 0}])

    # ------------------------------------------------------------- splits --
    def test_splits_disjoint_and_time_ordered(self):
        for family, rows in self.rows.items():
            ids = [r["question_id"] for r in rows]
            self.assertEqual(len(ids), len(set(ids)), family)
            by = {s: [r for r in rows if r["split"] == s] for s in SPLIT_ORDER}
            for s in SPLIT_ORDER:
                self.assertTrue(by[s], f"{family}/{s} empty")
                self.assertEqual(len(by[s]), self.manifest["families"][family]["splits"][s]["n"])
            self.assertLess(max(r["observed_at"] for r in by["train"]),
                            min(r["observed_at"] for r in by["calibration"]), family)
            self.assertLess(max(r["observed_at"] for r in by["calibration"]),
                            min(r["observed_at"] for r in by["holdout"]), family)
            # file order is chronological and grouped by split
            keys = [(SPLIT_ORDER[r["split"]], r["observed_at"], r["question_id"]) for r in rows]
            self.assertEqual(keys, sorted(keys), family)

    def test_purge_no_label_known_after_next_split_starts(self):
        for family, rows in self.rows.items():
            first = {s: min(r["observed_at"] for r in rows if r["split"] == s) for s in SPLIT_ORDER}
            for r in rows:
                if r["split"] == "train":
                    self.assertLess(r["label"]["resolved_at"], first["calibration"], r["question_id"])
                if r["split"] == "calibration":
                    self.assertLess(r["label"]["resolved_at"], first["holdout"], r["question_id"])
                self.assertLessEqual(r["label"]["resolved_at"], self.snapshot["snapshot_time"])

    # ------------------------------------------------------------ leakage --
    def test_no_label_leakage_pr_families(self):
        """Every PR query's features recomputed from an independently truncated
        world (nothing after observed_at exists) must equal the committed ones."""
        prs = self.snapshot["pull_requests"]
        checked = 0
        for family in ("pr_outcome_24h", "pr_merge_latency"):
            for r in self.rows[family]:
                t = ts(r["observed_at"])
                number = int(r["mission_id"].rsplit("/", 1)[1])
                world = truncate_prs(prs, t)
                me = next(p for p in world if p["number"] == number)
                self.assertIsNone(me["merged_at"])  # own outcome invisible at t
                self.assertIsNone(me["closed_at"])
                self.assertEqual(bd.pr_features(bd.pr_view(world, t), number, t), r["features"],
                                 r["question_id"])
                self.assertGreater(r["label"]["resolved_at"], r["observed_at"])
                checked += 1
        self.assertEqual(checked, sum(len(self.rows[f]) for f in ("pr_outcome_24h", "pr_merge_latency")))

    def test_no_label_leakage_pulse_family(self):
        prs, pulses = self.snapshot["pull_requests"], self.snapshot["pulse_commits"]
        index = {p["sha"]: i for i, p in enumerate(pulses)}
        for r in self.rows["pulse_next"]:
            t = ts(r["observed_at"])
            i = index[r["observation_ref"].rsplit("/", 1)[1]]
            prefix = copy.deepcopy(pulses[:i + 1])
            self.assertTrue(all(ts(p["committed_at"]) <= t for p in prefix))
            feats = bd.pulse_features(prefix, bd.pr_view(truncate_prs(prs, t), t), t)
            self.assertEqual(feats, r["features"], r["question_id"])
            self.assertGreater(r["label"]["resolved_at"], r["observed_at"])

    def test_future_mutation_does_not_move_holdout_features(self):
        """Adversarial check: rewrite the whole future after each holdout observation
        (flip outcomes, invent PRs, relabel later pulses) -- features must not move."""
        for family in bd.FAMILIES:
            for r in (x for x in self.rows[family] if x["split"] == "holdout"):
                t = ts(r["observed_at"])
                snap = copy.deepcopy(self.snapshot)
                for p in snap["pull_requests"]:
                    for k in ("merged_at", "closed_at"):
                        if p[k] is None or ts(p[k]) > t:
                            p[k] = "2099-01-01T00:00:00Z" if p[k] is None else None
                snap["pull_requests"].append({**snap["pull_requests"][-1], "number": 9999,
                                              "created_at": "2099-01-02T00:00:00Z"})
                for p in snap["pulse_commits"]:
                    if ts(p["committed_at"]) > t:
                        p["class"] = "AVANCEMENT" if p["class"] != "AVANCEMENT" else "SAISINE"
                if family == "pulse_next":
                    i = next(k for k, p in enumerate(snap["pulse_commits"])
                             if p["sha"] == r["observation_ref"].rsplit("/", 1)[1])
                    feats = bd.pulse_features(snap["pulse_commits"][:i + 1],
                                              bd.pr_view(snap["pull_requests"], t), t)
                else:
                    number = int(r["mission_id"].rsplit("/", 1)[1])
                    feats = bd.pr_features(bd.pr_view(snap["pull_requests"], t), number, t)
                self.assertEqual(feats, r["features"], r["question_id"])

    def test_features_exclude_outcome_and_final_state_fields(self):
        forbidden = re.compile(r"merged_at|closed_at|(^|_)label($|_)|resolved|draft|changed_files|additions|"
                               r"deletions|check_run|title|outcome|latency")
        for family, rows in self.rows.items():
            for k in rows[0]["features"]:
                self.assertIsNone(forbidden.search(k), f"{family}: {k}")

    # ------------------------------------------------------------- schema --
    def test_decision_query_schema(self):
        required = {"schema", "mission_id", "state_version", "observation_ref", "question_id",
                    "kind", "options", "budget", "constraints", "provenance", "family",
                    "observed_at", "features", "label", "split"}
        snap_sha = self.manifest["snapshot"]["sha256"]
        for family, rows in self.rows.items():
            spec_ids = [o for o, _ in bd.FAMILIES[family]["options"]]
            for r in rows:
                self.assertEqual(set(r), required, r["question_id"])
                self.assertIn(r["kind"], {"choice", "binary", "ordinal"})
                self.assertEqual(r["kind"], bd.FAMILIES[family]["kind"])
                ids = [o["id"] for o in r["options"]]
                self.assertEqual(ids, spec_ids)
                self.assertTrue(all(o["description"] for o in r["options"]))
                if r["kind"] == "binary":
                    self.assertEqual(len(ids), 2)
                self.assertTrue(r["question_id"].startswith(f"wpa.{family}."))
                self.assertRegex(r["state_version"], r"^[0-9a-f]{12}@\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
                self.assertTrue(r["state_version"].endswith(r["observed_at"]))
                self.assertEqual(r["provenance"]["snapshot_sha256"], snap_sha)
                self.assertEqual(r["provenance"]["source_sha"], self.snapshot["source_sha"])
                lab = r["label"]
                self.assertEqual(ids[lab["target"]], lab["option_id"])
                for k, v in r["features"].items():
                    self.assertTrue(isinstance(v, str) or (isinstance(v, (int, float))
                                                          and math.isfinite(v)), f"{k}={v}")

    def test_snapshot_privacy(self):
        text = (DATA / "raw_snapshot.json").read_text("utf-8")
        self.assertLess(len(text.encode()), 2_000_000)
        self.assertNotRegex(text, r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_")
        self.assertNotRegex(text, r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z]{2,}")
        for p in self.snapshot["pull_requests"]:
            self.assertNotIn("body", p)
            self.assertLessEqual(len(p["title"]), 200)

    def test_baseline_probabilities_valid(self):
        res = json.loads((DATA / "baseline_results.json").read_text("utf-8"))
        for family, fam in res["families"].items():
            self.assertEqual(fam["n"]["holdout"], self.manifest["families"][family]["splits"]["holdout"]["n"])
            for name, b in fam["baselines"].items():
                hold = b["holdout"]["threshold_0"]
                self.assertEqual(sum(g["n"] for g in hold["bins"]), hold["n"])
                for row in b["holdout_rows"]:
                    self.assertAlmostEqual(sum(row["probabilities"]), 1.0, places=9)


if __name__ == "__main__":
    unittest.main()
