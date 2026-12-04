"""WP05 CPU research canary; no network, runtime integration or real dispatch.

OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 PYTHONPATH=/path/to/wp01_toy_world \
  python wp05_recursive_link.py --weights /path/to/private/safetensors
"""
import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from time import process_time_ns

import numpy as np
from benchmark_nano_controls import domain
from dataset_structural_holdout import StructuralWorld, episode, features
from nano_4x128_cpu import ACTIONS, action_at, action_index, encode
from nano_safetensors import load_checkpoint
from toy_world import ALL_ACTIONS, MAX_STEPS, ToyWorld, _service, _task, oracle_policy, state_hash

HASHES = {
    17: "3c298d555728d0fd0a62ce635e93b31188edcd55accfc31956afcb9ad49c91d3",
    23: "60c5ac9b903fd4a3821eebfde97ea1b45dd3682aef7599efeee903617d3b3a57",
    41: "af053be900e7b552b481d67bb74a6baa0a4a07a40c740f6d3c1253c59a222fe8",
}
PAIRS = ((17, 23), (23, 41), (41, 17))
ARMS = ("solo_full", "solo_local", "typed_action", "typed_vote", "latent_zero",
        *(f"{a}_{r}" for a in ("latent", "shuffled", "typed_rerun") for r in (1, 2, 3)),
        "latent_early")

def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

def views(obs):
    # Simulate one worker seeing current service versions while another sees
    # only its last-known versions. Neither sees the simulator's hidden state.
    local = deepcopy(obs)
    for item in local["services"]:
        item["version"] = item["observed_version"]
    return local, obs

def hidden(model, obs, *, verify=False):
    x, m = encode(obs)
    logits, cache = model.forward(x[None], m[None])
    states = cache[-2][0, m]
    if verify:
        scores = np.r_[logits[0, :len(states)*5], logits[0, -1]]
        restored = readout(model, states)
        np.testing.assert_allclose(restored, scores, rtol=1e-5, atol=2e-6)
        assert restored.argmax() == scores.argmax()
    return states

def readout(model, states):
    p = model.p
    return np.r_[(states @ p["op"] + p["op_b"]).ravel(),
                 states.mean(axis=0) @ p["wait"] + p["wait_b"]]

def code(logits, obs):
    index = int(logits.argmax())
    return 45 if index == len(obs["tasks"]) * len(ACTIONS) else index

class Link:
    """Two-layer residual, fitted only on training trajectories.

    Fixed random tanh features + ridge; output lives in the target Nano space.
    This is not the paper's joint end-to-end gradient training. Rank of the
    fitted output is <=6 (frozen action and wait heads).
    """
    def __init__(self, target, examples, seed):
        rng = np.random.default_rng(seed)
        self.first = rng.normal(0, 0.08, (256, 64)).astype("f4")
        self.bias = rng.normal(0, 0.10, 64).astype("f4")
        src, labels = [], []
        head = np.concatenate((target.p["op"], target.p["wait"]), axis=1)
        inverse = np.linalg.pinv(head)
        for source_states, target_states, action_number in examples:
            raw = target_states @ head + np.r_[target.p["op_b"], target.p["wait_b"]]
            desired = np.zeros_like(raw)
            if action_number == 45:
                desired[:, -1] = 2.5
            else:
                i, op = divmod(action_number, 5)
                desired[i, op] = 2.5
            src.append(self.phi(source_states))
            labels.append(np.clip(desired - raw, -3, 3))
        x = np.concatenate(src).astype("f8")
        y = np.concatenate(labels).astype("f8")
        second = np.linalg.solve(x.T @ x + 20 * np.eye(x.shape[1]), x.T @ y)
        self.second = (second @ inverse).astype("f4")

    def phi(self, states):
        context = np.broadcast_to(states.mean(axis=0), states.shape)
        return np.tanh(np.concatenate((states, context), axis=1) @ self.first + self.bias)

    def __call__(self, states):
        return self.phi(states) @ self.second

def fit(left, right, rows, seed):
    lr, rl = [], []
    for obs, action in rows:
        a, b = views(obs)
        sa, sb = hidden(left, a, verify=True), hidden(right, b, verify=True)
        label = action_index(action, obs)
        lr.append((sa, sb, label))
        rl.append((sb, sa, label))
    return Link(right, lr, seed), Link(left, rl, seed + 1)

