"""Matched synthetic schedules: same worlds and evidence draws, different order."""
from collections import Counter
from hashlib import sha256
import json
import random
from dataclasses import asdict
from pathlib import Path

from temporal_order_adaptation import N, PHASES, POLICIES, bank, evaluate

KEYS = tuple(range(16, 32))
BLOCKS = (N, 24, 8)
HERE = Path(__file__).parent
MANIFEST = HERE / "data" / "recurrence_benchmark_manifest.json"


def canonical(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode()


def inputs(key, block):
    original = tuple(bank(key))
    assert len(original) == len(PHASES) * N and N % block == 0
    rng = random.Random(f"wp04-recurrence-v1:evidence:{key}")
    draws = tuple(rng.randrange(8) for _ in original)
    indices = tuple(p * N + j for start in range(0, N, block)
                    for p in range(len(PHASES)) for j in range(start, start + block))
    if sorted(indices) != list(range(len(original))):
        raise AssertionError("world omitted or duplicated")
    cases = tuple(original[i] for i in indices)
    paired_draws = tuple(draws[i] for i in indices)
    return cases, paired_draws


def manifest():
    rows = []
    for key in KEYS:
        for block in BLOCKS:
            cases, draws = inputs(key, block)
            raw = [(phase, asdict(world), draw) for (phase, world),draw in zip(cases,draws,strict=True)]
            rows.append({"stream": key, "block": block, "sha256": sha256(canonical(raw)).hexdigest()})
    pins = {f: sha256((HERE / f).read_bytes()).hexdigest() for f in (
        "adaptive_drift.py", "temporal_order_adaptation.py", "temporal_order_control.py")}
    return {"schema": "wp04-recurrence-v1", "policies": list(POLICIES), "inputs": rows,
            "source_pins": pins, "comparison": "total and paired stream cost per order; all missions must verify"}


def run():
    if MANIFEST.read_bytes() != canonical(manifest()):
        raise ValueError("benchmark manifest or frozen sources differ")
    by_block = {}
    for block in BLOCKS:
        totals = {p: Counter() for p in POLICIES}
        wins = Counter()
        for key in KEYS:
            cases, draws = inputs(key, block)
            cost = {}
            for policy in POLICIES:
                result, _ = evaluate(key, cases, policy, evidence_draws=draws)
                if any(result[phase]["verified"] != N for phase in PHASES):
                    raise AssertionError("unverified mission")
                cost[policy] = sum(r["cost"] for r in result.values())
                for r in result.values():
                    totals[policy].update({field: r[field] for field in ("verified", "cost", "inspections", "exploration_fees")})
            wins.update(p for p in POLICIES if p != "adaptive" and cost["adaptive"] < cost[p])
        by_block[block] = {"totals": totals, "strict_adaptive_stream_wins": {p: wins[p] for p in POLICIES if p != "adaptive"}}
    return {"manifest_sha256": sha256(MANIFEST.read_bytes()).hexdigest(), "streams": len(KEYS),
            "equal_regime_share": True, "results": by_block}


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=("freeze", "run"))
    print(canonical(manifest() if parser.parse_args().mode == "freeze" else run()).decode(), end="")
