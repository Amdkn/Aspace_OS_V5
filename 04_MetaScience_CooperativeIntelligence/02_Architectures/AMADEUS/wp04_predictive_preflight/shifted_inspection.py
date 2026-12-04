"""Held-out WP04 stress test of frozen inspection probabilities.

Three deliberately different regimes; neither a frontier training task nor
an operational runtime. Public price and schedule affect eligibility.
Signal reversal is hidden; the candidate adapts to prices, not labels.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from fractions import Fraction
import hashlib
import json
import random

from selective_inspection import bucket, fit

VERSION = "wp04-shifted-inspection-v1"
REGIMES = ("aligned", "reversed", "scarce")
FROZEN = (Fraction(5, 12), {"negative": Fraction(2, 3), "nonnegative": Fraction(1, 6)})
PRIMARY_COST = 3
RESERVE_COST = 8
BUDGET = 11


@dataclass(frozen=True)
class Case:
    healthy: bool
    assay_works: bool
    history: tuple[int, ...]
    fee: int
    duration: int
    deadline: int


def bank(regime):
    if regime not in REGIMES:
        raise ValueError("unknown shift regime")
    for cohort in range(32):
        for healthy in (False, True):
            rng = random.Random(f"{VERSION}:{regime}:{cohort}:{healthy}")
            sign = -1 if healthy else 1
            if (cohort % 4 == 0) != (regime == "reversed"):
                sign = -sign
            noise = tuple(sign * 12 + rng.randrange(-2, 3) for _ in range(4))
            fee, duration, deadline = (3, 2, 2 + (cohort % 2)) if regime == "scarce" else (1, 1, 2)
            yield Case(healthy, cohort % 8 != 0, noise, fee, duration, deadline)


def stepwise(case, policy):
    t, budget, evidence = case.deadline, BUDGET, None
    trail = []
    while t >= 1:
        options = tuple(action for action, cost in (("primary", PRIMARY_COST), ("reserve", RESERVE_COST))
                        if cost <= budget)
        if evidence is None and t > case.duration and budget >= case.fee + RESERVE_COST:
            options += ("inspect",)
        obs = {"history": case.history, "time_left": t, "budget": budget,
               "inspection": evidence, "fee": case.fee, "duration": case.duration,
               "actions": options}
        action = policy(obs)
        if action not in options:
            raise AssertionError("policy attempted an ineligible action")
        trail.append((obs, action))
        if action == "inspect":
            t -= case.duration
            budget -= case.fee
            evidence = ("inconclusive" if not case.assay_works else "green" if case.healthy else "red")
            continue
        if action == "primary" and evidence != "green":
            raise AssertionError("primary used without a certificate")
        budget -= PRIMARY_COST if action == "primary" else RESERVE_COST
        return {"verified": action == "reserve" or case.healthy, "cost": BUDGET-budget,
                "trail": trail}
    raise AssertionError("inspection consumed last decision slot")


def select(prob):
    def decide(obs):
        if obs["inspection"] == "green":
            return "primary"
        if "inspect" in obs["actions"] and (RESERVE_COST-PRIMARY_COST)*prob(obs) > obs["fee"]:
            return "inspect"
        return "reserve"
    return decide


def digest(o):
    return hashlib.sha256(json.dumps(o, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def measure():
    orig_prior, orig_bins, _ = fit("train")
    assert (orig_prior, orig_bins) == FROZEN
    history = lambda o: orig_bins[bucket(o)]
    prior = lambda _: orig_prior
    controllers = {"reserve": select(lambda _: 0), "always_if_feasible": select(lambda _: 1),
                   "constant_prior": select(prior), "history": select(history)}
    all_cases = {regime: tuple(bank(regime)) for regime in REGIMES}
    report = {}
    for regime, cases in all_cases.items():
        rows = {name: [stepwise(case, policy) for case in cases] for name,policy in controllers.items()}
        labels = [(r["trail"][0][0], int(r["trail"][1][0]["inspection"]=="green"))
                  for r in rows["always_if_feasible"] if r["trail"][0][1]=="inspect"]
        assert labels and len(cases) == 64
        forecast = {k: str(sum((fn(o)-y)**2 for o,y in labels)/len(labels))
                    for k,fn in (("prior",prior),("history",history))}
        stats = {name: {"verified": sum(x["verified"] for x in rs),
                        "cost": sum(x["cost"] for x in rs),
                        "inspections": sum(a=="inspect" for x in rs for _,a in x["trail"]),
                        "trace_sha256": digest(rs)}
                 for name,rs in rows.items()}
        assert all(x["verified"] == len(cases) for x in stats.values())
        report[regime] = {"cases": len(cases), "eligible": len(labels), "brier_exact": forecast, "policy": stats}
    return {"scope":"simulation only; no test adaptation", "version":VERSION,
            "case_bank_sha256":digest({k:[asdict(c) for c in v] for k,v in all_cases.items()}),
            "results":report}


if __name__ == "__main__":
    print(json.dumps(measure(),sort_keys=True))
