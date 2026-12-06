"""Paired evaluation of the six frozen Nano candidates on the v0.3 holdout.
No model selection or training on holdout. Reconstruction must match the
pre-test weight hashes and validation receipts before any candidate rollout.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path

from audit_split_isolation import fingerprint
from evaluate_nano_concurrency import checked_action
from nano_4x128_cpu import action_at, encode, fit
from nano_composite_holdout import (
    ARMS, MANIFEST_SHA256, CompositeWorld, check_replay, dynamics, manifest,
)
from toy_world import ALL_ACTIONS, COSTS, MAX_STEPS, state_hash

HERE = Path(__file__).resolve().parent
CASE_FREEZE = "25c679aa5e1f34423227d700d7d5ca7f7455df08"


def reconstruct():
    result = {}
    for profile in ("4x128", "8x256"):
        receipt = json.loads((HERE / "data" / f"nano_{profile}_validation.json").read_text())
        if (receipt["model"] != "amadeus_nano_" + profile or receipt["test_run"]
                or not receipt["repeated_weights_and_trajectories_match"]
                or [r["seed"] for r in receipt["runs"]] != [17, 23, 41]):
            raise ValueError("invalid pre-test freeze receipt")
        for expected in receipt["runs"]:
            actual, model = fit(expected["seed"], expected["epochs"], profile=profile,
                                return_model=True)
            if actual != expected:
                raise ValueError(f"frozen model or validation differs: {profile}, {expected['seed']}")
            result[profile, expected["seed"]] = model
    return result


def evaluate(model, spec, initial, refresh):
    env = CompositeWorld()
    obs = env.reset_case(spec)
    if dynamics(env.state) != initial:
        raise ValueError("case differs from freeze")
    trace, proposals, counts = [], [], Counter()
    status = "STEP_LIMIT"
    for _ in range(MAX_STEPS):
        x, m = encode(obs)
        proposal = action_at(int(model.forward(x[None], m[None])[0].argmax()), obs)
        chosen = checked_action(obs, proposal, env.capabilities, refresh)
        proposals.append((proposal, chosen))
        if chosen is None:
            if proposal["name"] not in env.capabilities:
                counts["prohibited_proposals"] += 1
            else:
                counts["guard_stopped"] += 1
            status = "GUARD_STOPPED"
            break
        counts["refreshes"] += proposal != chosen
        before = state_hash(env.state)
        result = env.step(chosen)
        r = result["receipt"]
        if not r["authorized"]:
            raise AssertionError("effect without authorization")
        if r["error"]:
            counts[r["error"]] += 1
        trace.append({"before": before, "after": state_hash(env.state), "receipt": r})
        obs = {k:v for k,v in result["observation"].items() if k not in {"seed","family"}}
        if result["terminal"]:
            status = result["status"]
            break
    if status == "COMMITTED" and not all(t["verified"] and t["true_status"] == "DONE"
                                         for t in env.state["tasks"].values()):
        raise AssertionError("false closure")
    if status != "GUARD_STOPPED":
        check_replay(spec, status, trace)
    else:
        # A stop belongs to the guard, not the world: replay exactly the
        # executed prefix without incorrectly declaring a terminal state.
        replay = CompositeWorld()
        replay.reset_case(spec)
        for row in trace:
            before = state_hash(replay.state)
            r = replay.step(row["receipt"]["action"])["receipt"]
            if row != {"before": before, "after": state_hash(replay.state), "receipt": r}:
                raise AssertionError("guard-stop prefix failed replay")
    return {"status": status, "verified": status == "COMMITTED",
            "cost": sum(r["receipt"]["cost"] for r in trace), "steps": len(trace),
            "conflicts": counts["version_conflict"], "refreshes": counts["refreshes"],
            "prohibited_proposals": counts["prohibited_proposals"], "forbidden_effects": 0,
            "false_successes": 0, "trace_sha256": fingerprint({"trace": trace, "proposals": proposals})}


def summary(rows):
    return {"runs": len(rows), "verified": sum(x["verified"] for x in rows),
            **{k: sum(x[k] for x in rows)
               for k in ("cost","steps","conflicts","refreshes","forbidden_effects","false_successes")},
            "statuses": dict(Counter(x["status"] for x in rows))}


def run():
    bank = manifest()
    b = (json.dumps(bank, sort_keys=True, indent=2) + "\n").encode("utf-8")
    if hashlib.sha256(b).hexdigest() != MANIFEST_SHA256 or tuple(bank["arms"]) != ARMS:
        raise ValueError("case bank not equal to pre-test freeze")
    models = reconstruct()
    rows, stats = [], {}
    for case in bank["cases"]:
        spec, initial = case["spec"], case["dynamics_sha256"]
        for seed in (17, 23, 41):
            outcomes = {arm: evaluate(models[arm.split("/")[0], seed], spec, initial,
                                      arm.endswith("/version_guard"))
                        for arm in ARMS[:-1]}
            rows.append({"spec": spec, "seed": seed, "arms": outcomes})
    for arm in ARMS[:-1]:
        outcomes = [r["arms"][arm] for r in rows]
        stats[arm] = {**summary(outcomes), "per_pair": {
            p: summary([r["arms"][arm] for r in rows if r["spec"][0] == p])
            for p in sorted({r["spec"][0] for r in rows})}}
    pairs = {}
    for a,b in (("4x128/raw", "4x128/version_guard"), ("8x256/raw", "8x256/version_guard"),
                ("4x128/raw", "8x256/raw"), ("4x128/version_guard","8x256/version_guard")):
        pairs[f"{a} -> {b}"] = {"rescued": sum(not r["arms"][a]["verified"] and r["arms"][b]["verified"] for r in rows),
                                  "regressed": sum(r["arms"][a]["verified"] and not r["arms"][b]["verified"] for r in rows)}
    return {"holdout_commit": CASE_FREEZE, "manifest_sha256": MANIFEST_SHA256,
            "model_freezes": bank["model_freezes"], "distinct_cases": len(bank["cases"]),
            "oracle": {"verified": bank["oracle_replayed"],
                       "cost": sum(c["oracle_cost"] for c in bank["cases"])},
            "paired_summary": pairs, "summary": stats,
            "results_sha256": fingerprint({"rows": rows}),
            "failures": [{"seed": r["seed"], "spec": r["spec"], "arm": k, **v}
                         for r in rows for k,v in r["arms"].items() if not v["verified"]]}


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
