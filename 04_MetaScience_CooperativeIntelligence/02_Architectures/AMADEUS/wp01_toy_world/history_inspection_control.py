"""Compare four first actions under a noisy, symmetric historical cue.

This laboratory control uses the existing six paired fixtures, not learned
weights, new independent worlds, or a measurement of any real operating cost.
"""
from collections import Counter
from fractions import Fraction
import json

from causal_history_control import episode, select_seeds, EARLY, LATE, REPAIR, REASSIGN

ACTIONS = {
    "inspect": {"name": "test", "task": "t0"},
    "reassign": REASSIGN,
    "repair": REPAIR,
    "wait": {"name": "wait"},
}
CONDITIONS = {"early": EARLY, "late": LATE}


def measure():
    by_condition = {k: Counter() for k in CONDITIONS}
    simulations = 0
    seed_by_depth = select_seeds()
    for depth, seed in sorted(seed_by_depth.items()):
        for condition, bump in CONDITIONS.items():
            for label, action in ACTIONS.items():
                row = episode(seed, bump, action)
                if not row["committed"]:
                    raise ValueError(f"terminal state mismatch: {depth} {condition} {label}")
                by_condition[condition][label] += row["cost"]
                simulations += 1
    worlds = 2 * len(seed_by_depth)
    fixed = {a: sum(p[a] for p in by_condition.values()) for a in ACTIONS}
    best_fixed = min(fixed, key=fixed.get)
    points = []
    for p in map(Fraction, ("1/2", "2/3", "3/4", "9/10", "1")):
        by_cue = {}
        total = Fraction()
        for cue, other in (("early","late"), ("late","early")):
            scores = {
                a: p * by_condition[cue][a] + (1-p) * by_condition[other][a]
                for a in ACTIONS
            }
            best = min(scores, key=scores.get)
            by_cue[cue] = best
            total += scores[best]
        points.append({
            "cue_accuracy": str(p),
            "policy": by_cue,
            "cost_per_mission": str(total / worlds),
            "advantage_vs_best_fixed_per_mission": str((fixed[best_fixed] - total) / worlds),
        })
    # Exact crossover at the late cue: replacing inspect with repair saves one
    # per late world and loses three per early world. Symmetric accuracy p:
    # p*(-1) + (1-p)*3 = 0 at p=3/4.
    repair_late = by_condition["late"]["repair"] - by_condition["late"]["inspect"]
    repair_early = by_condition["early"]["repair"] - by_condition["early"]["inspect"]
    if repair_late >= 0 or repair_early <= 0:
        raise ValueError("the expected delayed-repair trade-off is absent")
    threshold = Fraction(repair_early, repair_early-repair_late)
    return {
        "schema": "aspace.wp01.inspection-reference.v1",
        "episodes": simulations,
        "worlds": worlds,
        "total_cost_by_condition": by_condition,
        "best_fixed": {"action": best_fixed, "cost_per_mission": str(Fraction(fixed[best_fixed], worlds))},
        "late_cue_repair_break_even": str(threshold),
        "symmetric_accuracy": points,
        "limits": "Matched synthetic world pairs, one initial choice then common oracle continuation. "
                  "No signal measurement in production; the expected gains exclude acquisition cost.",
    }


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2, sort_keys=True))
