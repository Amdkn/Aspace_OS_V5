"""WP-A2 tests: run with `python3 -m unittest -v test_nano_adapter.py` from this directory."""
import copy
import json
import math
import sys
import unittest
from pathlib import Path

import numpy as np

import adapter as A
import evaluate as E
import nano_decision as N

HERE = Path(__file__).resolve().parent
WP01 = HERE.parent / "wp01_toy_world"


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.spec, cls.tensors = E.prepare()


class TestAdapter(Base):
    def test_spec_uses_train_only(self):
        mutated = copy.deepcopy(self.data)
        for f in A.FAMILIES:
            for split in ("calibration", "holdout"):
                for r in mutated[f][split]:
                    for k, v in r["features"].items():
                        r["features"][k] = "zz_unseen" if isinstance(v, str) else v * 1000 + 7
                    r["label"]["target"] = 0
        self.assertEqual(A.spec_from_data(mutated), self.spec)
        mutated[A.FAMILIES[0]]["train"][0]["features"]["open_prs"] += 50   # sanity: train does matter
        self.assertNotEqual(A.spec_from_data(mutated), self.spec)

    def test_committed_spec_matches(self):
        self.assertEqual(json.loads(A.SPEC_PATH.read_text("utf-8")), self.spec)

    def test_encoding_ignores_labels_and_post_observation_fields(self):
        for f in A.FAMILIES:
            for r in self.data[f]["holdout"][:5]:
                blind = {k: r[k] for k in ("family", "features", "options")}
                x0, m0 = A.encode_query(self.spec, r)
                x1, m1 = A.encode_query(self.spec, blind)
                self.assertTrue(np.array_equal(x0, x1) and np.array_equal(m0, m1))

    def test_option_mask_and_vocab(self):
        for f in A.FAMILIES:
            x, m = A.encode_query(self.spec, self.data[f]["train"][0])
            k = len(self.spec["options"][f])
            self.assertEqual(m.tolist(), [True] * k + [False] * (A.MAX_OPTIONS - k))
            self.assertFalse(x[k:].any())
        bad = copy.deepcopy(self.data["pulse_next"]["train"][0])
        bad["options"] = bad["options"][::-1]
        with self.assertRaises(ValueError):
            A.encode_query(self.spec, bad)


class TestNanoMath(Base):
    def test_trunk_mirrors_wp01_nano(self):
        sys.path.insert(0, str(WP01))
        from nano_4x128_cpu import FEATURES, TASKS, Nano
        rng = np.random.default_rng(5)
        ref = Nano(np.random.default_rng(17), "4x128")
        mine = N.NanoDecision(np.random.default_rng(0), FEATURES, 3, "4x128")
        for k in ref.p:
            if k in mine.p:
                mine.p[k] = ref.p[k].copy()
        x = rng.standard_normal((6, TASKS, FEATURES)).astype(np.float32)
        valid = rng.random((6, TASKS)) < 0.7
        valid[:, 0] = True
        _, cache = ref.forward(x, valid)
        z_mine, _ = mine.trunk(x, valid)
        np.testing.assert_allclose(z_mine, cache[5], rtol=0, atol=1e-6)

    def test_gradients_match_finite_differences(self):
        rng = np.random.default_rng(1)
        m = N.NanoDecision(rng, 7, 3, "2x32")
        for k in m.p:
            m.p[k] = m.p[k].astype(np.float64) + rng.standard_normal(m.p[k].shape) * 0.1
        x = rng.standard_normal((5, 4, 7))
        v = np.array([[1, 1, 1, 0], [1, 1, 0, 0], [1, 1, 1, 1], [1, 1, 1, 0], [1, 1, 0, 0]], bool)
        fam, y = np.array([0, 2, 1, 0, 2]), np.array([1, 0, 3, 2, 1])
        _, g = m.gradients(y, *m.forward(x, v, fam))
        for k, p in m.p.items():
            for _ in range(3):
                idx = np.unravel_index(rng.integers(p.size), p.shape)
                old = p[idx]
                p[idx] = old + 1e-6
                a = m.gradients(y, *m.forward(x, v, fam))[0]
                p[idx] = old - 1e-6
                b = m.gradients(y, *m.forward(x, v, fam))[0]
                p[idx] = old
                self.assertAlmostEqual((a - b) / 2e-6, g[k][idx], places=6, msg=k)


