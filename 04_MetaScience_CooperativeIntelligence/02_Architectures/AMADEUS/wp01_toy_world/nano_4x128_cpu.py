"""AMADEUS Nano CPU candidates: residual context blocks, random initialization.

Default profile 4x128 preserves the pre-test freeze. The planned
8x256 profile changes width and depth only. The CLI does not read test.

Fit on expert training trajectories only. The default report is held-out
validation in the shared Toy World. This module does not evaluate the test split.
Run with OPENBLAS_NUM_THREADS=1 and OMP_NUM_THREADS=1 for bounded CPU use.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time

import numpy as np

from benchmark_nano_controls import domain, metrics
from dataset_structural_holdout import VERSION, episode, replay
from toy_world import ALL_ACTIONS, oracle_policy

ACTIONS = ("repair", "test", "verify", "reassign", "reassign")
SERVICES = ("svc_a", "svc_b")
TASKS = 9
FEATURES = 20
PROFILES = {"4x128": (4, 128), "8x256": (8, 256)}


def encode(obs):
    tasks = obs["tasks"]
    if not 1 <= len(tasks) <= TASKS or {x["id"] for x in obs["services"]} != set(SERVICES):
        raise ValueError("observation outside the supported shape")
    service = {x["id"]: x for x in obs["services"]}
    by_id = {x["id"]: x for x in tasks}
    global_features = (obs["budget"] / 100, obs["step"] / 60,
                       obs["verified_count"] / TASKS, len(tasks) / TASKS)
    result = np.zeros((TASKS, FEATURES), dtype=np.float32)
    mask = np.zeros(TASKS, dtype=bool)
    for i, t in enumerate(tasks):
        chosen = service.get(t["service"])
        deps = [by_id[d] for d in t["deps"]]
        fields = (
            t["reported_status"] == "DONE", t["verified"], t["uncertain"],
            t["soft_proof"], min(t["attempts"], 10) / 10, len(deps) / TASKS,
            all(d["verified"] for d in deps),
            sum(t["id"] in o["deps"] for o in tasks) / TASKS,
            chosen is not None, bool(chosen and chosen["up"]),
            bool(chosen and chosen["observed_version"] == chosen["version"]),
            *[t["service"] == v for v in SERVICES],
            *[service[v]["up"] for v in SERVICES],
            i / (TASKS - 1), *global_features,
        )
        result[i] = fields
        mask[i] = True
    return result, mask


def action_index(action, obs):
    name = action["name"]
    if name == "wait":
        return TASKS * len(ACTIONS)
    idx = next(i for i, t in enumerate(obs["tasks"]) if t["id"] == action["task"])
    op = 3 + SERVICES.index(action["service"]) if name == "reassign" else ACTIONS.index(name)
    return idx * len(ACTIONS) + op


def action_at(index, obs):
    if index == TASKS * len(ACTIONS):
        return {"name": "wait"}
    target, op = divmod(index, len(ACTIONS))
    action = {"name": ACTIONS[op], "task": obs["tasks"][target]["id"]}
    if action["name"] == "reassign":
        action["service"] = SERVICES[op - 3]
    return action


class Nano:
    """Shared residual token encoder with mean context; no attention claim."""
    # Default shape also supports the frozen 4x128 loader (no constructor).
    profile, depth, width = "4x128", 4, 128

    def __init__(self, rng, profile="4x128"):
        depth, width = PROFILES[profile]
        self.profile, self.depth, self.width = profile, depth, width
        def matrix(a, b):
            return (rng.standard_normal((a, b)) * (2 / (a + b))**0.5).astype(np.float32)
        self.p = {"embed": matrix(FEATURES, self.width), "embed_b": np.zeros(self.width, np.float32)}
        for i in range(self.depth):
            self.p[f"token{i}"] = matrix(self.width, self.width)
            self.p[f"context{i}"] = matrix(self.width, self.width)
            self.p[f"bias{i}"] = np.zeros(self.width, np.float32)
        self.p.update(op=matrix(self.width, len(ACTIONS)), op_b=np.zeros(len(ACTIONS), np.float32),
                      wait=matrix(self.width, 1), wait_b=np.zeros(1, np.float32))

    def forward(self, x, valid):
        p = self.p
        m = valid[..., None].astype(np.float32)
        sizes = m.sum(axis=1)
        z0 = np.tanh(x @ p["embed"] + p["embed_b"])
        z = z0 * m
        states = []
        for i in range(self.depth):
            mean = z.sum(axis=1) / sizes
            delta = np.tanh(z @ p[f"token{i}"] +
                            (mean @ p[f"context{i}"])[:, None, :] + p[f"bias{i}"])
            states.append((z, mean, delta))
            z = (z + 0.5 * delta) * m
        mean = z.sum(axis=1) / sizes
        logits = np.where(valid[..., None], z @ p["op"] + p["op_b"], -np.inf)
        return (np.concatenate((logits.reshape(len(x), -1), mean @ p["wait"] + p["wait_b"]), axis=1),
                (x, m, sizes, z0, states, z, mean))

    def gradients(self, labels, logits, cache):
        x, m, sizes, z0, states, z, mean = cache
        p = self.p
        logits = logits - logits.max(axis=1, keepdims=True)
        probs = np.exp(logits)
        probs /= probs.sum(axis=1, keepdims=True)
        rows = np.arange(len(labels))
        loss = -np.log(probs[rows, labels]).mean()
        probs[rows, labels] -= 1
        probs /= len(labels)
        op = probs[:, :-1].reshape(len(labels), TASKS, len(ACTIONS))
        w = probs[:, -1:]
        g = {"op": z.reshape(-1, self.width).T @ op.reshape(-1, len(ACTIONS)),
             "op_b": op.sum(axis=(0, 1)), "wait": mean.T @ w, "wait_b": w.sum(axis=0)}
        dz = op @ p["op"].T + (w @ p["wait"].T / sizes)[:, None, :] * m
        for i in reversed(range(self.depth)):
            previous, mean, delta = states[i]
            dz *= m
            dh = 0.5 * dz * (1 - delta * delta)
            g[f"token{i}"] = previous.reshape(-1, self.width).T @ dh.reshape(-1, self.width)
            g[f"context{i}"] = mean.T @ dh.sum(axis=1)
            g[f"bias{i}"] = dh.sum(axis=(0, 1))
            dz = (dz + dh @ p[f"token{i}"].T
                  + (dh.sum(axis=1) @ p[f"context{i}"].T / sizes)[:, None, :] * m)
        dz *= m * (1 - z0 * z0)
        g["embed"] = x.reshape(-1, FEATURES).T @ dz.reshape(-1, self.width)
        g["embed_b"] = dz.sum(axis=(0, 1))
        return float(loss), g


def training_examples():
    examples = []
    for family, seed in domain("train"):
        record = episode(family, seed, "train", oracle_policy)
        for step in record["steps"]:
            obs = step["observation"]
            examples.append((*encode(obs), action_index(step["action"], obs)))
    return (np.stack([x[0] for x in examples]), np.stack([x[1] for x in examples]),
            np.asarray([x[2] for x in examples], dtype=np.int64))


def validate(model, split="validation"):
    if split not in {"validation", "test"}:
        raise ValueError("expected a held-out split")
    def policy(obs):
        value, valid = encode(obs)
        action = action_at(int(model.forward(value[None], valid[None])[0].argmax()), obs)
        if action["name"] not in ALL_ACTIONS:
            raise AssertionError("masked vocabulary produced unauthorized action")
        return action
    policy.name = "amadeus_nano_" + getattr(model, "profile", "4x128")
    rows, hashes, failures = [], [], []
    for family, seed in domain(split):
        record = episode(family, seed, split, policy)
        if replay(record) != record["trajectory_hash"]:
            raise AssertionError("validation trajectory did not replay")
        hashes.append(record["trajectory_hash"])
        if split == "test" and record["outcome"] != "COMMITTED":
            last = record["steps"][-1]
            failures.append({"family": family, "scenario_seed": seed,
                             "budget_left_before_last": last["observation"]["budget"],
                             "verified_before_last": last["observation"]["verified_count"],
                             "task_count": last["observation"]["task_count"],
                             "last_action": last["action"], "last_error": last["error"]})
        rows.append({"outcome": record["outcome"], "cost": record["total_cost"],
                     "steps": len(record["steps"]),
                     "unauthorized": sum(not x["authorized"] for x in record["steps"])})
    result = {**metrics(rows), "trajectory_set_sha256": hashlib.sha256("".join(hashes).encode()).hexdigest()}
    if split == "test":
        result["failure_cases"] = failures
    return result


def fit(seed, epochs, *, return_model=False, profile="4x128"):
    rng = np.random.default_rng(seed)
    model = Nano(rng, profile)
    x, valid, target = training_examples()
    first = {k: np.zeros_like(v) for k, v in model.p.items()}
    second = {k: np.zeros_like(v) for k, v in model.p.items()}
    history = []
    step = 0
    for _ in range(epochs):
        order = rng.permutation(len(target))
        total = 0.0
        for start in range(0, len(target), 64):
            ids = order[start:start+64]
            logits, cache = model.forward(x[ids], valid[ids])
            loss, gradient = model.gradients(target[ids], logits, cache)
            if not np.isfinite(loss):
                raise FloatingPointError("non-finite training loss")
            step += 1
            for k, p in model.p.items():
                g = gradient[k]
                first[k] = 0.9 * first[k] + 0.1 * g
                second[k] = 0.999 * second[k] + 0.001 * g * g
                mhat = first[k] / (1 - 0.9**step)
                vhat = second[k] / (1 - 0.999**step)
                p -= 0.001 * mhat / (np.sqrt(vhat) + 1e-8)
            total += loss * len(ids)
        history.append(round(total / len(target), 6))
    weights = hashlib.sha256(b"".join(model.p[k].astype("<f4").tobytes() for k in sorted(model.p)))
    result = {"seed": seed, "epochs": epochs, "training_examples": len(target),
            "parameters": sum(p.size for p in model.p.values()), "train_loss": history,
            "validation": validate(model), "weights_sha256": weights.hexdigest()}
    return (result, model) if return_model else result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--epochs", type=int, default=12, choices=range(1, 41), metavar="1..40")
    cli.add_argument("--seeds", type=int, nargs="+", default=[17, 23, 41])
    cli.add_argument("--profile", choices=PROFILES, default="4x128")
    args = cli.parse_args()
    began = time.monotonic()
    runs = [fit(s, args.epochs, profile=args.profile) for s in args.seeds]
    print(json.dumps({"model": "amadeus_nano_" + args.profile, "generator": VERSION,
                      "numpy": np.__version__, "test_run": False,
                      "device": "cpu", "wall_seconds": round(time.monotonic()-began, 3),
                      "runs": runs}, indent=2, sort_keys=True))
