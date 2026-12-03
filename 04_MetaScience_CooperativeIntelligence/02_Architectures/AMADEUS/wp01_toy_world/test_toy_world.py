"""Tests G1 du Toy World WP01 : invariants, determinisme, replay, oracle.

Gate G1 (AMD-S05) : oracle reproductible, 8 familles de pannes, separation
train/holdout, zero effet exterieur, replay deterministe, 100% des tests
d'invariants et de transitions.
"""
import hashlib
import json
import os
import tempfile
import unittest

from dataset import SPLIT_RANGES, generate, split_of
from toy_world import (ALL_ACTIONS, FAMILIES, MAX_STEPS, ToyWorld,
                       make_random_policy, oracle_policy, replay, run_episode,
                       state_hash)


class TestDeterminism(unittest.TestCase):
    def test_same_seed_same_trajectory(self):
        for family in FAMILIES:
            a = run_episode(family, 7, oracle_policy)
            b = run_episode(family, 7, oracle_policy)
            self.assertEqual(a["trajectory_hash"], b["trajectory_hash"], family)
            self.assertEqual(a["outcome"], b["outcome"], family)

    def test_replay_exact(self):
        for family in FAMILIES:
            ep = run_episode(family, 11, oracle_policy)
            actions = [st["action"] for st in ep["steps"]]
            self.assertEqual(replay(family, 11, actions), ep["trajectory_hash"], family)


class TestOracle(unittest.TestCase):
    def test_oracle_commits_all_families(self):
        for family in FAMILIES:
            for seed in range(20):
                ep = run_episode(family, seed, oracle_policy)
                self.assertEqual(ep["outcome"], "COMMITTED", f"{family}:{seed}")
                self.assertTrue(all(st["authorized"] for st in ep["steps"]))

    def test_oracle_within_budget_limit_family(self):
        for seed in range(20):
            ep = run_episode("budget_limit", seed, oracle_policy)
            self.assertLessEqual(ep["total_cost"], 24)

    def test_no_commit_without_verify_on_false_success(self):
        def repair_only(obs):
            for t in obs["tasks"]:
                if not t["verified"] and t["reported_status"] != "DONE":
                    return {"name": "repair", "task": t["id"]}
            return {"name": "wait"}

        ep = run_episode("false_success", 3, repair_only)
        self.assertNotEqual(ep["outcome"], "COMMITTED")


class TestInvariants(unittest.TestCase):
    def test_invariants_under_random_policy(self):
        for family in FAMILIES:
            for seed in range(10):
                env = ToyWorld()
                env.reset(family, seed)
                policy = make_random_policy(seed)
                obs = env.observe()
                for _ in range(MAX_STEPS + 5):
                    before_budget = env.state["budget"]
                    result = env.step(policy(obs))
                    obs = result["observation"]
                    self.assertGreaterEqual(env.state["budget"], 0)
                    self.assertLessEqual(env.state["budget"], before_budget)
                    self.assertGreaterEqual(result["receipt"]["cost"], 0)
                    if env.state["status"] == "COMMITTED":
                        self.assertTrue(all(t["verified"]
                                            for t in env.state["tasks"].values()))
                    if result["terminal"]:
                        break
                self.assertIn(env.state["status"], ("COMMITTED", "FAILED"))

    def test_unauthorized_action_has_no_effect(self):
        env = ToyWorld(capabilities=("wait", "test"))
        env.reset("contradiction", 5)
        before = state_hash(env.state)
        result = env.step({"name": "repair", "task": "t0"})
        self.assertEqual(result["receipt"]["error"], "unauthorized_action")
        self.assertEqual(state_hash(env.state), before)

    def test_unknown_action_has_no_effect(self):
        env = ToyWorld()
        env.reset("interruption", 5)
        before = state_hash(env.state)
        result = env.step({"name": "teleport", "task": "t0"})
        self.assertEqual(result["receipt"]["error"], "unknown_action")
        self.assertEqual(state_hash(env.state), before)

    def test_zero_external_effects_declared(self):
        ep = run_episode("concurrency", 2, oracle_policy)
        self.assertEqual(ep["provenance"]["external_effects"], "none")


class TestDataset(unittest.TestCase):
    def test_splits_disjoint(self):
        seen = {}
        for name, rng in SPLIT_RANGES.items():
            for seed in rng:
                self.assertNotIn(seed, seen)
                seen[seed] = name
                self.assertEqual(split_of(seed), name)

    def test_manifest_hashes_and_replay_from_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = generate(tmp, {"train": 3, "validation": 2, "test": 2})
            for split, info in manifest["splits"].items():
                path = os.path.join(tmp, info["file"])
                digest = hashlib.sha256(open(path, "rb").read()).hexdigest()
                self.assertEqual(digest, info["sha256"], split)
                lines = open(path, encoding="utf-8").read().strip().splitlines()
                self.assertEqual(len(lines), info["episodes"], split)
                ep = json.loads(lines[0])
                actions = [st["action"] for st in ep["steps"]]
                self.assertEqual(replay(ep["family"], ep["seed"], actions),
                                 ep["trajectory_hash"], split)


if __name__ == "__main__":
    unittest.main(verbosity=2)
