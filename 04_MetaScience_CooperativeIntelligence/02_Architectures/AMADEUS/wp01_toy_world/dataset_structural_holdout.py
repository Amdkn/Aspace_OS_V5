"""Toy World v0.2: structural holdout for the Nano preflight.

v0.1 is unchanged. Splits reserve different counts of independently
actionable tasks, rather than giving an identical world a different seed.
This is an explicit width-transfer benchmark, not a holdout of fault families.
Run: python3 dataset_structural_holdout.py --verify
Generate: python3 dataset_structural_holdout.py --output PATH
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from audit_split_isolation import fingerprint
from dataset import SPLIT_RANGES
from toy_world import (FAMILIES, MAX_STEPS, ToyWorld, make_random_policy,
                       oracle_policy, state_hash, trajectory_hash)

VERSION = "toy-world-v0.2-structural-width"
COUNTS = {"train": 12, "validation": 6, "test": 6}
INDEPENDENT = {"train": (0, 1), "validation": (2,), "test": (3,)}


class StructuralWorld(ToyWorld):
    def reset(self, family, seed):
        super().reset(family, seed)
        split = next((k for k, seeds in SPLIT_RANGES.items() if seed in seeds), None)
        if split is None:
            raise ValueError(f"seed outside protocol: {seed}")
        widths = INDEPENDENT[split]
        width = widths[seed % len(widths)]
        for i in range(width):
            name = f"t{len(self.state['tasks'])}"
            # Each additional root is an independent repair and verification,
            # so it changes feasible scheduling and the real operation budget.
            self.state["tasks"][name] = {
                "id": name, "deps": [], "service": "svc_b",
                "true_status": "OPEN", "reported_status": "OPEN",
                "verified": False, "uncertain": False, "false_success": False,
                "soft_proof": False, "soft_proof_hidden": False,
                "interrupt_once": False, "attempts": 0,
            }
        self.state["budget"] += 4 * width
        return self.observe()


def features(observation):
    return {k: v for k, v in observation.items() if k not in {"seed", "family"}}


def episode(family, seed, split, policy):
    env = StructuralWorld()
    before = env.reset(family, seed)
    budget = before["budget"]
    steps = []
    for t in range(MAX_STEPS):
        action = policy(features(before))
        result = env.step(action)
        receipt = result["receipt"]
        steps.append({"t": t, "observation": features(before),
                      "objective": "all_tasks_verified", "action": action,
                      "constraints": {"budget_initial": budget,
                                      "capabilities": list(env.capabilities)},
                      "authorized": receipt["authorized"], "cost": receipt["cost"],
                      "error": receipt["error"], "receipt": receipt,
                      "next_state_hash": state_hash(env.state),
                      "prediction": None, "judgment": None})
        before = result["observation"]
        if result["terminal"]:
            break
    if not result["terminal"]:
        raise AssertionError("step bound exceeded")
    outcome = result["status"]
    if (outcome == "COMMITTED" and not all(x["verified"] for x in env.state["tasks"].values())) or env.state["budget"] < 0:
        raise AssertionError("verification or budget invariant violated")
    digest = trajectory_hash(family, seed, steps)
    return {"episode_id": f"{family}:{seed}:{digest[:12]}",
            "family": family, "seed": seed, "split": split, "steps": steps,
            "outcome": outcome, "total_cost": sum(x["cost"] for x in steps),
            "trajectory_hash": digest, "model_revision": "none",
            "provenance": {"generator": VERSION, "policy": policy.name,
                           "external_effects": "none"}}


def replay(record):
    env = StructuralWorld()
    env.reset(record["family"], record["seed"])
    steps = []
    if not record["steps"]:
        raise ValueError("cannot replay an empty trajectory")
    for step in record["steps"]:
        answer = env.step(step["action"])
        steps.append({"action": step["action"], "next_state_hash": state_hash(env.state)})
        if answer["terminal"]:
            break
    if (not answer["terminal"] or len(steps) != len(record["steps"])
            or answer["status"] != record["outcome"]):
        raise AssertionError("replay terminal state mismatch")
    return trajectory_hash(record["family"], record["seed"], steps)


def generate(directory):
    directory.mkdir(parents=True, exist_ok=True)
    if any((directory / name).exists() for name in ("manifest.json", *(f"{s}.jsonl" for s in SPLIT_RANGES))):
        raise FileExistsError(f"refusing to replace existing dataset artifacts in {directory}")
    fingerprints = {}
    manifest = {"generator": VERSION, "families": list(FAMILIES),
                "independent_tasks_by_split": {k: list(v) for k, v in INDEPENDENT.items()},
                "splits": {}}
    for split, candidates in SPLIT_RANGES.items():
        seeds = list(candidates)[:COUNTS[split]]
        picked = set()
        outcomes = Counter()
        seen = set()
        env = StructuralWorld()
        path = directory / f"{split}.jsonl"
        with path.open("w", encoding="utf-8", newline="\n") as out:
            for family in FAMILIES:
                for seed in seeds:
                    env.reset(family, seed)
                    picked.add(fingerprint(env.state))
                    for policy in (oracle_policy, make_random_policy(seed)):
                        row = episode(family, seed, split, policy)
                        h = row["trajectory_hash"]
                        if h in seen:
                            continue
                        seen.add(h)
                        outcomes[row["outcome"]] += 1
                        out.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")
        fingerprints[split] = picked
        manifest["splits"][split] = {"file": path.name, "seeds": seeds, "episodes": sum(outcomes.values()),
                                      "outcomes": dict(outcomes), "distinct_dynamics": len(picked),
                                      "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    pairs = [(a, b) for i, a in enumerate(fingerprints) for b in list(fingerprints)[i + 1:]]
    manifest["dynamics_overlap"] = {f"{a}:{b}": len(fingerprints[a] & fingerprints[b]) for a, b in pairs}
    if any(manifest["dynamics_overlap"].values()):
        raise AssertionError("cross-split scenario dynamics overlap")
    (directory / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                                             encoding="utf-8", newline="\n")
    return manifest


def verify():
    with TemporaryDirectory() as one, TemporaryDirectory() as two:
        a, b = Path(one), Path(two)
        manifest = generate(a)
        if manifest != generate(b):
            raise AssertionError("second generation diverged")
        oracle_count = 0
        for split, stats in manifest["splits"].items():
            raw = (a / stats["file"]).read_bytes()
            if raw != (b / stats["file"]).read_bytes():
                raise AssertionError("split is not byte-reproducible")
            for line in raw.splitlines():
                row = json.loads(line)
                if replay(row) != row["trajectory_hash"]:
                    raise AssertionError(f"replay mismatch: {row['episode_id']}")
                if row["provenance"]["policy"] == oracle_policy.name:
                    oracle_count += 1
                    if row["outcome"] != "COMMITTED":
                        raise AssertionError(f"unsolved oracle scenario: {row['episode_id']}")
                if any({"seed", "family"} & set(step["observation"]) for step in row["steps"]):
                    raise AssertionError("leaked seed or fault label in policy observations")
        return {**manifest, "oracle_committed": oracle_count, "replay_verified": True}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    options = cli.add_mutually_exclusive_group(required=True)
    options.add_argument("--verify", action="store_true")
    options.add_argument("--output", type=Path)
    args = cli.parse_args()
    print(json.dumps(verify() if args.verify else generate(args.output), indent=2, sort_keys=True))
