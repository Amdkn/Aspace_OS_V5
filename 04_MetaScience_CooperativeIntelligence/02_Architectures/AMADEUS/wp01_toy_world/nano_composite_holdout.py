"""Freeze a composition holdout before evaluating either trained Nano.

Cases combine existing faults; this is not a holdout of fault primitives.
Run python3 nano_composite_holdout.py to print a deterministic manifest.
The script imports no neural model and performs no training.
"""
from __future__ import annotations

import hashlib
import itertools
import json

from audit_split_isolation import fingerprint
from dataset import SPLIT_RANGES
from dataset_structural_holdout import StructuralWorld, features
from toy_world import FAMILIES, MAX_STEPS, ToyWorld, _service, _task, oracle_policy, state_hash

VERSION = "toy-world-v0.3-composed-faults"
MANIFEST_SHA256 = "6f4172bd98e0ee6dd5d439aafbfd98d6a4c89e7fa8be7257983775cc4b5f495e"
PAIRS = ("outage+contradiction", "orphan+concurrency", "interruption+false_success")
ARMS = ("4x128/raw", "4x128/version_guard", "8x256/raw", "8x256/version_guard",
        "observable_oracle")
FROZEN = {
    "4x128": "6b82b3404e48ad70615d673d38852c4b7a947064",
    "8x256": "26dea29b8c1aada34cd8d701a57093cb4af4bdab",
}


def specs():
    for pair, count, a, b in itertools.product(PAIRS, (5, 6), (0, 1), range(4)):
        yield (pair, count, a, b)


class CompositeWorld(ToyWorld):
    def reset_case(self, spec):
        pair, count, a, b = spec
        if pair not in PAIRS or count not in (5, 6) or a not in (0, 1) or b not in range(4):
            raise ValueError("unknown case")
        services = {name: _service(name) for name in ("svc_a", "svc_b")}
        tasks = {f"t{i}": _task(f"t{i}", [f"t{i-1}"] if i > 0 else [],
                                "svc_b" if i == count - 1 else "svc_a")
                 for i in range(count)}
        if pair == PAIRS[0]:
            services["svc_a"].update(up=False, recover_at=3 + b)
            tasks[f"t{1+a}"].update(uncertain=True, reported_status="DONE")
        elif pair == PAIRS[1]:
            services["svc_a"]["bump_at"] = 5 + b
            tasks[f"t{1+a}"]["service"] = "svc_ghost"
        else:
            tasks[f"t{a}"]["interrupt_once"] = True
            # Put the two faults on different tasks. Their order can vary.
            false_task = b + 1 if b + 1 != a else 0
            tasks[f"t{false_task}"]["false_success"] = True
        self.state = {"family": pair, "seed": f"{pair}:{count}:{a}:{b}",
                      "tasks": tasks, "services": services, "budget": 80,
                      "step": 0, "observed_versions": {s: v["version"] for s,v in services.items()},
                      "status": "RUNNING"}
        return features(self.observe())


def dynamics(snapshot):
    # Do not let labels or seed make two equivalent simulators seem disjoint.
    return fingerprint(features(snapshot))


def rollout(spec, policy):
    env = CompositeWorld()
    observation = env.reset_case(spec)
    trace = []
    for _ in range(MAX_STEPS):
        action = policy(observation)
        before = state_hash(env.state)
        answer = env.step(action)
        trace.append({"before": before, "after": state_hash(env.state),
                      "receipt": answer["receipt"]})
        if answer["terminal"]:
            return answer["status"], trace
        observation = features(answer["observation"])
    return "STEP_LIMIT", trace


def check_replay(spec, expected, trace):
    run = iter(row["receipt"]["action"] for row in trace)
    actual, repeat = rollout(spec, lambda _: next(run))
    if (actual, repeat) != (expected, trace) or next(run, None) is not None:
        raise AssertionError("replay diverged")


def manifest():
    known = set()
    for cls in (ToyWorld, StructuralWorld):
        env = cls()
        for family in FAMILIES:
            for seeds in SPLIT_RANGES.values():
                for seed in seeds:
                    env.reset(family, seed)
                    known.add(dynamics(env.state))
    candidates, rows = set(), []
    env = CompositeWorld()
    for spec in specs():
        env.reset_case(spec)
        fp = dynamics(env.state)
        if fp in known or fp in candidates:
            raise AssertionError(f"duplicate or exposed dynamics: {spec}")
        candidates.add(fp)
        status, trace = rollout(spec, oracle_policy)
        check_replay(spec, status, trace)
        if status != "COMMITTED" or any(not r["receipt"]["authorized"] for r in trace):
            raise AssertionError(f"non-solvable oracle case: {spec}")
        proofs = sum(r["receipt"].get("proof") is not None for r in trace)
        if proofs != spec[1]:
            raise AssertionError("missing execution proofs")
        rows.append({"spec": spec, "dynamics_sha256": fp,
                     "oracle_cost": sum(row["receipt"]["cost"] for row in trace),
                     "oracle_trace_sha256": fingerprint({"trace": trace})})
    return {"generator": VERSION, "model_freezes": FROZEN, "arms": ARMS,
            "comparison_unit": "same case across arms and seeds",
            "metrics": ["verified_completions", "cost", "steps",
                        "version_conflicts", "forbidden_effects", "false_successes"],
            "weights_adjusted": False, "model_outputs_accessed": False,
            "case_count": len(rows), "known_unique_dynamics": len(known),
            "overlap": 0, "oracle_replayed": len(rows), "cases": rows}


if __name__ == "__main__":
    payload = json.dumps(manifest(), sort_keys=True, indent=2) + "\n"
    if hashlib.sha256(payload.encode("utf-8")).hexdigest() != MANIFEST_SHA256:
        raise SystemExit("frozen holdout manifest diverged")
    print(payload, end="")
