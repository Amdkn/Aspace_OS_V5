"""WP01: fit a two-bin history baseline and test frozen decisions under drift."""
import json
from collections import Counter
from fractions import Fraction
from random import Random

from causal_history_control import EARLY, LATE, REPAIR, REASSIGN, episode


TRAIN = range(1000, 1100)
TEST = range(2000, 2200)
ACTIONS = {"repair": REPAIR, "reassign": REASSIGN}
REGIMES = {"aligned": 8, "uninformative": 5, "inverted": 2}


def samples(seeds, reliability, namespace):
    for seed in seeds:
        for kind in (EARLY, LATE):
            rand = Random(f"wp01-history:{namespace}:{seed}:{kind}")
            bit = int(kind == EARLY)
            previous_cue = bit if rand.randrange(10) < reliability else 1 - bit
            yield seed, kind, (previous_cue, 0)


def fit(rows):
    counts = {0: Counter(), 1: Counter()}
    summed = {k: Counter() for k in (EARLY, LATE)}
    for seed, kind, trace in rows:
        counts[trace[0]][kind] += 1
        for name, action in ACTIONS.items():
            hit = episode(seed, kind, action)
            if not hit["committed"]:
                raise AssertionError("baseline comparison requires equal verified outcomes")
            summed[kind][name] += hit["cost"]
    # Equal trial counts by construction. Use aggregate costs as the
    # two-state payoffs, and Laplace-smooth the empirical cue posterior.
    fixed = min(ACTIONS, key=lambda action: sum(t[action] for t in summed.values()))
    rules = {}
    for cue, ctr in counts.items():
        p_early = Fraction(ctr[EARLY] + 1, ctr.total() + 2)
        cost = {a: p_early * summed[EARLY][a] + (1 - p_early) * summed[LATE][a] for a in ACTIONS}
        rules[cue] = min(ACTIONS, key=cost.get)
    return fixed, rules, counts


def evaluate(seeds, reliability, fixed, rules):
    policies = {"current_only": Counter(), "history_frozen": Counter()}
    matches = 0
    for seed, kind, trace in samples(seeds, reliability, "test"):
        matches += trace[0] == (kind == EARLY)
        for label, action_name in (("current_only", fixed), ("history_frozen", rules[trace[0]])):
            hit = episode(seed, kind, ACTIONS[action_name])
            policies[label].update(cost=hit["cost"], committed=int(hit["committed"]),
                                   conflicts=hit["conflicts"])
    fixed_cost = policies["current_only"]["cost"]
    difference = policies["history_frozen"]["cost"] - fixed_cost
    return {"paired_seeds": len(seeds), "worlds": 2 * len(seeds), "cue_hits": matches,
            "policies": {k: dict(v) for k, v in policies.items()},
            "delta_history_vs_current_pct": round(100 * difference / fixed_cost, 4)}


def measure():
    assert not set(TRAIN).intersection(TEST)
    fixed, rules, counts = fit(samples(TRAIN, 8, "train"))
    return {"schema": "aspace.wp01.learned-history-baseline.v1",
            "training_seed_range": [TRAIN.start, TRAIN.stop - 1],
            "test_seed_range": [TEST.start, TEST.stop - 1],
            "training_counts": {str(b): dict(x) for b, x in counts.items()},
            "current_only_action": fixed, "frozen_history_actions": rules,
            "regimes": {k: evaluate(TEST, value, fixed, rules) for k, value in REGIMES.items()},
            "limitations": "Synthetic binary cue. Fixed simulator topology families, paired regimes "
                           "reuse test worlds, split by seed not causal structure. First decision only, "
                           "common oracle continuation. No Nano, JEPA, or real task inference."}


if __name__ == "__main__":
    print(json.dumps(measure(), sort_keys=True, indent=2))
