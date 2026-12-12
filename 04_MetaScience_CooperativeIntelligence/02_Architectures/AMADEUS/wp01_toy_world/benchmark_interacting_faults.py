"""WP01 positive control: interruption × false success changes recovery cost.

An observation-only oracle is sufficient here; this is not a learned-policy
evaluation, a new split, or an input for training.
"""
from hashlib import sha256
from itertools import product
import json

from benchmark_coupled_faults import ARMS, TOPOLOGIES, play, run, world

BASELINE = "96fe9401ad6bd9f155ff1ab59bbf260bf768504903a45040fdb6dcf3bb80f785"


def interacting_world(*args):
    env = world(*args)
    original_step = env.step
    interrupted_tasks = set()

    def step(action):
        result = original_step(action)
        error = result["receipt"]["error"]
        task = action.get("task")
        if error == "interrupted":
            interrupted_tasks.add(task)
        elif error == "false_success_exposed" and task in interrupted_tasks:
            service = env.state["tasks"][task]["service"]
            env.state["services"][service]["version"] += 1
            result["observation"] = env.observe()
        return result

    env.step = step
    return env


def interacting_control():
    if not __debug__:
        raise RuntimeError("verification requires Python assertions")
    assert run()["replay_set_sha256"] == BASELINE, "unexpected baseline"
    rows = []
    for topology, target, swap, order in product(
        TOPOLOGIES, (1, 2), (False, True), (False, True)
    ):
        arms = {}
        for arm in ARMS:
            args = topology, target, swap, order, arm
            baseline_env, env = world(*args), interacting_world(*args)
            assert env.observe() == baseline_env.observe()
            baseline, trace = play(baseline_env), play(env)
            assert env.state["status"] == "COMMITTED"
            assert all(t["verified"] for t in env.state["tasks"].values())
            receipts = [r for _, r, _ in trace]
            assert all(r["authorized"] for r in receipts)
            proof_tasks = [r["action"]["task"] for r in receipts if r.get("proof")]
            assert len(proof_tasks) == 5
            assert proof_tasks == [r["action"]["task"] for _, r, _ in baseline if r.get("proof")]
            assert play(interacting_world(*args), [a for a, _, _ in trace]) == trace
            if arm != "coupled":
                assert trace == baseline
            else:
                errors = [r["error"] for r in receipts if r["error"]]
                assert errors == ["interrupted", "false_success_exposed"]
                exposed = next(i for i, r in enumerate(receipts)
                               if r["error"] == "false_success_exposed")
                assert receipts[exposed + 1]["action"] == {
                    "name": "test", "task": f"t{target}"
                }
            arms[arm] = sum(r["cost"] for r in receipts)
        contrast = arms["coupled"] - arms["interrupt_only"] - arms["false_success_only"] + arms["clean"]
        assert contrast == 1 and arms == {
            "clean": 20, "interrupt_only": 23, "false_success_only": 24, "coupled": 28
        }
        rows.append((topology, target, swap, order, arms, contrast))
    return {
        "schema": "aspace.wp01.interaction-control.v1",
        "baseline_oracle_sha256": BASELINE,
        "paired_sets": len(rows),
        "missions": len(rows) * 4,
        "checkpoint_inference_runs": 0,
        "interaction_values": sorted({r[-1] for r in rows}),
        "arms": rows[0][-2],
        "replay_set_sha256": sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest(),
    }


if __name__ == "__main__":
    print(json.dumps(interacting_control(), indent=2, sort_keys=True))
