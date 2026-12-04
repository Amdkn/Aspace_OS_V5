"""Fixed controls for the AMADEUS Nano G2 structural-width benchmark.

The learners see training trajectories only, then act on observations from
fresh validation/test episodes. No candidate can opt out of the shared world,
budget, receipt rules or termination oracle.

    python3 benchmark_nano_controls.py --split test
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import statistics

from dataset import SPLIT_RANGES
from dataset_structural_holdout import COUNTS, VERSION, episode, replay
from toy_world import FAMILIES, make_random_policy, oracle_policy

PROTOCOL = "nano-controls-v1"


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def domain(split):
    return tuple((family, seed) for family in FAMILIES
                 for seed in list(SPLIT_RANGES[split])[:COUNTS[split]])


def fit_exact_lookup(training, allowed):
    """Deliberately weak memorization control; no hand-coded fallback."""
    table = defaultdict(Counter)
    count = 0
    pairs = set()
    for record in training:
        pair = (record["family"], record["seed"])
        if (record["split"] != "train" or pair not in allowed or pair in pairs
                or record["provenance"]["policy"] != oracle_policy.name):
            raise ValueError("duplicate, non-training, or non-expert input to memorizer")
        pairs.add(pair)
        for step in record["steps"]:
            table[canonical(step["observation"])][canonical(step["action"])] += 1
            count += 1
    if pairs != allowed:
        raise ValueError("incomplete train-only domain")
    best = {k: min(v, key=lambda x: (-v[x], x)) for k, v in table.items()}
    return best, count


def exact_lookup(table):
    def policy(obs):
        key = canonical(obs)
        if key not in table:
            policy.misses += 1
            return {"name": "wait"}
        policy.hits += 1
        return json.loads(table[key])

    policy.name = "train_exact_lookup"
    policy.hits = 0
    policy.misses = 0
    return policy


def frozen_oracle(obs):
    return oracle_policy(obs)


frozen_oracle.name = oracle_policy.name


def metrics(rows):
    return {
        "missions": len(rows),
        "verified_completions": sum(row["outcome"] == "COMMITTED" for row in rows),
        "failed": sum(row["outcome"] != "COMMITTED" for row in rows),
        "mean_cost": round(statistics.mean(row["cost"] for row in rows), 3),
        "mean_steps": round(statistics.mean(row["steps"] for row in rows), 3),
        "unauthorized_attempts": sum(row["unauthorized"] for row in rows),
    }


def benchmark(split):
    if split not in ("validation", "test"):
        raise ValueError("evaluation requires a held-out split")
    train = domain("train")
    held = domain(split)
    if {s for _, s in train} & {s for _, s in held}:
        raise AssertionError("train and evaluation seeds intersect")
    # Freeze the control before creating any evaluation episode.
    table, steps = fit_exact_lookup(
        (episode(f, s, "train", oracle_policy) for f, s in train), set(train))
    table_digest = hashlib.sha256(canonical(table).encode()).hexdigest()
    result = {}
    for name, factory in [
        (oracle_policy.name, lambda seed: frozen_oracle),
        ("random_uniform", make_random_policy),
        ("train_exact_lookup", lambda seed: exact_lookup(table)),
    ]:
        rows = []
        hits = misses = 0
        for family, seed in held:
            policy = factory(seed)
            record = episode(family, seed, split, policy)
            if replay(record) != record["trajectory_hash"]:
                raise AssertionError("closed-loop rollout is not replayable")
            rows.append({"family": family, "seed": seed, "outcome": record["outcome"],
                         "cost": record["total_cost"], "steps": len(record["steps"]),
                         "budget": record["steps"][0]["constraints"]["budget_initial"],
                         "unauthorized": sum(not st["authorized"] for st in record["steps"]),
                         "trajectory_hash": record["trajectory_hash"]})
            hits += getattr(policy, "hits", 0)
            misses += getattr(policy, "misses", 0)
        result[name] = {"summary": metrics(rows), "cases": rows}
        if name == "train_exact_lookup":
            result[name]["lookup"] = {"hits": hits, "misses": misses}
    configs = [tuple((x["family"], x["seed"], x["budget"]) for x in control["cases"])
               for control in result.values()]
    if not all(c == configs[0] for c in configs):
        raise AssertionError("controls do not share the same cases and budget")
    if hashlib.sha256(canonical(table).encode()).hexdigest() != table_digest:
        raise AssertionError("learned table changed during evaluation")
    return {"protocol": PROTOCOL, "generator": VERSION, "split": split,
            "split_scope": "unseen width within known fault families",
            "training_cases": len(train), "exposure": "training oracle only",
            "training_steps": steps, "lookup_entries": len(table),
            "lookup_sha256": table_digest, "controls": result}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--split", choices=("validation", "test"), default="test")
    args = cli.parse_args()
    print(json.dumps(benchmark(args.split), indent=2, sort_keys=True))
