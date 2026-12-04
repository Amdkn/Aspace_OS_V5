"""WP01 synthetic budget holdout: new causal workload, original transitions.

Widths reserved per split. Chain, fan and paired paths change which work is
eligible. Negative controls have one unit below the repair+verify lower
bound. This is a bounded oracle check for one family, not model evaluation.
"""
import copy
import json

from audit_split_isolation import fingerprint
from toy_world import COSTS, MAX_STEPS, ToyWorld, _task, oracle_policy

WIDTHS = {"train": (4, 5), "validation": (6,), "test": (7, 8)}
SHAPES = ("chain", "fan", "paired")
SLACK = (-1, 0, 2)


def initial(width, shape, slack):
    if width not in range(4, 9) or shape not in SHAPES or slack not in SLACK:
        raise ValueError("Unknown budget configuration")
    world = ToyWorld()
    world.reset("budget_limit", 0)
    state = copy.deepcopy(world.state)
    tasks = {}
    for i in range(width):
        if i == 0:
            deps = []
        elif shape == "chain":
            deps = [f"t{i-1}"]
        elif shape == "fan":
            deps = ["t0"] if i < width - 1 else [f"t{j}" for j in range(1, i)]
        else:
            deps = [f"t{max(0, i-2)}"] if i < width - 1 else [f"t{i-1}", f"t{i-2}"]
        tid = f"t{i}"
        tasks[tid] = _task(tid, deps, "svc_a" if i % 2 == 0 else "svc_b")
    lower_bound = width * (COSTS["repair"] + COSTS["verify"])
    state["tasks"] = tasks
    state["budget"] = lower_bound + slack
    return state, lower_bound


def replay(start):
    world = ToyWorld()
    world.state = copy.deepcopy(start)
    cost, proofs, errors = 0, set(), []
    for _ in range(MAX_STEPS):
        step = world.step(oracle_policy(world.observe()))
        receipt = step["receipt"]
        if not receipt["authorized"]:
            raise AssertionError("Oracle proposed an unauthorized action")
        cost += receipt["cost"]
        if receipt.get("proof"):
            proofs.add(receipt["action"]["task"])
        if receipt.get("error"):
            errors.append(receipt["error"])
        if step["terminal"]:
            return {"outcome": step["status"], "cost": cost, "proofs": sorted(proofs), "errors": errors}
    raise AssertionError("Oracle did not terminate")


def run():
    if sum(map(len, WIDTHS.values())) != len(set().union(*map(set, WIDTHS.values()))):
        raise AssertionError("Workload width leaked across splits")
    cases, seen = {}, set()
    for split, widths in WIDTHS.items():
        cases[split] = []
        for width in widths:
            for shape in SHAPES:
                for slack in SLACK:
                    state, lower_bound = initial(width, shape, slack)
                    digest = fingerprint(state)
                    if digest in seen:
                        raise AssertionError("Duplicate exact world")
                    seen.add(digest)
                    actual = replay(state)
                    if slack >= 0:
                        if (actual["outcome"] != "COMMITTED" or actual["cost"] != lower_bound
                                or actual["proofs"] != sorted(state["tasks"]) or actual["errors"]):
                            raise AssertionError("Feasible case did not verify every effect at the bound")
                    elif (actual["outcome"] != "FAILED" or len(actual["proofs"]) >= width
                          or actual["cost"] > state["budget"]):
                        raise AssertionError("Under-budget case was accepted or overspent")
                    cases[split].append({"width": width, "shape": shape, "slack": slack,
                                         "initial_hash": digest, "lower_bound": lower_bound, **actual})
    return {"version": 1, "family": "budget_limit", "cases": cases}


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
