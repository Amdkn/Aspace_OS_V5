"""AMADEUS WP-A2 -- Nano-family decision head for typed DecisionQuery (NumPy, CPU).

Block math: FAITHFUL MIRROR (not import) of `Nano` in
../wp01_toy_world/nano_4x128_cpu.py. The trunk is copied line for line:

    z0 = tanh(x @ embed + embed_b);  z = z0 * m
    for i in range(depth):
        mean  = sum(z) / |valid|
        delta = tanh(z @ token_i + (mean @ context_i)[:, None] + bias_i)
        z     = (z + 0.5 * delta) * m

and its backward pass is the same as Nano.gradients(). Only the I/O changes:
the input dimension is the adapter's token_dim instead of 20 Toy World features,
and the Toy World action/wait heads are replaced by a per-family scoring vector
(score_j = z_j . head[:, family] + head_b[family]) masked to the valid options.
We mirror rather than import because Nano hard-codes FEATURES=20 and the Toy
World action vocabulary in __init__/gradients; the frozen WP01 module and its
checkpoints are left untouched. test_nano_adapter.py checks numerically that
this trunk equals Nano.forward() on shared weights.

Multi-family design: ONE shared trunk + PER-FAMILY output heads + family
one-hot in every token. Justification: pr_outcome_24h and pr_merge_latency
observe the same PRs with the same features, and pulse_next shares the repo
context columns, so a shared trunk pools 448 train queries instead of 65; the
per-family head keeps option vocabularies, temperatures and thresholds
separate, so no family can put mass on another family's option IDs.

Training: Adam exactly as Nano.fit (lr 1e-3, betas 0.9/0.999, eps 1e-8),
minibatch 32, a FIXED number of epochs chosen before looking at calibration
(no early stopping): the calibration split is used only for per-family
temperature scaling and the abstention threshold, never for model selection.
"""
from __future__ import annotations

import hashlib
import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")

import numpy as np  # noqa: E402

PROFILES = {"4x128": (4, 128), "2x32": (2, 32)}
SEEDS = (17, 23, 41)
EPOCHS = 60
BATCH = 32
LR = 0.001
TEMPERATURES = [round(0.25 * (40.0 ** (i / 39)), 6) for i in range(40)]  # same grid as WP-A


class NanoDecision:
    def __init__(self, rng, token_dim, n_families, profile="4x128"):
        depth, width = PROFILES[profile]
        self.profile, self.depth, self.width = profile, depth, width
        self.token_dim, self.n_families = token_dim, n_families

        def matrix(a, b):  # identical initializer to Nano
            return (rng.standard_normal((a, b)) * (2 / (a + b)) ** 0.5).astype(np.float32)
        self.p = {"embed": matrix(token_dim, width), "embed_b": np.zeros(width, np.float32)}
        for i in range(depth):
            self.p[f"token{i}"] = matrix(width, width)
            self.p[f"context{i}"] = matrix(width, width)
            self.p[f"bias{i}"] = np.zeros(width, np.float32)
        self.p.update(head=matrix(width, n_families), head_b=np.zeros(n_families, np.float32))

    # ---------------------------------------------------------- trunk ----
    def trunk(self, x, valid):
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
        return z, (x, m, sizes, z0, states)

    def forward(self, x, valid, fam):
        z, cache = self.trunk(x, valid)
        w = self.p["head"].T[fam]                       # [n, W]
        scores = np.einsum("njw,nw->nj", z, w) + self.p["head_b"][fam][:, None]
        logits = np.where(valid, scores, -np.inf)
        return logits, (*cache, z, fam, w)

    def gradients(self, labels, logits, cache):
        x, m, sizes, z0, states, z, fam, w = cache
        p = self.p
        logits = logits - logits.max(axis=1, keepdims=True)
        probs = np.exp(logits)
        probs /= probs.sum(axis=1, keepdims=True)
        rows = np.arange(len(labels))
        loss = -np.log(probs[rows, labels]).mean()
        probs[rows, labels] -= 1
        probs /= len(labels)                            # dL/dscore, 0 on invalid options
        g = {"head": np.zeros_like(p["head"]), "head_b": np.zeros_like(p["head_b"])}
        np.add.at(g["head"].T, fam, np.einsum("nj,njw->nw", probs, z))
        np.add.at(g["head_b"], fam, probs.sum(axis=1))
        dz = probs[..., None] * w[:, None, :]
        for i in reversed(range(self.depth)):          # == Nano.gradients
            previous, mean, delta = states[i]
            dz *= m
            dh = 0.5 * dz * (1 - delta * delta)
            g[f"token{i}"] = previous.reshape(-1, self.width).T @ dh.reshape(-1, self.width)
            g[f"context{i}"] = mean.T @ dh.sum(axis=1)
            g[f"bias{i}"] = dh.sum(axis=(0, 1))
            dz = (dz + dh @ p[f"token{i}"].T
                  + (dh.sum(axis=1) @ p[f"context{i}"].T / sizes)[:, None, :] * m)
        dz *= m * (1 - z0 * z0)
        g["embed"] = x.reshape(-1, self.token_dim).T @ dz.reshape(-1, self.width)
        g["embed_b"] = dz.sum(axis=(0, 1))
        return float(loss), g

    # ----------------------------------------------------------- utils ----
    def weights_sha256(self):
        return hashlib.sha256(b"".join(self.p[k].astype("<f4").tobytes()
                                       for k in sorted(self.p))).hexdigest()

    def n_parameters(self):
        return int(sum(v.size for v in self.p.values()))


def fit(x, valid, fam, y, *, seed, profile, token_dim, n_families, epochs=EPOCHS):
    rng = np.random.default_rng(seed)
    model = NanoDecision(rng, token_dim, n_families, profile)
    first = {k: np.zeros_like(v) for k, v in model.p.items()}
    second = {k: np.zeros_like(v) for k, v in model.p.items()}
    history, step = [], 0
    for _ in range(epochs):
        order = rng.permutation(len(y))
        total = 0.0
        for start in range(0, len(y), BATCH):
            ids = order[start:start + BATCH]
            logits, cache = model.forward(x[ids], valid[ids], fam[ids])
            loss, gradient = model.gradients(y[ids], logits, cache)
            if not np.isfinite(loss):
                raise FloatingPointError("non-finite training loss")
            step += 1
            for k, p in model.p.items():               # Adam, identical to Nano.fit
                gk = gradient[k]
                first[k] = 0.9 * first[k] + 0.1 * gk
                second[k] = 0.999 * second[k] + 0.001 * gk * gk
                mhat = first[k] / (1 - 0.9 ** step)
                vhat = second[k] / (1 - 0.999 ** step)
                p -= np.float32(LR) * (mhat / (np.sqrt(vhat) + 1e-8)).astype(np.float32)
            total += loss * len(ids)
        history.append(round(total / len(y), 6))
    return model, history


def softmax_t(logits, temperature):
    """Row softmax over valid options (invalid = -inf -> probability exactly 0)."""
    z = logits.astype(np.float64) / temperature
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


def nll(probs, y):
    return float(-np.log(np.maximum(probs[np.arange(len(y)), y], 1e-15)).mean())


def choose_temperature(logits, y):
    """Calibration-only temperature: argmin NLL, tie -> closest to T=1 (WP-A rule)."""
    return min(TEMPERATURES, key=lambda t: (round(nll(softmax_t(logits, t), y), 12), abs(np.log(t))))
