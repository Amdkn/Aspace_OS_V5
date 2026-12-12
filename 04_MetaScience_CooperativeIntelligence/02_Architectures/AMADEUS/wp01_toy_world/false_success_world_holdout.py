"""Frozen synthetic false-success cases scored against the original independent verifier."""
import argparse
import json
from pathlib import Path

from audit_split_isolation import MANIFEST, fingerprint
from orphan_world_holdout import SHAPES, SPLITS, build as build_topology
from toy_world import COSTS, MAX_STEPS, ToyWorld, oracle_policy


def build(width, shape, targets, deficit):
    world, baseline = build_topology(width, shape, ())
    world.state["family"] = "false_success"
    for i in targets:
        world.state["tasks"][f"t{i}"]["false_success"] = True
    floor = baseline + len(targets) * (COSTS["repair"] + COSTS["verify"])
    world.state["budget"] = floor - deficit
    return world, floor


def freeze():
    historical, seen = ToyWorld(), set()
    for split in json.loads(MANIFEST.read_text())["splits"].values():
        for seed in split["seeds"]:
            historical.reset("false_success", seed)
            seen.add(fingerprint(historical.state))
    if len({w for group in SPLITS.values() for w in group}) != sum(map(len, SPLITS.values())):
        raise AssertionError("Widths overlap across partitions")
    rows = []
    for split, widths in SPLITS.items():
        for width in widths:
            for shape in SHAPES:
                for targets in ([0], [width - 1], [1, width - 1]):
                    for deficit in (0, 1):
                        world, floor = build(width, shape, targets, deficit)
                        digest = fingerprint(world.state)
                        if digest in seen:
                            raise AssertionError("Same initial state in multiple cases or historical dataset")
                        seen.add(digest)
                        rows.append(dict(split=split, width=width, shape=shape, targets=targets,
                                         deficit=deficit, floor=floor, initial_sha256=digest))
    return rows


def replay(row):
    world, floor = build(row["width"], row["shape"], row["targets"], row["deficit"])
    if fingerprint(world.state) != row["initial_sha256"] or floor != row["floor"]:
        raise AssertionError("Frozen state mismatch")
    expected = {f"t{i}" for i in row["targets"]}
    observed_false, exposed, proofs = set(), set(), set()
    cost = 0
    for _ in range(MAX_STEPS):
        action = oracle_policy(world.observe())
        turn = world.step(action)
        receipt = turn["receipt"]
        tid = action.get("task")
        task = world.state["tasks"].get(tid)
        cost += receipt["cost"]
        if not receipt["authorized"]:
            raise AssertionError("Unexpected unauthorized action")
        if action["name"] == "repair" and task["reported_status"] == "DONE" and task["true_status"] != "DONE":
            if tid not in expected or receipt["error"] or receipt.get("proof"):
                raise AssertionError("False success control malformed")
            observed_false.add(tid)
        if receipt["error"] == "false_success_exposed":
            if tid not in observed_false or receipt.get("proof") or task["verified"]:
                raise AssertionError("Verifier exposed or accepted wrong task")
            exposed.add(tid)
        elif receipt["error"] not in (None, "insufficient_budget"):
            raise AssertionError(f"Unexpected error {receipt['error']}")
        if receipt.get("proof"):
            if task["true_status"] != "DONE" or (tid in expected and tid not in exposed):
                raise AssertionError("Emitted proof before effect completed")
            proofs.add(tid)
        if turn["terminal"]:
            if row["deficit"] == 0:
                if (turn["status"], cost, proofs, exposed, observed_false) != (
                    "COMMITTED", floor, set(world.state["tasks"]), expected, expected
                ):
                    raise AssertionError("Feasible case not proven at the floor")
            elif turn["status"] != "FAILED" or cost > floor - 1 or len(proofs) >= row["width"]:
                raise AssertionError("Underfunded case accepted a false proof")
            return dict(status=turn["status"], cost=cost, false_done=sorted(observed_false),
                        exposed=sorted(exposed), proofs=sorted(proofs))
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
