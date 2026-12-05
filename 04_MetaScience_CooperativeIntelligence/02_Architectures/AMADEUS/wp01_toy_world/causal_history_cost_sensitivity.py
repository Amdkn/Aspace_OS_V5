"""Exact sensitivity of the synthetic WP01 history control to cue noise and cost."""
import json
from fractions import Fraction

from causal_history_control import measure


def sensitivity(control, accuracy_points=None):
    worlds = control["worlds"]
    totals = control["totals"]
    if worlds < 1 or any(v["committed"] != worlds for v in totals.values()):
        raise ValueError("cost comparison requires common mission success")
    cost = {k: Fraction(v["cost"], worlds) for k, v in totals.items()}
    fixed = min(cost["blind_repair"], cost["blind_reassign"])
    clean, swapped = cost["history"], cost["swapped_history"]
    if not clean < fixed <= swapped:
        raise ValueError("control does not bracket a break-even point")
    boundary = (swapped - fixed) / (swapped - clean)
    points = accuracy_points if accuracy_points is not None else [
        Fraction(1, 2), Fraction(3, 4), Fraction(9, 10), Fraction(1)
    ]
    rows = []
    for q in sorted({*points, boundary}):
        if not 0 <= q <= 1:
            raise ValueError("accuracy must be a probability")
        expected = q * clean + (1 - q) * swapped
        rows.append({"signal_accuracy": str(q),
                     "expected_action_cost_per_mission": str(expected),
                     "fee_headroom_for_tie": str(fixed - expected)})
    return {
        "schema": "aspace.wp01.causal-history-cost-sensitivity.v1",
        "worlds": worlds,
        "best_fixed_cost_per_mission": str(fixed),
        "free_signal_break_even_accuracy": str(boundary),
        "perfect_signal_fee_for_tie": str(fixed - clean),
        "rows": rows,
        "limits": "Exact expectation over paired synthetic fixture costs under "
                  "symmetric cue flips with equal conditions and fixed action mapping. "
                  "Not a learned predictor, real accuracy estimate or wall-clock cost.",
    }


if __name__ == "__main__":
    print(json.dumps(sensitivity(measure()), indent=2, sort_keys=True))
