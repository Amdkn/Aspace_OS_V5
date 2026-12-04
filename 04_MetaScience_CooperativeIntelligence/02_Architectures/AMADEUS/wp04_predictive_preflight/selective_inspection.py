"""WP04 statistical control: when is the inspection worth buying?

Train-only Bernoulli frequencies for a predeclared history feature: sign of
the median warning. A separate judge probes green labels via the simulator's
public post-inspection observation. Forecasts can buy an inspection, never
certify a route. Compare on the same frozen cases and action prices.
"""
from __future__ import annotations

from collections import Counter
from fractions import Fraction
import json
from statistics import median

import evidence_before_deadline as world

VERSION = "selective-inspection-statistical-v1"
SOURCE_RECEIPT = "271b071c37fc445b669a1c2214f8948465f549e8"
BANK_SHA256 = "c6d3520c9fc4ea878dfadba65a591f94ca0b6ba28b7266649d6512bd5d86d0cf"


def bucket(observation):
    return "negative" if median(observation["history"]) < 0 else "nonnegative"


def probe(case):
    trace = world.run(case, world.inspect_if_possible)["steps"]
    obs, action = trace[0]
    if "inspect" not in obs["actions"]:
        return None
    if obs["inspection"] is not None or action != "inspect" or len(trace) != 2:
        raise ValueError("invalid inspection trace")
    # Labels represent information obtainable by inspection, not latent state.
    result = trace[1][0]["inspection"]
    if result not in {"green", "red", "inconclusive"}:
        raise ValueError("invalid inspection evidence")
    return obs, int(result == "green")


def labeled(split):
    return tuple(row for case in world.bank(split) if (row := probe(case)) is not None)


def fit(split):
    if split != "train":
        raise ValueError("fixed baseline only fits on train")
    totals, successes = Counter(), Counter()
    for observation, green in labeled(split):
        k = bucket(observation)
        totals[k] += 1
        successes[k] += green
    prior = Fraction(sum(successes.values()), sum(totals.values()))
    conditional = {k: Fraction(successes[k], n) for k, n in totals.items()}
    return prior, conditional, dict(totals)


def controller(probability):
    inspection_cost = world.COST["inspect"]
    saving_if_green = world.COST["reserve"] - world.COST["primary"]

    def policy(obs):
        actions = obs["actions"]
        evidence = obs["inspection"]
        if evidence == "green" and "primary" in actions:
            return "primary"
        if (evidence is None and "inspect" in actions and "reserve" in actions
                and obs["budget"] >= inspection_cost + world.COST["reserve"]):
            if probability(obs) * saving_if_green > inspection_cost:
                return "inspect"
        return "reserve"

    return policy


def score_forecast(predict, rows):
    brier = sum((predict(obs) - y) ** 2 for obs, y in rows) / len(rows)
    return {"count": len(rows), "brier_exact": str(brier), "brier": round(float(brier), 9)}


def score_policy(policy, cases):
    rows = [world.run(case, policy) for case in cases]
    for row in rows:
        for obs, action in row["steps"]:
            if action == "primary":
                assert obs["inspection"] == "green"
            assert action in obs["actions"]
    return {"verified": sum(row["verified"] for row in rows),
            "cost": sum(row["cost"] for row in rows),
            "inspections": sum(action == "inspect" for row in rows for _, action in row["steps"]),
            "trace_sha256": world.digest(rows)}


def verify():
    frozen = world.verify()
    if frozen["bank_sha256"] != BANK_SHA256:
        raise ValueError("wrong case bank")
    prior, bins, counts = fit("train")
    for split in ("validation", "test"):
        try:
            fit(split)
        except ValueError:
            pass
        else:
            raise AssertionError("fitting outside train succeeded")
    prior_only = lambda _: prior
    history = lambda obs: bins.get(bucket(obs), prior)
    cases = tuple(world.bank("test"))
    labels = labeled("test")
    policies = {
        "reserve": world.reserve, "always_feasible_inspection": world.inspect_if_possible,
        "constant_prior": controller(prior_only), "history": controller(history),
        "history_no_intervention": lambda _: "reserve",
    }
    result = {k: score_policy(policy, cases) for k, policy in policies.items()}
    assert all(r["verified"] == len(cases) for r in result.values())
    assert result["always_feasible_inspection"] == frozen["test"]["inspect_if_possible"]
    assert result["constant_prior"] == result["always_feasible_inspection"]
    # No signal or permission may turn into unverified direct primary use.
    assert controller(history)({"actions": ("reserve",), "inspection": None}) == "reserve"
    assert controller(history)({"actions": ("primary", "reserve"), "inspection": "inconclusive"}) == "reserve"
    rich_signal = {"actions": ("inspect", "reserve"), "inspection": None,
                   "budget": world.BUDGET - 1, "history": (-2, -2, -2)}
    assert controller(history)(rich_signal) == "reserve"
    return {"version": VERSION, "source_commit": SOURCE_RECEIPT, "bank_sha256": BANK_SHA256,
            "scope": "synthetic, statistical baseline; no JEPA or live operation",
            "decision_rule": "inspect iff P(green) > inspection_cost / (reserve_cost - primary_cost)",
            "inspection_threshold": str(Fraction(world.COST["inspect"], world.COST["reserve"] - world.COST["primary"])),
            "train": {"prior": str(prior), "history_probability": {k: str(v) for k, v in bins.items()}, "counts": counts},
            "test_forecast": {"constant_prior": score_forecast(prior_only, labels), "history": score_forecast(history, labels)},
            "test_policy": result, "test_missions": len(cases)}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
