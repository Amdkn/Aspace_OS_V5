"""Synthetic interruption holdout on unchanged ToyWorld transitions; no weight evaluation."""
import argparse
import json
from pathlib import Path

from audit_split_isolation import MANIFEST, fingerprint
from orphan_world_holdout import SHAPES, SPLITS, build as build_topology
from toy_world import COSTS, MAX_STEPS, ToyWorld, oracle_policy


def build(width, shape, targets, deficit):
    world, base = build_topology(width, shape, ())
    world.state["family"] = "interruption"
    for i in targets:
        world.state["tasks"][f"t{i}"]["interrupt_once"] = True
    floor = base + len(targets) * COSTS["repair"]
    world.state["budget"] = floor - deficit
    return world, floor


def manifest():
    if len({w for widths in SPLITS.values() for w in widths}) != sum(map(len, SPLITS.values())):
        raise ValueError("Width overlaps across partitions")
    baseline, seen = ToyWorld(), set()
    for split in json.loads(MANIFEST.read_text())["splits"].values():
        for seed in split["seeds"]:
            baseline.reset("interruption", seed)
            seen.add(fingerprint(baseline.state))
    rows = []
    for split, widths in SPLITS.items():
        for width in widths:
            for shape in SHAPES:
                for targets in ((0,), (width - 1,), (1, width - 1)):
                    for deficit in (0, 1):
                        world, floor = build(width, shape, targets, deficit)
                        digest = fingerprint(world.state)
                        if digest in seen:
                            raise ValueError("Duplicate or historically overlapping initial state")
                        seen.add(digest)
                        rows.append(dict(split=split, width=width, shape=shape,
                                         targets=list(targets), deficit=deficit,
                                         floor=floor, initial_sha256=digest))
    return rows


def replay(row, resume):
    world, floor = build(row["width"], row["shape"], row["targets"], row["deficit"])
    if fingerprint(world.state) != row["initial_sha256"]:
        raise ValueError("Frozen initial state mismatch")
    trace, proofs, interrupted = [], set(), []
    targets = {f"t{i}" for i in row["targets"]}
    for _ in range(MAX_STEPS):
        action = oracle_policy(world.observe())
        step = world.step(action)
        receipt = step["receipt"]
        trace.append(receipt)
        if not receipt["authorized"]:
            raise AssertionError("Unexpected action authorization")
        if receipt.get("proof"):
            proofs.add(action["task"])
        if receipt["error"] == "interrupted":
            tid = action["task"]
            task = world.state["tasks"][tid]
            if task["verified"] or task["true_status"] != "OPEN" or tid in proofs:
                raise AssertionError("Interrupted effect reported as completed")
            interrupted.append(tid)
            if resume:
                saved = json.dumps(world.state, sort_keys=True)
                recovered = ToyWorld()
                recovered.state = json.loads(saved)
                world = recovered
        elif receipt["error"] not in (None, "insufficient_budget"):
            raise AssertionError(f"Unexpected failure: {receipt['error']}")
        if step["terminal"]:
            cost = sum(r["cost"] for r in trace)
            if row["deficit"] == 0:
                if (step["status"] != "COMMITTED" or cost != floor or
                        len(interrupted) != len(targets) or set(interrupted) != targets or
                        proofs != set(world.state["tasks"])):
                    raise AssertionError("Expected one interrupted attempt per target and all proofs")
            elif step["status"] != "FAILED" or cost > floor - 1 or len(proofs) >= row["width"]:
                raise AssertionError("Sub-floor case produced a false success")
            return dict(status=step["status"], cost=cost, interrupts=interrupted, proofs=sorted(proofs)), trace
    raise AssertionError("No terminal state")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--frozen", type=Path)
    args = parser.parse_args()
    rows = manifest()
    if args.frozen:
        if rows != json.loads(args.frozen.read_text()):
            raise ValueError("Frozen manifest changed")
        proof = []
        for row in rows:
            if row["split"] == "test":
                uninterrupted = replay(row, False)
                resumed = replay(row, True)
                if resumed != uninterrupted:
                    raise AssertionError("Persisted state replay changed observable behavior")
                proof.append({"case": row, "result": resumed[0], "exact_replay": True})
        rows = proof
    print(json.dumps(rows, sort_keys=True, indent=2))