def proposal(arm, obs, left, right, links):
    # Return only a typed local action, costed message bytes and rounds.
    a, b = views(obs)
    sa = hidden(left, a) if arm != "solo_full" else None
    sb = hidden(right, b) if arm != "solo_local" else None
    if arm.startswith("solo"):
        states, model = (sb, right) if arm == "solo_full" else (sa, left)
        return code(readout(model, states), obs), 0, 0
    la, lb = readout(left, sa), readout(right, sb)
    if arm.startswith("typed"):
        rounds = int(arm[-1]) if arm.startswith("typed_rerun") else 1
        for r in range(rounds):
            if r:
                # Budget-control: repeat the same frozen pair at the same observation.
                la = readout(left, hidden(left, a))
                lb = readout(right, hidden(right, b))
            pa, pb = int(la.argmax()), int(lb.argmax())
            # Two one-byte action IDs/round for vote/compute control. No confidences sent.
            if arm != "typed_action":
                la[pa] += 0.25
                la[pb] += 0.5
        return code(lb if arm == "typed_action" else la, obs), rounds * (1 if arm == "typed_action" else 2), rounds
    lr, rl = links
    rounds = (3 if arm == "latent_early" else
              1 if arm == "latent_zero" else int(arm[-1]))
    base_a, base_b = sa, sb
    previous = code(la, obs)
    for i in range(1, rounds + 1):
        # Round-count control: same pair, same tensors and bytes, different slot mapping.
        ma, mb = (np.roll(sa, 1, axis=0), np.roll(sb, -1, axis=0)) if arm.startswith("shuffled") else (sa, sb)
        da, db = rl(mb), lr(ma)
        scale = 0.0 if arm == "latent_zero" else 0.5
        sa, sb = base_a + scale * da, base_b + scale * db
        current = code(readout(left, sa), obs)
        if arm == "latent_early" and i >= 2 and current == previous:
            break
        previous = current
    return current, i * 2 * len(sa) * 128 * 4, i

def specs():
    return tuple(product(("diamond", "braid", "join"), (7, 8), (0, 1), range(4)))

def world(spec):
    family, n, side, shift = spec
    caps = tuple(x for x in ALL_ACTIONS if x != "reassign") if side == 0 else ALL_ACTIONS
    env = ToyWorld(capabilities=caps)
    services = {s: _service(s) for s in ("svc_a", "svc_b")}
    chosen = ("svc_a", "svc_b")[side]
    services[chosen]["bump_at"] = 2 + shift
    tasks = {}
    for i in range(n):
        if family == "diamond":
            deps = {0:(), 1:(0,), 2:(0,), 3:(1, 2)}.get(i, (i-1,))
        elif family == "braid":
            deps = {0:(), 1:(), 2:(0,), 3:(0, 1), 4:(2, 3)}.get(i, (i-1,))
        else:
            deps = {0:(), 1:(), 2:(), 3:(0, 1, 2)}.get(i, (i-1, 0))
        tasks[f"t{i}"] = _task(f"t{i}", [f"t{k}" for k in deps], ("svc_a", "svc_b")[(i+side)%2])
    tasks[f"t{1+side}"].update(uncertain=True, reported_status="DONE")
    tasks[f"t{n-2}"]["interrupt_once"] = True
    env.state = dict(family=family, seed="wp05:"+str(spec), tasks=tasks, services=services,
                     budget=4*n+12, step=0, observed_versions=dict(svc_a=1,svc_b=1), status="RUNNING")
    return env

def graph_key(tasks):
    # For <=9 tasks compare bottom-up DAG signatures across relabelings.
    # Acyclic vs cyclic and depth/degree counts are conservative invariants:
    # disjoint keys are sufficient to rule out isomorphism, not to prove it.
    memo = {}
    def key(tid, active=()):
        if tid in active:
            raise ValueError("cycle")
        if tid not in memo:
            memo[tid] = tuple(sorted(key(d, (*active,tid)) for d in tasks[tid]["deps"]))
        return memo[tid]
    try:
        return tuple(sorted(key(t) for t in tasks))
    except ValueError:
        return ("cyclic",)

def episode_run(spec, policy, *, timed=False):
    env = world(spec)
    receipts, errors = [], Counter()
    bytes_sent = rounds = elapsed = 0
    for _ in range(MAX_STEPS):
        obs = features(env.observe())
        now = process_time_ns() if timed else 0
        action, b, r = policy(obs)
        if timed:
            elapsed += process_time_ns() - now
        bytes_sent += b
        rounds += r
        result = env.step(action)
        receipt = result["receipt"]
        errors[receipt.get("error") or "none"] += 1
        receipts.append((receipt, state_hash(env.state)))
        if result["terminal"]:
            break
    false = result["status"] == "COMMITTED" and not all(
        t["verified"] and t["true_status"] == "DONE" for t in env.state["tasks"].values())
    return {"status": result["status"], "false": false, "errors": dict(errors),
            "cost": sum(r[0]["cost"] for r in receipts), "bytes": bytes_sent,
            "steps": len(receipts), "rounds": rounds,
            "trace": digest(receipts), "policy_ns": elapsed}, [r[0]["action"] for r in receipts]

