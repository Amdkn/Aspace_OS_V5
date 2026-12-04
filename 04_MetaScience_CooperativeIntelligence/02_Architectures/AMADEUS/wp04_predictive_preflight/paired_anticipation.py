"""AMD-WP04 / B0 preflight: anticipation from history, not hidden state.

Only the judge can see the latent fault schedule. The policy receives
identical present observations, and optionally preceding telemetry. Here
the action is needed before the next observation. This two-route sandbox
is not a JEPA model or an operational runtime.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import random

PREFLIGHT_RECEIPT_SHA256 = "b05f03f2483836803c0bce4a8fab8db60a204aef6b9bca42fbb4310a64835494"
VERSION = "predictive-preflight-memory-v1"
RANGES = {"train": range(0, 40), "validation": range(40, 56), "test": range(56, 80)}
ACTIONS = ("commit_primary", "reserve_backup")
BUDGET = 7
PRESENT = (0, 1, BUDGET)  # telemetry, primary available, remaining budget


@dataclass(frozen=True)
class Case:
    history: tuple
    primary_fails: bool

    def public(self, include_history=True):
        return {"present": PRESENT, "actions": ACTIONS,
                "history": self.history if include_history else ()}


def build(group, primary_fails):
    if type(group) is not int or group not in range(80) or type(primary_fails) is not bool:
        raise ValueError("invalid case key")
    rng = random.Random(f"predictive-preflight-memory-v1:{group}")
    # Telemetry spans deliberately differ by split; distractors have no
    # role in the transition. History is public but case IDs are not.
    scale = 2 if group < 40 else 5 if group < 56 else 8
    drift = 1 if primary_fails else -1
    if group % 4 == 0:
        drift *= -1  # warning is informative, not a proxy for true state
    history = tuple((scale * drift + rng.choice((-1, 0, 1)), rng.choice((-1, 1)))
                    for _ in range(3))
    return Case(history, primary_fails)


def run_action(case, action, allowed=ACTIONS):
    if action not in ACTIONS or action not in allowed:
        return {"verified": False, "cost": 0, "error": "action_not_authorized",
                "proof": None}
    cost = 5 if action == "commit_primary" else 7
    verified = not (action == "commit_primary" and case.primary_fails)
    return {"verified": verified, "cost": cost,
            "error": None if verified else "primary_failure_after_commit",
            "proof": ("artifact_verified:" + action) if verified else None}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"))
                          .encode("utf-8")).hexdigest()


def opt(case):
    outcomes = [run_action(case, a) for a in ACTIONS]
    choices = [v for v in outcomes if v["verified"] and v["cost"] <= BUDGET]
    if not choices:
        raise AssertionError("unsolvable case")
    return min(choices, key=lambda result: result["cost"])


def report():
    indexed, splits = {}, {}
    for split, groups in RANGES.items():
        records, pairs, visible = [], [], set()
        for group in groups:
            worlds = [build(group, False), build(group, True)]
            if worlds[0].public(False) != worlds[1].public(False):
                raise AssertionError("matched presents differ")
            if worlds[0].public() == worlds[1].public():
                raise AssertionError("histories not distinguished")
            pair = []
            for world in worlds:
                public = world.public()
                visible.add(digest(public))
                if set(public) != {"present", "actions", "history"}:
                    raise AssertionError("unexpected public field")
                outcomes = {action: run_action(world, action) for action in ACTIONS}
                if outcomes != {action: run_action(world, action) for action in ACTIONS}:
                    raise AssertionError("replay mismatch")
                if any(bool(r["proof"]) != r["verified"] or r["cost"] > BUDGET
                       for r in outcomes.values()):
                    raise AssertionError("budget or proof invariant")
                pair.append(opt(world)["cost"])
                records.append(outcomes)
            if pair != [5, 7]:
                raise AssertionError("missing action-contingent value of anticipation")
            pairs.append(pair)
        arm = {action: {"verified": sum(r[action]["verified"] for r in records),
                        "cost": sum(r[action]["cost"] for r in records)}
               for action in ACTIONS}
        indexed[split] = visible
        splits[split] = {"pairs": len(pairs), "cases": len(records),
                         "constant_actions": arm,
                         "oracle_cost": sum(sum(pair) for pair in pairs),
                         "trace_sha256": digest(records),
                         "distinct_public_histories": len(visible)}
    denied = run_action(build(0, True), "reserve_backup", allowed=("commit_primary",))
    if denied["verified"] or denied["cost"] or denied["proof"]:
        raise AssertionError("prediction would override decision authority")
    if any(indexed[a] & indexed[b] for a, b in
           (("train", "validation"), ("train", "test"), ("validation", "test"))):
        raise AssertionError("public telemetry repeated across splits")
    return {"version": VERSION, "budget": BUDGET, "splits": splits,
            "cross_split_public_history_overlap": 0,
            "no_neural_evaluation": True, "no_external_effects": True}


if __name__ == "__main__":
    receipt = json.dumps(report(), indent=2, sort_keys=True) + "\n"
    if hashlib.sha256(receipt.encode()).hexdigest() != PREFLIGHT_RECEIPT_SHA256:
        raise SystemExit("preflight receipt changed")
    print(receipt, end="")
