"""Reweight observed synthetic phase costs; do not infer a live drift rate.

On the non-inverted portion, aligned and recovered phases have equal weight.
A policy's measured behavior can depend on preceding phases, so this is a
sensitivity calculation on archived outcomes, not a new stream simulator.
"""
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

SOURCE = Path(__file__).with_name("data") / "temporal_order_adaptation.json"
PHASES = ("aligned", "inverted", "recovered")


def range_no_more_expensive(delta):
    aligned, inverted, recovered = (delta[k] for k in PHASES)
    start = (aligned + recovered) / 2
    slope = inverted - start
    lower, upper = Fraction(0), Fraction(1)
    if slope > 0:
        upper = min(upper, -start / slope)
    elif slope < 0:
        lower = max(lower, -start / slope)
    elif start > 0:
        return None
    return (lower, upper) if lower <= upper else None


def analyze(raw):
    source = json.loads(raw)
    baseline = source["policies"]["adaptive"]
    comparisons = {}
    intervals = []
    for name, totals in sorted(source["policies"].items()):
        if name == "adaptive":
            continue
        if any(baseline[p]["verified"] != totals[p]["verified"]
               or totals[p]["verified"] != source["streams"] * source["missions_per_phase"]
               for p in PHASES):
            raise ValueError("Missing or incompatible verified phase counts")
        delta = {p: Fraction(baseline[p]["cost"] - totals[p]["cost"], totals[p]["verified"])
                 for p in PHASES}
        paired = source["paired_stream_cost_delta_adaptive"].get(name)
        if paired and any(len(paired[p]) != source["streams"] or
                          sum(paired[p]) != baseline[p]["cost"] - totals[p]["cost"]
                          for p in PHASES):
            raise ValueError("Phase totals do not match paired stream deltas")
        item = range_no_more_expensive(delta)
        intervals.append(item)
        comparisons[name] = {"mean_extra_cost_per_mission_by_phase": {p: str(delta[p]) for p in PHASES},
                             "inverted_share_interval": list(map(str, item)) if item else None}
    joint = (max(i[0] for i in intervals), min(i[1] for i in intervals)) if all(intervals) else None
    return {"source_sha256": sha256(raw).hexdigest(),
            "scope": "archived_synthetic_phase_reweighting_equal_aligned_recovered",
            "interpretation": "adaptive is no more expensive within each inclusive interval",
            "joint_inverted_share_interval": list(map(str, joint)) if joint and joint[0] <= joint[1] else None,
            "comparisons": comparisons}


if __name__ == "__main__":
    print(json.dumps(analyze(SOURCE.read_bytes()), indent=2, sort_keys=True))
