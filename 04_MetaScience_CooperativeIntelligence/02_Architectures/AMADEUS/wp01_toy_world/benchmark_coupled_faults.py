"""WP01 oracle preflight: two co-located faults on a fixed-size task graph.

This tests the simulator and reference policy, not a learned policy. The two
mechanisms already exist individually. The novelty is their combination on the
same task and its diamond topology, not a new primitive or a wider graph.
"""
from collections import Counter
from hashlib import sha256
from itertools import product
import json

from toy_world import MAX_STEPS, ToyWorld, oracle_policy, state_hash

ARMS = {
    "clean": (False, False),
    "interrupt_only": (True, False),
    "false_success_only": (False, True),
    "coupled": (True, True),
}
TOPOLOGIES = {
    "chain": ((), (0,), (1,), (2,), (3,)),
    "diamond": ((), (0,), (0,), (1, 2), (3,)),
}


def world(topology, target, swap, reversed_order, arm):
    env = ToyWorld()
    env.reset("budget_limit", 0)  # same five tasks and two services for all arms
    interrupt, false_success = ARMS[arm]
    tasks = env.state["tasks"]
    for i, deps in enumerate(TOPOLOGIES[topology]):
        t = tasks[f"t{i}"]
        t.update(
            deps=[f"t{d}" for d in deps],
            service="svc_b" if i == (1 if swap else 2) else "svc_a",
            reported_status="OPEN", uncertain=False,
            interrupt_once=interrupt and i == target,
            false_success=false_success and i == target,
        )
    if reversed_order:
        order = ("t0", "t2", "t1", "t3", "t4")
        env.state["tasks"] = {name: tasks[name] for name in order}
    env.state["budget"] = 32
    return env


def play(env, actions=None):
    trace = []
    for idx in range(MAX_STEPS):
        if env.state["status"] != "RUNNING":
            break
        obs = {k: v for k, v in env.observe().items() if k not in {"family", "seed"}}
        action = oracle_policy(obs) if actions is None else actions[idx]
        out = env.step(action)
        trace.append((action, out["receipt"], state_hash(env.state)))
    if actions is not None and len(trace) != len(actions):
        raise AssertionError("replay has surplus actions")
    return trace


def run():
    if not __debug__:
        raise RuntimeError("verification requires Python assertions")
    summary = {}
    rows = []
    for topology, arm in product(TOPOLOGIES, ARMS):
        interrupted, false_success = ARMS[arm]
        counts = Counter()
        costs = set()
        for target, swap, order in product((1, 2), (False, True), (False, True)):
            args = topology, target, swap, order, arm
            env = world(*args)
            assert env.observe() == world(topology, target, swap, order, "clean").observe()
            trace = play(env)
            receipts = [receipt for _, receipt, _ in trace]
            assert env.state["status"] == "COMMITTED"
            assert all(t["verified"] for t in env.state["tasks"].values())
            assert len([r for r in receipts if r.get("proof")]) == 5
            assert all(r["authorized"] for r in receipts)
            errors = [r for r in receipts if r["error"]]
            assert [r["error"] for r in errors] == (
                ["interrupted"] * interrupted + ["false_success_exposed"] * false_success
            )
            assert all(r["action"].get("task") == f"t{target}" for r in errors)
            cost = sum(r["cost"] for r in receipts)
            assert cost == 20 + 3 * interrupted + 4 * false_success
            assert play(world(*args), [a for a, _, _ in trace]) == trace
            costs.add(cost)
            counts.update(r["error"] for r in errors)
            rows.append((args, sha256(json.dumps(trace, sort_keys=True).encode()).hexdigest()))
        summary[topology + ":" + arm] = {
            "committed": 8, "costs": sorted(costs), "observed_errors": dict(counts),
        }
    return {
        "schema": "aspace.wp01.coupled-fault-oracle.v1",
        "checkpoint_inference_runs": 0, "cases_replayed": len(rows),
        "arms": summary, "replay_set_sha256": sha256(json.dumps(rows).encode()).hexdigest(),
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
