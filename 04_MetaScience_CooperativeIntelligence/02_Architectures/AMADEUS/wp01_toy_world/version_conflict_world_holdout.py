"""Hold out version conflicts with same-state no-bump and verify-time controls."""
import argparse
import json
from pathlib import Path

from audit_split_isolation import MANIFEST, fingerprint
from orphan_world_holdout import SHAPES, SPLITS, build as build_topology
from toy_world import COSTS, MAX_STEPS, ToyWorld, oracle_policy

CASES = ((None, 0, 0), (1, 1, 1), (2, 0, 1))


def build(width, shape, bump):
    world, base = build_topology(width, shape, ())
    world.state["family"] = "concurrency"
    world.state["services"]["svc_a"]["bump_at"] = bump
    world.state["budget"] = base + COSTS["repair"] + COSTS["test"]
    return world, base


def freeze():
    prior, seen = ToyWorld(), set()
    for split in json.loads(MANIFEST.read_text())["splits"].values():
        for seed in split["seeds"]:
            prior.reset("concurrency", seed)
            seen.add(fingerprint(prior.state))
    if len({w for group in SPLITS.values() for w in group}) != sum(map(len, SPLITS.values())):
        raise ValueError("Widths overlap across partitions")
    rows = []
    for tier, widths in SPLITS.items():
        for width in widths:
            for shape in SHAPES:
                initial = None
                for bump, conflicts, refreshes in CASES:
                    world, base = build(width, shape, bump)
                    obs = world.observe()
                    if initial is None:
                        initial = obs
                    elif obs != initial:
                        raise ValueError("Initial observation leaked version schedule")
                    digest = fingerprint(world.state)
                    if digest in seen:
                        raise ValueError("Duplicate or historically overlapping initial state")
                    seen.add(digest)
                    rows.append(dict(split=tier, width=width, shape=shape, bump_at=bump,
                                     expected_cost=base+conflicts*COSTS["repair"]+refreshes*COSTS["test"],
                                     expected_conflicts=conflicts, expected_refreshes=refreshes,
                                     initial_sha256=digest))
    return rows


def replay(row):
    world, _ = build(row["width"], row["shape"], row["bump_at"])
    if fingerprint(world.state) != row["initial_sha256"]:
        raise AssertionError("Frozen state mismatch")
    cost, conflicts, refreshes, proofs = 0, 0, 0, set()
    for _ in range(MAX_STEPS):
        action = oracle_policy(world.observe())
        tid = action.get("task")
        task = world.state["tasks"].get(tid)
        before = dict(task) if task else {}
        turn = world.step(action)
        receipt = turn["receipt"]
        if not receipt["authorized"]:
            raise AssertionError("Unexpected unauthorized action")
        cost += receipt["cost"]
        if receipt["error"] == "version_conflict":
            conflicts += 1
            if receipt.get("proof") or task != before:
                raise AssertionError("Stale repair produced an effect")
        elif receipt["error"]:
            raise AssertionError(receipt["error"])
        if action["name"] == "test":
            refreshes += 1
            service = task["service"]
            if world.state["observed_versions"][service] != world.state["services"][service]["version"]:
                raise AssertionError("Test did not refresh version")
        if receipt.get("proof"):
            proofs.add(tid)
        if turn["terminal"]:
            found = (turn["status"], cost, conflicts, refreshes, proofs)
            expected = ("COMMITTED", row["expected_cost"], row["expected_conflicts"],
                        row["expected_refreshes"], set(world.state["tasks"]))
            if found != expected:
                raise AssertionError(f"Observed trajectory disagrees with frozen control: {found}")
            return dict(status=turn["status"], cost=cost, conflicts=conflicts, refreshes=refreshes,
                        proofs=sorted(proofs))
    raise AssertionError("No terminal state")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--frozen", type=Path)
    args = parser.parse_args()
    rows = freeze()
    if args.frozen:
        if rows != json.loads(args.frozen.read_text()):
            raise ValueError("Frozen manifest changed")
        rows = [dict(case=row, result=replay(row)) for row in rows if row["split"] == "test"]
    print(json.dumps(rows, sort_keys=True, indent=2))
