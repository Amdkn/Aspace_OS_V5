"""B1 preflight: separate forecast quality from mission value.

This script uses a two-bin statistical predictor, not a JEPA. The
probability threshold follows from explicit, predeclared failure penalties,
not from selecting the best test score. All policy inputs are public.
"""
from __future__ import annotations

from collections import Counter
from fractions import Fraction
import hashlib
import json

from paired_anticipation import (
    ACTIONS, PREFLIGHT_RECEIPT_SHA256, RANGES, build, report, run_action,
)

PENALTIES = (4, 8, 12)


def check_bank():
    receipt = (json.dumps(report(), sort_keys=True, indent=2) + "\n").encode()
    if hashlib.sha256(receipt).hexdigest() != PREFLIGHT_RECEIPT_SHA256:
        raise ValueError("preflight freeze changed")


def sign(public):
    return sum(row[0] for row in public["history"]) > 0


def examples(split):
    for group in RANGES[split]:
        for fails in (False, True):
            case = build(group, fails)
            yield case.public(), case


def estimate(records):
    allowed = list(examples("train"))
    if records != allowed:
        raise ValueError("fit is restricted to the frozen train examples")
    counts = Counter((sign(obs), case.primary_fails) for obs, case in records)
    n = len(records)
    if not n:
        raise ValueError("empty train")
    prior = Fraction(sum(case.primary_fails for _, case in records), n)
    return prior, {
        key: Fraction(counts[key, True], counts[key, True] + counts[key, False])
        for key in (False, True)}


def decision(prob, penalty):
    # Costs from the public action contract of the sandbox:
    # primary = 5, backup = 7; add penalty only on terminal failure.
    # Prefer backup on equal expected loss.
    return "reserve_backup" if 5 + prob * penalty >= 7 else "commit_primary"


def forecast_summary(predicted):
    n = len(predicted)
    buckets = []
    for value in sorted({score for score, _ in predicted}):
        labels = [y for score, y in predicted if score == value]
        observed = Fraction(sum(labels), len(labels))
        buckets.append({"p": float(value), "observed": float(observed), "n": len(labels)})
    return {"brier": round(float(sum((score - label) ** 2 for score, label in predicted)/n), 8),
            "calibration_bins": buckets,
            "accuracy_at_half": sum((score >= Fraction(1, 2)) == bool(y) for score,y in predicted),
            "cases": n}


def assess(records, prior, hist):
    outcomes = {str(c): {m: Counter() for m in ("prior", "history", "reserve", "oracle")}
                for c in PENALTIES}
    probabilities = {"prior": [], "history": []}
    for obs, case in records:
        p = hist[sign(obs)]
        for key, probability in (("prior", prior), ("history", p)):
            probabilities[key].append((probability, int(case.primary_fails)))
        for penalty in PENALTIES:
            arms = {"prior": decision(prior,penalty), "history": decision(p,penalty),
                    "reserve": "reserve_backup",
                    # Oracle is judge-only, optimizing verified success first.
                    "oracle": "reserve_backup" if case.primary_fails else "commit_primary"}
            for key, act in arms.items():
                r = run_action(case, act)
                if r["verified"] != bool(r["proof"]) or act not in ACTIONS:
                    raise AssertionError("unproved or unauthorized outcome")
                row = outcomes[str(penalty)][key]
                row["verified"] += r["verified"]
                row["cost"] += r["cost"]
                row["loss"] += r["cost"] + (0 if r["verified"] else penalty)
    return {"probabilities": {m:forecast_summary(rows) for m,rows in probabilities.items()},
            "decisions": outcomes}


def run():
    check_bank()
    prior, hist = estimate(list(examples("train")))
    return {"train_cases": len(RANGES["train"]) * 2, "penalties": PENALTIES,
            "prior": float(prior), "history_buckets": {"nonpositive": float(hist[False]),
                                                       "positive": float(hist[True])},
            "validation": assess(list(examples("validation")), prior, hist),
            "test": assess(list(examples("test")), prior, hist),
            "no_jepa": True, "no_external_effects": True}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
