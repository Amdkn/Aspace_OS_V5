"""Balanced judge-only check for whether WP01 can reward past information.

The two traces are synthetic fixtures, not training data or a test of Nano.
The simulator is not modified; the judge controls only the time of its
existing service-version transition. No tool or network effects.
"""
import json
from collections import Counter

from toy_world import ToyWorld, oracle_policy, state_hash


EARLY, LATE = 1, 40
REPAIR = {"name": "repair", "task": "t0"}
REASSIGN = {"name": "reassign", "task": "t0", "service": "svc_b"}
# A visible escalation either ends before the decision, or never happened.
# The final visible cue is zero in both conditions.
TRACE = {EARLY: (0, 1, 0), LATE: (0, 0, 0)}


def paired_world(seed, bump_at):
    world = ToyWorld()
    world.reset("concurrency", seed)
    world.state["services"]["svc_a"]["bump_at"] = bump_at
    return world


def select_seeds():
    by_depth = {}
    for seed in range(300, 340):
        depth = paired_world(seed, EARLY).observe()["task_count"]
        by_depth.setdefault(depth, seed)
    if set(by_depth) != {4, 5, 6}:
        raise AssertionError("all three existing topology widths must be covered")
    return by_depth


def history_action(trace):
    return REASSIGN if trace[-2] else REPAIR


def episode(seed, bump_at, first):
    world = paired_world(seed, bump_at)
    spent = 0
    conflicts = 0
    action = first
    for n in range(60):
        result = world.step(action)
        rec = result["receipt"]
        spent += rec["cost"]
        conflicts += rec["error"] == "version_conflict"
        if not rec["authorized"]:
            raise AssertionError("unexpected unauthorized action")
        if result["terminal"]:
            return {"committed": result["status"] == "COMMITTED",
                    "cost": spent, "conflicts": conflicts,
                    "steps": n + 1, "final_state_sha256": state_hash(world.state)}
        action = oracle_policy(result["observation"])
    raise AssertionError("fixture did not terminate")


def measure():
    variants = {
        "blind_repair": lambda trace: REPAIR,
        "blind_reassign": lambda trace: REASSIGN,
        "history": history_action,
        "swapped_history": lambda trace: history_action((0, 1 - trace[-2], 0)),
    }
    pairs = []
    totals = {k: Counter(committed=0, cost=0, conflicts=0) for k in variants}
    for depth, seed in select_seeds().items():
        early, late = (paired_world(seed, x) for x in TRACE)
        if early.observe() != late.observe() or state_hash(early.state) == state_hash(late.state):
            raise AssertionError("treatment must be hidden at the decision point")
        case = {"depth": depth, "seed": seed, "outcomes": {}}
        for bump_at, trace in TRACE.items():
            condition = "early" if bump_at == EARLY else "late"
            results = {k: episode(seed, bump_at, choose(trace)) for k, choose in variants.items()}
            case["outcomes"][condition] = results
            for k, result in results.items():
                totals[k].update({x: int(result[x]) for x in ("committed", "cost", "conflicts")})
        pairs.append(case)
    best_blind = min(totals[k]["cost"] for k in ("blind_repair", "blind_reassign"))
    return {"schema": "aspace.wp01.causal-history-positive-control.v1",
            "matched_pairs": len(pairs), "worlds": len(pairs) * 2,
            "episodes": len(pairs) * 2 * len(variants),
            "totals": {k: dict(v) for k, v in totals.items()},
            "history_saved_cost_vs_best_fixed_action": best_blind - totals["history"]["cost"],
            "pairs": pairs,
            "limits": "One first-step intervention; common deterministic continuation. "
                      "Hand-authored perfect historical cue, no learning or Nano evaluation. "
                      "Three matched topology fixtures, not statistical evidence."}


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2, sort_keys=True))
