"""Paired synthetic concurrency check of frozen Nano, with/without readback.

No tuning on the previously exposed holdout: these worlds change the hidden
version clock to 5..8 (the prior generator only used 2..4). Identical weights,
cases, budgets and authorized actions across the two policies.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path

from audit_split_isolation import fingerprint
from dataset_structural_holdout import StructuralWorld, features
from nano_4x128_cpu import action_at, encode, fit
from toy_world import ALL_ACTIONS, COSTS, MAX_STEPS, state_hash

HERE = Path(__file__).resolve().parent
FREEZE = "6b82b3404e48ad70615d673d38852c4b7a947064"
CASES = tuple((seed, bump) for seed in range(91, 100) for bump in range(5, 9))


def checked_action(obs, proposal, allowed, refresh):
    chosen = proposal
    if proposal["name"] not in allowed:
        return None
    if refresh and proposal["name"] == "repair":
        task = next(t for t in obs["tasks"] if t["id"] == proposal["task"])
        service = next((s for s in obs["services"] if s["id"] == task["service"]), None)
        if (service and service["up"] and service["version"] != service["observed_version"]):
            chosen = {"name": "test", "task": task["id"]}
    if chosen["name"] not in allowed or COSTS[chosen["name"]] > obs["budget"]:
        return None
    return chosen


def prepare(seed, bump):
    env = StructuralWorld(capabilities=ALL_ACTIONS)
    env.reset("concurrency", seed)
    env.state["services"]["svc_a"]["bump_at"] = bump
    return env


def episode(model, seed, bump, refresh):
    env = prepare(seed, bump)
    initial = fingerprint(env.state)
    errors = Counter()
    edits = spent = 0
    trace = []
    terminal = False
    for _ in range(MAX_STEPS):
        obs = features(env.observe())
        x, m = encode(obs)
        action = action_at(int(model.forward(x[None], m[None])[0].argmax()), obs)
        checked = checked_action(obs, action, env.capabilities, refresh)
        if checked is None:
            errors["guard_stopped"] += 1
            break
        edits += checked != action
        value = env.step(checked)
        r = value["receipt"]
        if not r["authorized"]:
            raise AssertionError("unauthorized effect")
        spent += r["cost"]
        if r["error"]:
            errors[r["error"]] += 1
        trace.append([action, checked, state_hash(env.state), r["error"]])
        if value["terminal"]:
            terminal = True
            break
    passed = terminal and env.state["status"] == "COMMITTED"
    if passed and not all(t["verified"] and t["true_status"] == "DONE"
                          for t in env.state["tasks"].values()):
        raise AssertionError("closure without true evidence")
    return {"passed": passed, "spent": spent, "refreshes": edits,
            "version_conflicts": errors["version_conflict"], "initial": initial,
            "trace_sha256": hashlib.sha256(json.dumps(trace, sort_keys=True).encode()).hexdigest()}


def run():
    d = json.loads((HERE / "data" / "nano_4x128_validation.json").read_text(encoding="utf-8"))
    baseline_world = StructuralWorld()
    prior = set()
    for seed in range(100):
        baseline_world.reset("concurrency", seed)
        prior.add(fingerprint(baseline_world.state))
    worlds = {fingerprint(prepare(seed, bump).state) for seed, bump in CASES}
    if prior & worlds:
        raise AssertionError("new worlds are not disjoint from prior dynamics")

    stale = features(prepare(91, 5).observe())
    stale["services"][0]["version"] += 1
    assert checked_action(stale, {"name": "repair", "task": "t0"}, ("repair",), True) is None

    result = []
    for frozen in d["runs"]:
        cfg, model = fit(frozen["seed"], frozen["epochs"], return_model=True)
        if cfg != frozen:
            raise AssertionError("model differs from frozen weights")
        for seed, bump in CASES:
            paired = {mode: episode(model, seed, bump, mode == "with_refresh")
                      for mode in ("raw", "with_refresh")}
            if paired["raw"]["initial"] != paired["with_refresh"]["initial"]:
                raise AssertionError("unpaired initial state")
            result.append({"model_seed": frozen["seed"], "seed": seed,
                           "bump_at": bump, "outcomes": paired})
    summary = {}
    for mode in ("raw", "with_refresh"):
        vals = [row["outcomes"][mode] for row in result]
        summary[mode] = {
            "runs": len(vals), "verified": sum(x["passed"] for x in vals),
            "version_conflicts": sum(x["version_conflicts"] for x in vals),
            "mean_cost": round(sum(x["spent"] for x in vals) / len(vals), 3),
            "refreshes": sum(x["refreshes"] for x in vals),
        }
    improved = sum(v["outcomes"]["with_refresh"]["passed"] and not v["outcomes"]["raw"]["passed"] for v in result)
    regressed = sum(v["outcomes"]["raw"]["passed"] and not v["outcomes"]["with_refresh"]["passed"] for v in result)
    return {"pretest_commit": FREEZE, "distinct_new_dynamics": len(worlds),
            "new_clock": [5, 6, 7, 8], "summary": summary, "rescued": improved,
            "regressed": regressed, "trace_report_sha256": hashlib.sha256(
                json.dumps(result, sort_keys=True).encode()).hexdigest()}


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
