"""Confirm the frozen WP01 deterministic budget gate on new synthetic DAGs.

This does not evaluate the neural policy, live workloads or a general budget
inference rule. Only all-open worlds from this fixture get the trusted tag.
"""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

from audit_split_isolation import fingerprint
from budget_preflight_dev import TRUSTED_FIXTURE, admission
from budget_world_holdout import initial as old_initial, replay
from toy_world import COSTS, ToyWorld, _task

HERE = Path(__file__).parent
MANIFEST = HERE / "budget_preflight_confirmation_manifest.json"
WIDTHS = (9, 10, 12)
SHAPES = ("balanced-tree", "repeated-diamonds", "layered-bipartite")
SLACKS = (-3, -1, 0, 3)


def encode(data):
    return (json.dumps(data, indent=2, sort_keys=True) + "\n").encode()


def initial(width, shape, slack):
    state, _ = old_initial(4, "chain", 0)
    tasks = {}
    for i in range(width):
        if i == 0:
            deps = []
        elif shape == "balanced-tree":
            deps = [(i - 1) // 2]
        elif shape == "repeated-diamonds":
            deps = [i - 1, i - 2] if i % 3 == 0 else [i - (i % 3)]
        elif shape == "layered-bipartite":
            deps = [0] if i < 3 else list(range(1 + 2 * ((i - 3) // 2), 3 + 2 * ((i - 3) // 2)))
        else:
            raise ValueError("Unknown DAG shape")
        tid = f"t{i}"
        tasks[tid] = _task(tid, [f"t{j}" for j in deps], ("svc_a", "svc_b")[i % 2])
    state["tasks"] = tasks
    state["budget"] = width * (COSTS["repair"] + COSTS["verify"]) + slack
    return state


def cases():
    for width in WIDTHS:
        for shape in SHAPES:
            for slack in SLACKS:
                yield width, shape, slack, initial(width, shape, slack)


def freeze():
    pins = {name: sha256((HERE / name).read_bytes()).hexdigest() for name in (
        "budget_preflight_dev.py", "budget_world_holdout.py", "toy_world.py",
        "audit_split_isolation.py")}
    rows = [{"width": w, "shape": s, "slack": b, "initial_sha256": fingerprint(state)}
            for w, s, b, state in cases()]
    if len({r["initial_sha256"] for r in rows}) != len(rows):
        raise AssertionError("Overlapping worlds")
    return {
        "scope": "trusted_synthetic_all_open_budget_only",
        "input_source_sha256": pins,
        "criteria": {"feasible_preserved": 18, "declines_with_no_actions": 18,
                     "false_declines": 0, "all_feasible_receipts_at_bound": True},
        "worlds": rows,
    }


def verify():
    frozen = MANIFEST.read_bytes()
    if frozen != encode(freeze()):
        raise ValueError("Candidate or regenerated worlds differ from the frozen manifest")
    admitted = declined = avoided = 0
    baseline_use = gated_use = 0
    results = []
    for width, shape, slack, state in cases():
        world = ToyWorld()
        world.state = deepcopy(state)
        before = fingerprint(world.state)
        decision = admission(world.observe(), contract=TRUSTED_FIXTURE)
        if fingerprint(world.state) != before:
            raise AssertionError("Gate mutated the world")
        baseline = replay(state)
        if slack < 0:
            if decision != "DECLINE_INFEASIBLE" or baseline["outcome"] != "FAILED":
                raise AssertionError((width, shape, slack, decision, baseline))
            gate_cost = 0
            declined += 1
            avoided += baseline["cost"]
        else:
            gated = replay(world.state)
            bound = width * (COSTS["repair"] + COSTS["verify"])
            if (decision != "ALLOW_NOT_PROVEN" or gated != baseline
                    or gated["outcome"] != "COMMITTED" or gated["cost"] != bound
                    or gated["proofs"] != sorted(state["tasks"]) or gated["errors"]):
                raise AssertionError((width, shape, slack, decision, gated))
            gate_cost = gated["cost"]
            admitted += 1
        baseline_use += baseline["cost"]
        gated_use += gate_cost
        results.append({"initial_sha256": before, "decision": decision,
                        "baseline_cost": baseline["cost"], "gate_cost": gate_cost})
    return {"manifest_sha256": sha256(frozen).hexdigest(), "admitted": admitted,
            "declined": declined, "baseline_cost": baseline_use, "gated_cost": gated_use,
            "synthetic_cost_avoided": avoided, "results": results}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("freeze", "verify"))
    args = parser.parse_args()
    print(encode(freeze() if args.mode == "freeze" else verify()).decode(), end="")