class TestTraining(Base):
    def _fit(self, seed, epochs=3):
        x, v, fam, y = self.tensors
        return N.fit(x, v, fam, y, seed=seed, profile="2x32", token_dim=self.spec["token_dim"],
                     n_families=len(A.FAMILIES), epochs=epochs)[0]

    def test_deterministic_training(self):
        a, b, c = self._fit(17), self._fit(17), self._fit(23)
        self.assertEqual(a.weights_sha256(), b.weights_sha256())
        self.assertNotEqual(a.weights_sha256(), c.weights_sha256())
        xs, vs, fs = A.encode_rows(self.spec, self.data["pulse_next"]["holdout"])
        self.assertTrue(np.array_equal(a.forward(xs, vs, fs)[0], b.forward(xs, vs, fs)[0]))

    def test_probabilities_sum_to_one_and_invalid_options_zero(self):
        model = self._fit(41)
        for f in A.FAMILIES:
            xs, vs, fs = A.encode_rows(self.spec, self.data[f]["holdout"])
            k = len(self.spec["options"][f])
            for t in (0.5, 1.0, 3.0):
                p = N.softmax_t(model.forward(xs, vs, fs)[0], t)
                np.testing.assert_allclose(p.sum(axis=1), 1.0, atol=1e-12)
                self.assertTrue(np.all(p[:, k:] == 0.0))
                self.assertTrue(np.all(p[:, :k] > 0.0))


class TestSelective(Base):
    def test_threshold_rule(self):
        # costs: tau=0 -> 2 errors = 2/4; tau=.7 -> 2 abstain*.25 = .125; tau=.95 -> 3*.25
        self.assertEqual(E.choose_threshold([0.6, 0.65, 0.9, 0.95], [0, 0, 1, 1]), 0.9)
        self.assertEqual(E.choose_threshold([0.9, 0.95], [1, 1]), 0.0)
        self.assertEqual(E.choose_threshold([0.9, 0.95], [0, 0]), math.inf)

    def test_threshold_and_temperature_frozen_from_calibration(self):
        flipped = copy.deepcopy(self.data)
        for f in A.FAMILIES:
            k = len(self.spec["options"][f])
            for r in flipped[f]["holdout"]:
                r["label"]["target"] = (r["label"]["target"] + 1) % k
        a = E.run_nano(self.data, self.spec, self.tensors, "2x32", 17, epochs=3)[0]
        b = E.run_nano(flipped, self.spec, self.tensors, "2x32", 17, epochs=3)[0]
        self.assertEqual(a["weights_sha256"], b["weights_sha256"])
        for f in A.FAMILIES:
            fa, fb = a["families"][f], b["families"][f]
            self.assertEqual(fa["temperature"], fb["temperature"])
            self.assertEqual(fa["selective"]["calibration"], fb["selective"]["calibration"])
            self.assertEqual(fa["selective"]["holdout"]["threshold"], fb["selective"]["holdout"]["threshold"])
        self.assertNotEqual(a["families"]["pulse_next"]["holdout"]["accuracy"],
                            b["families"]["pulse_next"]["holdout"]["accuracy"])


class TestResults(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.results = json.loads(E.RESULTS.read_text("utf-8"))

    def test_results_reproducible_2x32_seed17(self):
        fresh = E.run_nano(self.data, self.spec, self.tensors, "2x32", 17)[0]
        stored = next(r for r in self.results["runs"] if r["profile"] == "2x32" and r["seed"] == 17)
        self.assertEqual(json.loads(json.dumps(fresh)), stored)

    def test_results_cover_all_models_and_seeds(self):
        self.assertEqual(len(self.results["runs"]), len(N.PROFILES) * len(N.SEEDS))
        self.assertEqual(self.results["decision_eval_crosscheck"]["status"], "PASS")
        for f in A.FAMILIES:
            models = self.results["families"][f]["models"]
            self.assertIn("nano_decision_4x128", models)
            self.assertIn("nano_decision_2x32", models)
            self.assertIn("baseline_logistic_ts", models)
            for name, m in models.items():
                if name.startswith("nano"):
                    bins = m["ece_bins_per_seed"]["17"]
                    self.assertEqual(len(bins), 10)
                    self.assertEqual(sum(b["n"] for b in bins), self.results["families"][f]["n"]["holdout"])

    def test_decision_estimates_valid(self):
        lines = E.ESTIMATES.read_text("utf-8").splitlines()
        self.assertEqual(len(lines), len(N.PROFILES) * len(N.SEEDS) *
                         sum(len(self.data[f]["holdout"]) for f in A.FAMILIES))
        for line in lines:
            est = json.loads(line)
            fam = est["question_id"].split(".")[1]
            E.validate_estimate(est, self.spec["options"][fam])
            tau = math.inf if est["threshold"] == "inf" else est["threshold"]
            self.assertEqual(est["abstain"], max(d["p"] for d in est["distribution"]) < tau)
            self.assertNotIn("label", est)

    def test_wpa_baselines_reproduced_before_comparison(self):
        stored = json.loads((E.WPA / "data" / "baseline_results.json").read_text("utf-8"))
        rows = E.baseline_rows(self.data, stored)  # raises if any holdout row differs
        self.assertEqual(set(rows["pulse_next"]), {"prior", "markov1", "logistic_ts"})

    def test_no_large_artifacts(self):
        for p in HERE.rglob("*"):
            if p.is_file() and "__pycache__" not in p.parts:
                self.assertLess(p.stat().st_size, 1_000_000, p.name)
                self.assertNotIn(p.suffix, {".npy", ".npz", ".safetensors", ".pt"})


if __name__ == "__main__":
    unittest.main()
