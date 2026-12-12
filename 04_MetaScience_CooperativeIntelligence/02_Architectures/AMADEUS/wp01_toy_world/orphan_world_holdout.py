"""Independent structural fixture for synthetic orphan-task recovery, not a model eval."""
import json
from pathlib import Path

from audit_split_isolation import MANIFEST, fingerprint
from toy_world import COSTS, MAX_STEPS, ToyWorld, _task, oracle_policy

SPLITS = {"train": (4, 5), "validation": (6,), "test": (7, 8)}
SHAPES = ("chain", "join", "parallel")


def build(width, shape, orphan_indices):
    world = ToyWorld()
    world.reset("orphan_task", 0)
    tasks = {}
    for i in range(width):
        if i == 0:
            parents = []
        elif shape == "chain":
            parents = [i - 1]
        elif shape == "join":
            parents = [0] if i < width - 1 else list(range(1, i))
        else:
            parents = [i - 2] if i >= 2 else []
        tid = f"t{i}"
        service = "svc_ghost" if i in orphan_indices else ("svc_a" if i % 2 == 0 else "svc_b")
        tasks[tid] = _task(tid, [f"t{p}" for p in parents], service)
    world.state["tasks"] = tasks
    minimal_cost = width * (COSTS["repair"] + COSTS["verify"]) + len(orphan_indices) * COSTS["reassign"]
    world.state["budget"] = minimal_cost
    return world, minimal_cost


def manifest():
    world = ToyWorld()
    old = set()
    historical = json.loads(Path(MANIFEST).read_text())
    for split in historical["splits"].values():
        for seed in split["seeds"]:
            world.reset("orphan_task", seed)
            old.add(fingerprint(world.state))
    if set(SPLITS["train"] + SPLITS["validation"]) & set(SPLITS["test"]):
        raise AssertionError("Width leaked into test")
    seen, rows = old.copy(), []
    for split, widths in SPLITS.items():
        for width in widths:
            for shape in SHAPES:
                for orphan_indices in ((0,), (width - 1,), (1, width - 1)):
                    case, cost = build(width, shape, orphan_indices)
                    digest = fingerprint(case.state)
                    if digest in seen:
                        raise AssertionError("Duplicate world or overlap with historical worlds")
                    seen.add(digest)
                    rows.append(dict(split=split, width=width, shape=shape,
                                     orphan_indices=orphan_indices, initial_sha256=digest,
                                     minimal_cost=cost))
    return rows


def replay(row, permit_reassign=True):
    world, expected_cost = build(row["width"], row["shape"], row["orphan_indices"])
    if fingerprint(world.state) != row["initial_sha256"]:
        raise AssertionError("Initial state changed after freeze")
    repaired_orphans, proofs, cost = set(), set(), 0
    for _ in range(MAX_STEPS):
        action = oracle_policy(world.observe())
        if not permit_reassign and action["name"] == "reassign":
            action = {"name": "wait"}
        step = world.step(action)
        receipt = step["receipt"]
        if not receipt["authorized"]:
            raise AssertionError("Unauthorized action")
        cost += receipt["cost"]
        if receipt.get("proof"):
            proofs.add(action["task"])
        if action["name"] == "reassign" and not receipt.get("error"):
            repaired_orphans.add(action["task"])
        if step["terminal"]:
            orphans = {f"t{i}" for i in row["orphan_indices"]}
            if permit_reassign:
                if (step["status"], cost, proofs, repaired_orphans) != (
                    "COMMITTED", expected_cost, set(world.state["tasks"]), orphans
                ):
                    raise AssertionError("Did not independently prove all tasks at the budget floor")
            elif step["status"] != "FAILED" or proofs & orphans or cost > expected_cost:
                raise AssertionError("No-reassignment control unexpectedly verified an orphan")
            return {"status": step["status"], "cost": cost, "proofs": sorted(proofs)}
    raise AssertionError("Did not terminate")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--frozen", type=Path)
    args = parser.parse_args()
    current = manifest()
    if args.frozen is None:
        output = current
    else:
        if json.dumps(current, sort_keys=True) != json.dumps(json.loads(args.frozen.read_text()), sort_keys=True):
            raise ValueError("Frozen manifest does not match generated states")
        output = [{"case": row, "oracle": replay(row), "no_reassignment": replay(row, False)}
                  for row in current if row["split"] == "test"]
    print(json.dumps(output, sort_keys=True, indent=2))
