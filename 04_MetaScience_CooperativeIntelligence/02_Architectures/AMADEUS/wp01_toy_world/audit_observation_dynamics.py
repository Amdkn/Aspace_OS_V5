"""Judge-only diagnostic: identical present observations, different futures.

Uses the WP01 simulator, not AMADEUS weights. Seeds 100–199 are a fixed
diagnostic cohort outside the manifest split ranges, not a claim of holdout.
"""
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from toy_world import FAMILIES, ToyWorld, oracle_policy, replay, run_episode


def digest(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(data).hexdigest()


def without_seed(value):
    return {k: v for k, v in value.items() if k != "seed"}


def scenario_ids(family, seeds):
    env = ToyWorld()
    return {
        seed: (digest(without_seed(env.reset(family, seed))),
               digest(without_seed(env.state)))
        for seed in seeds
    }


def measure():
    manifest = json.loads((Path(__file__).parent / "data/manifest.json").read_text())
    train_seeds = manifest["splits"]["train"]["seeds"]
    diagnostic = range(100, 200)
    if set(diagnostic).intersection(
        seed for spec in manifest["splits"].values() for seed in spec["seeds"]
    ):
        raise AssertionError("diagnostic seed overlaps manifest")
    summary = {}
    for family in FAMILIES:
        seen_worlds = {state for _, state in scenario_ids(family, train_seeds).values()}
        scenarios = scenario_ids(family, diagnostic)
        grouped = defaultdict(set)
        replays = committed = 0
        for seed, (visible, state) in scenarios.items():
            episode = run_episode(family, seed, oracle_policy, split="diagnostic")
            actions = [x["action"] for x in episode["steps"]]
            replays += replay(family, seed, actions) == episode["trajectory_hash"]
            committed += episode["outcome"] == "COMMITTED"
            grouped[visible].add((state, episode["total_cost"], digest(actions)))
        summary[family] = {
            "visible_states": len(grouped),
            "actual_states": len({s for _, s in scenarios.values()}),
            "rows_matching_a_train_world": sum(s in seen_worlds for _, s in scenarios.values()),
            "same_view_different_world_groups": sum(
                len({s for s, _, _ in rows}) > 1 for rows in grouped.values()
            ),
            "same_view_different_oracle_actions_groups": sum(
                len({a for _, _, a in rows}) > 1 for rows in grouped.values()
            ),
            "same_view_different_oracle_cost_groups": sum(
                len({c for _, c, _ in rows}) > 1 for rows in grouped.values()
            ),
            "oracle_committed": committed,
            "exact_replays": replays,
        }
    return {"schema": "aspace.wp01.visible-dynamics-audit.v1",
            "seed_range_inclusive": [100, 199], "rows": 800, "families": summary,
            "interpretation": "Seed ignored; schema, task order and fault family unchanged. "
                              "No independence, optimality, or Nano capability asserted."}


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2, sort_keys=True))
