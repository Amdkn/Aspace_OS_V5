"""WP04/B0: action-conditioned evidence gathering under deadline and cost.

A low-cost route may fail; a reserve is reliable. A paid inspection can give
a certified green/red result, or inconclusive, only if time permits a second
decision. This is a deterministic synthetic control, not a learned world
model. Case keys and latent route state never reach policy code.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import random

VERSION = "evidence-before-deadline-v1"
GROUPS = {"train": range(0, 48), "validation": range(48, 72), "test": range(72, 120)}
COST = {"primary": 3, "reserve": 8, "inspect": 1}
BUDGET = 9


@dataclass(frozen=True)
class Case:
    history: tuple[int, ...]
    slack: int
    blocked_primary: bool
    inconclusive: bool


def bank(split):
    # Four members per shared latent cohort: no cohort crosses a split.
    # A noisy warning is public and not a reliable certificate.
    scale = {"train": 2, "validation": 5, "test": 8}[split]
    for group in GROUPS[split]:
        for index in range(4):
            blocked = index % 2 == 1
            slack = 1 + index // 2
            inconclusive = group % 6 == 0
            rng = random.Random(f"{VERSION}:{group}:{index}")
            warning = int(blocked) * 2 - 1
            if group % 4 == 0:
                warning *= -1
            hist = tuple(rng.choice((-1, 0, 1)) + scale * warning for _ in range(3))
            yield Case(hist, slack, blocked, inconclusive)


def run(case, policy, permitted=tuple(COST)):
    slack, budget, report, steps = case.slack, BUDGET, None, []
    while slack > 0:
        actions = tuple(name for name, cost in COST.items() if name in permitted and cost <= budget
                        and (name != "inspect" or (slack >= 2 and report is None)))
        observation = {"history": case.history, "time_left": slack, "budget": budget,
                       "inspection": report, "actions": actions}
        action = policy(observation)
        if action not in actions:
            return {"verified": False, "cost": BUDGET-budget, "reason": "action_ineligible",
                    "steps": steps}
        steps.append([observation, action])
        budget -= COST[action]
        slack -= 1
        if action == "inspect":
            report = ("inconclusive" if case.inconclusive else
                      "red" if case.blocked_primary else "green")
            continue
        verified = action == "reserve" or not case.blocked_primary
        return {"verified": verified, "cost": BUDGET-budget,
                "reason": "judge_verified" if verified else "primary_failed", "steps": steps}
    raise AssertionError("inspection cannot consume the final decision slot")


def reserve(_):
    return "reserve"


def primary(_):
    return "primary"


def inspect_if_possible(obs):
    if obs["inspection"] == "green":
        return "primary"
    if "inspect" in obs["actions"]:
        return "inspect"
    return "reserve"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def verify():
    telemetry = {name: {x.history for x in bank(name)} for name in GROUPS}
    names = tuple(GROUPS)
    assert all(not telemetry[a] & telemetry[b] for a in names for b in names if a != b)
    policies = (reserve, primary, inspect_if_possible)
    cases = list(bank("test"))
    metrics = {}
    for policy in policies:
        rows = [run(c, policy) for c in cases]
        assert rows == [run(c, policy) for c in cases]
        metrics[policy.__name__] = {
            "verified": sum(r["verified"] for r in rows),
            "cost": sum(r["cost"] for r in rows),
            "inspections": sum(action == "inspect" for r in rows for _, action in r["steps"]),
            "trace_sha256": digest(rows),
        }
    assert metrics["inspect_if_possible"]["verified"] == metrics["reserve"]["verified"] == len(cases)
    assert metrics["inspect_if_possible"]["cost"] < metrics["reserve"]["cost"]
    # Public twin branches have identical inputs until inspection acts.
    hi = Case((0, 0, 0), 2, True, False)
    lo = Case((0, 0, 0), 2, False, False)
    assert run(hi, inspect_if_possible)["steps"][0] == run(lo, inspect_if_possible)["steps"][0]
    assert run(hi, inspect_if_possible)["steps"][1][0]["inspection"] == "red"
    assert run(lo, inspect_if_possible)["steps"][1][0]["inspection"] == "green"
    # An unpermitted or late inspection neither costs nor reveals anything.
    late = Case((0, 0, 0), 1, False, False)
    for result in (run(late, lambda _: "inspect"), run(lo, lambda _: "inspect", ("reserve",))):
        assert result == {"verified": False, "cost": 0, "reason": "action_ineligible", "steps": []}
    ambiguous = Case((0, 0, 0), 2, False, True)
    assert run(ambiguous, inspect_if_possible)["steps"][-1][1] == "reserve"
    return {"version": VERSION, "cases": {name: len(list(bank(name))) for name in GROUPS},
            "scope": "synthetic intervention control; no forecasting model",
            "bank_sha256": digest({s: [c.__dict__ for c in bank(s)] for s in GROUPS}),
            "test": metrics}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
