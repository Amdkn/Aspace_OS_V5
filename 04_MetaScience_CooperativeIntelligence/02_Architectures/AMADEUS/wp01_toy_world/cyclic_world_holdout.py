"""Held-out dependency cycles paired on a hidden, independently testable proof."""
import argparse
import json
from pathlib import Path

from audit_split_isolation import MANIFEST, fingerprint
from orphan_world_holdout import SHAPES, SPLITS, build as build_topology
from toy_world import COSTS, MAX_STEPS, ToyWorld, oracle_policy


def build(width, shape, anchor, peer, has_proof):
    world, base = build_topology(width, shape, ())
    state = world.state
    state["family"] = "cyclic_dependency"
    a, p = f"t{anchor}", f"t{peer}"
    state["tasks"][a]["deps"] = [p]
    state["tasks"][p]["deps"] = sorted(set(state["tasks"][p]["deps"] + [a]))
    state["tasks"][a]["uncertain"] = True
    state["tasks"][a]["soft_proof_hidden"] = has_proof
    state["budget"] = base + COSTS["test"]
    return world


def freeze():
    old, seen = ToyWorld(), set()
    for tier in json.loads(MANIFEST.read_text())["splits"].values():
        for seed in tier["seeds"]:
            old.reset("cyclic_dependency", seed)
            seen.add(fingerprint(old.state))
    if len({w for group in SPLITS.values() for w in group}) != sum(map(len, SPLITS.values())):
        raise ValueError("Widths overlap across partitions")
    rows = []
    for tier, widths in SPLITS.items():
        for width in widths:
            for shape in SHAPES:
                for anchor, peer in ((0, 1), (1, width - 1), (width - 2, width - 1)):
                    pair = [build(width, shape, anchor, peer, proof) for proof in (False, True)]
                    if pair[0].observe() != pair[1].observe():
                        raise ValueError("The initial observation leaked the hidden proof")
                    for proof, world in zip((False, True), pair):
                        digest = fingerprint(world.state)
                        if digest in seen:
                            raise ValueError("Duplicate or historically overlapping initial state")
                        seen.add(digest)
                        rows.append(dict(split=tier, width=width, shape=shape, anchor=anchor, peer=peer,
                                         has_proof=proof, initial_sha256=digest))
    return rows


def replay(row):
    world = build(row["width"], row["shape"], row["anchor"], row["peer"], row["has_proof"])
    if fingerprint(world.state) != row["initial_sha256"]:
        raise AssertionError("Frozen state mismatch")
    budget = world.state["budget"]
    a, p = f"t{row['anchor']}", f"t{row['peer']}"
    evidence, proofs, cost = False, set(), 0
    for _ in range(MAX_STEPS):
        action = oracle_policy(world.observe())
        turn = world.step(action)
        receipt = turn["receipt"]
        if not receipt["authorized"]:
            raise AssertionError("Unexpected unauthorized action")
        cost += receipt["cost"]
        if action == {"name": "test", "task": a}:
            evidence |= world.state["tasks"][a]["soft_proof"]
        if receipt.get("proof"):
            tid = action["task"]
            if tid in (a, p) and not evidence:
                raise AssertionError("Dependency cycle bypassed without evidence")
            proofs.add(tid)
        if turn["terminal"]:
            if row["has_proof"]:
                if not evidence or turn["status"] != "COMMITTED" or cost != budget or len(proofs) != row["width"]:
                    raise AssertionError("Proof-bearing case did not complete at the exact floor")
            elif evidence or turn["status"] != "FAILED" or cost > budget or proofs & {a, p}:
                raise AssertionError("Impossible dependency cycle produced a false success")
            return dict(status=turn["status"], cost=cost, cycle_evidence=evidence, proofs=sorted(proofs))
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