def replay(spec, row, actions):
    it = iter(actions)
    again, _ = episode_run(spec, lambda _: (next(it), 0, 0))
    if again["trace"] != row["trace"] or next(it, None) is not None:
        raise AssertionError("independent action replay diverged")

def run(weights):
    models = {}
    for seed, expected in HASHES.items():
        path = weights / f"nano-4x128-seed-{seed}.safetensors"
        if sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError("checkpoint file hash differs")
        models[seed] = load_checkpoint(path, seed)
        for a in models[seed].p.values():
            a.setflags(write=False)
    rows, seen_keys = [], set()
    for family, seed in domain("train"):
        env = StructuralWorld()
        env.reset(family, seed)
        seen_keys.add(graph_key(env.state["tasks"]))
        record = episode(family, seed, "train", oracle_policy)
        rows += [(s["observation"], s["action"]) for s in record["steps"]]
    prepared = {}
    for a,b in PAIRS:
        start = process_time_ns()
        links = fit(models[a], models[b], rows, 500+a)
        prepared[a,b] = (links, process_time_ns() - start)
    manifest, initial = [], set()
    for spec in specs():
        env = world(spec)
        if graph_key(env.state["tasks"]) in seen_keys:
            raise AssertionError("training graph overlap")
        signature = digest({k:v for k,v in env.state.items() if k not in ("seed","family")})
        if signature in initial:
            raise AssertionError("duplicate world")
        initial.add(signature)
        oracle, trace = episode_run(spec, lambda obs: (oracle_policy(obs),0,0))
        replay(spec, oracle, trace)
        if oracle["status"] != "COMMITTED" or oracle["false"]:
            raise AssertionError(f"oracle cannot verify {spec}: {oracle}")
        manifest.append((spec, signature, oracle["cost"], oracle["trace"]))
    report = {"manifest": digest(manifest), "distinct_missions": len(manifest),
              "training_observations": len(rows), "checkpoints": HASHES, "numpy": np.__version__,
              "external_actions": 0, "runs": {}, "policy_cpu_ns": {}, "fit_cpu_ns": {}}
    for a,b in PAIRS:
        left,right = models[a],models[b]
        links, fit_time = prepared[a,b]
        report["fit_cpu_ns"][f"{a}-{b}"] = fit_time
        for spec, _, _, _ in manifest:
            case_results = {}
            # Vary ordering deterministically to reduce systematic timing bias.
            order = list(ARMS)
            np.random.default_rng(int(digest([a,b,spec])[:8],16)).shuffle(order)
            for arm in order:
                def policy(obs):
                    action, sent, rounds = proposal(arm, obs, left, right, links)
                    return action_at(action, obs), sent, rounds
                row, actions = episode_run(spec, policy, timed=True)
                replay(spec, row, actions)
                report["policy_cpu_ns"].setdefault(arm, []).append(row.pop("policy_ns"))
                case_results[arm] = row
            assert case_results["latent_zero"]["trace"] == case_results["solo_local"]["trace"]
            assert case_results["typed_action"]["trace"] == case_results["solo_full"]["trace"]
            report["runs"][f"{a}-{b}:{spec}"] = case_results
    report["metrics"] = {
        arm: {"verified":sum(r["status"]=="COMMITTED" and not r["false"] for r in rows_),
              "false_successes":sum(r["false"] for r in rows_),
              "forbidden_proposals":sum(r["errors"].get("unauthorized_action",0) for r in rows_),
              "stale_conflicts":sum(sum(n for e,n in r["errors"].items() if "version" in e) for r in rows_),
              "cost_sum":sum(r["cost"] for r in rows_),
              "steps_sum":sum(r["steps"] for r in rows_),
              "rounds_sum":sum(r["rounds"] for r in rows_),
              "bytes_sum":sum(r["bytes"] for r in rows_)}
        for arm in ARMS for rows_ in [[v[arm] for v in report["runs"].values()]]}
    return report

if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--weights",type=Path,required=True)
    cli.add_argument("--summary",action="store_true")
    args = cli.parse_args()
    result = run(args.weights)
    if args.summary:
        result["replay_sha256"] = digest(result.pop("runs"))
        result["policy_cpu_ns"] = {k: int(np.median(v)) for k,v in result["policy_cpu_ns"].items()}
    print(json.dumps(result, sort_keys=True, indent=2))
