"""Evaluate the three frozen 4x128 policies against the matched WP01 matrix.

The unchanged nano_safetensors loader from V5 commit
71f304e9c7736dd95c84e7b4660d524320d2fb8a now sits in this directory (WP-D
consolidation), so no extra PYTHONPATH is needed. WEIGHTS_DIR holds the three
local nano-4x128-seed-{17,23,41}.safetensors files (never committed). Run:

  OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python evaluate_coupled_frozen_nano.py WEIGHTS_DIR

No operation leaves the simulator. This evaluates existing mechanisms in new
combinations and topologies; it does not establish unseen primitive transfer.
"""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from unittest.mock import patch

import nano_safetensors as adapter
from benchmark_coupled_faults import ARMS, TOPOLOGIES, run as verify_oracle, world
from nano_4x128_cpu import action_at, encode
from nano_portable import frozen_run
from toy_world import MAX_STEPS, state_hash

SEEDS = (17, 23, 41)
ORACLE_SHA = "96fe9401ad6bd9f155ff1ab59bbf260bf768504903a45040fdb6dcf3bb80f785"


def trial(model, args, actions=None):
    env = world(*args)
    log = []
    errors = Counter()
    cost = 0
    while env.state["status"] == "RUNNING" and len(log) < MAX_STEPS:
        if actions is None:
            obs = {k: v for k, v in env.observe().items() if k not in {"family", "seed"}}
            x, valid = encode(obs)
            logits, _ = model.forward(x[None], valid[None])
            action = action_at(int(logits.argmax()), obs)
        else:
            action = actions[len(log)]
        result = env.step(action)
        receipt = result["receipt"]
        if not receipt["authorized"]:
            raise AssertionError("unauthorized action")
        if receipt["error"]:
            errors[receipt["error"]] += 1
        cost += receipt["cost"]
        log.append((action, receipt, state_hash(env.state)))
    if actions is not None and len(log) != len(actions):
        raise AssertionError("unexpected unused replay actions")
    completed = env.state["status"] == "COMMITTED"
    tasks = env.state["tasks"].values()
    if completed and not all(t["verified"] and t["true_status"] == "DONE" for t in tasks):
        raise AssertionError("false completion")
    return log, {
        "completed": completed, "cost": cost,
        "verified": sum(t["verified"] for t in tasks),
        "steps": len(log), "errors": dict(errors),
        "trace_sha256": sha256(json.dumps(log, sort_keys=True).encode()).hexdigest(),
    }


def run(root):
    oracle = verify_oracle()
    if oracle["replay_set_sha256"] != ORACLE_SHA:
        raise AssertionError("reference scenario replay changed")
    rows, weights = [], {}
    with patch("socket.socket", side_effect=AssertionError("network requested")), \
         patch.object(adapter.nano, "fit", side_effect=AssertionError("fit requested")), \
         patch.object(adapter.nano.Nano, "__init__", side_effect=AssertionError("init requested")):
        for seed in SEEDS:
            model = adapter.load_checkpoint(root / f"nano-4x128-seed-{seed}.safetensors", seed)
            _, frozen = frozen_run(seed)
            weights[seed] = frozen["weights_sha256"]
            if adapter.nano.validate(model) != frozen["validation"]:
                raise AssertionError("existing validation trajectories changed")
            for topology, target, swap, order, arm in product(
                    TOPOLOGIES, (1, 2), (False, True), (False, True), ARMS):
                args = topology, target, swap, order, arm
                trace, result = trial(model, args)
                if trial(model, args, [a for a, _, _ in trace]) != (trace, result):
                    raise AssertionError("trajectory replay disagrees")
                rows.append({
                    "checkpoint": seed, "topology": topology, "target": target,
                    "service_swap": swap, "order_swap": order, "arm": arm, **result,
                })
    summary = {}
    for topology, arm in product(TOPOLOGIES, ARMS):
        key = f"{topology}:{arm}"
        group = [r for r in rows if r["topology"] == topology and r["arm"] == arm]
        success = [r for r in group if r["completed"]]
        oracle_cost, = oracle["arms"][key]["costs"]
        summary[key] = {
            "runs": len(group), "completed": len(success), "oracle_cost": oracle_cost,
            "completion_by_checkpoint": {seed: sum(r["checkpoint"] == seed for r in success)
                                         for seed in SEEDS},
            "mean_extra_cost_when_completed": (
                round(sum(r["cost"] - oracle_cost for r in success) / len(success), 3)
                if success else None
            ),
        }
    return {"schema": "aspace.wp01.coupled-fault-frozen.v1", "cases": oracle["cases_replayed"],
            "oracle_replay_set_sha256": ORACLE_SHA, "weights_sha256": weights, "summary": summary,
            "replayed_runs": len(rows), "unauthorized_dispatches": 0, "false_completions": 0,
            "row_set_sha256": sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest(),
            "coupled_runs_exposing_both_faults": sum(
                r["arm"] == "coupled" and r["errors"].get("interrupted", 0) > 0
                and r["errors"].get("false_success_exposed", 0) > 0 for r in rows
            )}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("weights_dir", type=Path)
    print(json.dumps(run(cli.parse_args().weights_dir), indent=2, sort_keys=True))
