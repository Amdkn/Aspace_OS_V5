#!/usr/bin/env python3
"""AMADEUS WP-E -- first JEPA world model on real V5 mission states.

Not an LLM and not an imitation of one: the model learns a latent state z of the
Factory "mission" (pulse workgraph) and a predictor of the NEXT latent state,
trained in latent space (JEPA: online encoder, EMA target encoder, VICReg-style
variance/covariance terms against collapse). A small probe then reads decisions
(next pulse class) from the predicted latent, and is scored with the same
metric as the WP-A baselines (Brier on the frozen holdout).

Data: wp_a_factory_world/data/pulse_next.jsonl (454 DecisionQuery, splits
train/calibration/holdout already frozen). States are ordered by observed_at;
a transition is (state_t -> state_t+1) inside the same split.

Runs on CPU in ~1 min; on a Colab GPU in seconds. Deterministic per seed.
  python3 jepa_world.py --seeds 17 23 41 --out results.json
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "wp_a_factory_world" / "data"
# Stationary features only: `prior_prs` is a cumulative counter that only grows,
# so later (holdout) states fall outside the training range and a learned
# latent extrapolates them wrongly (v0 run: 99 % train, 1 % holdout).
NUM = ["hour_utc", "median_ttm_last10_min", "merges_last_24h", "minutes_since_last_advance",
       "minutes_since_last_merge", "minutes_since_prev_labelled", "open_prs",
       "other_pulses_last_6h", "streak_len", "weekday"]
CLIP = 3.0  # normalised inputs are clipped to [-CLIP, CLIP]
CLASSES = ["advance", "saisine"]


def load(path=DATA / "pulse_next.jsonl"):
    rows = [json.loads(l) for l in open(path, encoding="utf-8")]
    rows.sort(key=lambda r: r["observed_at"])
    return rows


def featurize(r):
    f = r["features"]
    x = [math.copysign(math.log1p(abs(float(f[k] or 0))), float(f[k] or 0)) for k in NUM]
    x += [math.sin(2 * math.pi * f["hour_utc"] / 24), math.cos(2 * math.pi * f["hour_utc"] / 24)]
    x += [1.0 if f["current_class"] == c else 0.0 for c in CLASSES]
    return x


def tensors(rows):
    X = torch.tensor([featurize(r) for r in rows], dtype=torch.float32)
    y = torch.tensor([CLASSES.index(r["label"]["option_id"]) for r in rows])
    return X, y


class Encoder(nn.Module):
    def __init__(self, d_in, d=32):
        super().__init__()
        self.net = nn.Sequential(nn.Linear(d_in, 64), nn.GELU(), nn.Linear(64, d))

    def forward(self, x):
        return self.net(x)


def vicreg_terms(z):
    std = torch.sqrt(z.var(0) + 1e-4)
    var_loss = F.relu(1 - std).mean()
    zc = z - z.mean(0)
    cov = (zc.T @ zc) / max(len(z) - 1, 1)
    off = cov - torch.diag(torch.diag(cov))
    return var_loss, (off ** 2).sum() / z.shape[1]


def brier(p, y):
    onehot = F.one_hot(y, p.shape[1]).float()
    return ((p - onehot) ** 2).sum(1).mean().item()


def run(seed, epochs=400, d=32):
    torch.manual_seed(seed)
    np.random.seed(seed)
    rows = load()
    split = {s: [r for r in rows if r["split"] == s] for s in ("train", "calibration", "holdout")}
    Xtr, ytr = tensors(split["train"])
    mu, sd = Xtr.mean(0), Xtr.std(0) + 1e-6
    norm = lambda X: ((X - mu) / sd).clamp(-CLIP, CLIP)
    data = {s: (norm(tensors(v)[0]), tensors(v)[1]) for s, v in split.items()}

    enc, tgt = Encoder(Xtr.shape[1], d), Encoder(Xtr.shape[1], d)
    tgt.load_state_dict(enc.state_dict())
    for p in tgt.parameters():
        p.requires_grad_(False)
    pred = nn.Sequential(nn.Linear(d, 64), nn.GELU(), nn.Linear(64, d))
    opt = torch.optim.AdamW(list(enc.parameters()) + list(pred.parameters()), lr=3e-3, weight_decay=1e-4)
    X = data["train"][0]
    xt, xn = X[:-1], X[1:]
    hist = []
    for ep in range(epochs):
        z = enc(xt)
        with torch.no_grad():
            zt = tgt(xn)
        jepa = F.mse_loss(pred(z), zt)
        v, c = vicreg_terms(z)
        loss = jepa + 1.0 * v + 0.04 * c
        opt.zero_grad()
        loss.backward()
        opt.step()
        with torch.no_grad():
            for pt, po in zip(tgt.parameters(), enc.parameters()):
                pt.mul_(0.99).add_(po, alpha=0.01)
        if ep % 100 == 0 or ep == epochs - 1:
            hist.append({"epoch": ep, "jepa": round(jepa.item(), 4), "var": round(v.item(), 4)})

    # Probe: decision read from the predicted next latent (world-model rollout of 1 step).
    enc.eval()
    with torch.no_grad():
        feat = {s: pred(enc(Xs)) for s, (Xs, _) in data.items()}
    probe = nn.Linear(d, len(CLASSES))
    popt = torch.optim.LBFGS(probe.parameters(), max_iter=200)

    def closure():
        popt.zero_grad()
        l = F.cross_entropy(probe(feat["train"]), data["train"][1]) + 1e-3 * probe.weight.pow(2).sum()
        l.backward()
        return l
    popt.step(closure)
    # Temperature on calibration only.
    with torch.no_grad():
        lc, yc = probe(feat["calibration"]), data["calibration"][1]
        T = min((t / 10 for t in range(3, 51)), key=lambda t: F.cross_entropy(lc / t, yc).item())
        lh, yh = probe(feat["holdout"]), data["holdout"][1]
        ph = F.softmax(lh / T, 1)
    return {"seed": seed, "temperature": T, "holdout_n": len(yh),
            "holdout_accuracy": round((ph.argmax(1) == yh).float().mean().item(), 4),
            "holdout_brier": round(brier(ph, yh), 4),
            "holdout_nll": round(F.nll_loss(torch.log(ph + 1e-12), yh).item(), 4),
            "jepa_latent_mse_final": hist[-1]["jepa"], "history": hist}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, nargs="+", default=[17, 23, 41])
    ap.add_argument("--epochs", type=int, default=400)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    base = json.load(open(DATA / "baseline_results.json"))
    ref = {k: v["holdout"]["threshold_0"]["brier"]
           for k, v in base["families"]["pulse_next"]["baselines"].items() if "holdout" in v}
    res = [run(s, a.epochs) for s in a.seeds]
    summary = {"family": "pulse_next", "model": "jepa_world_v0 (encoder 32d + EMA target + predictor + probe)",
               "runs": res, "mean_holdout_brier": round(sum(r["holdout_brier"] for r in res) / len(res), 4),
               "baselines_holdout_brier": ref}
    print(json.dumps({k: v for k, v in summary.items() if k != "runs"}, indent=1))
    for r in res:
        print(r["seed"], r["holdout_accuracy"], r["holdout_brier"], r["jepa_latent_mse_final"])
    if a.out:
        a.out.write_text(json.dumps(summary, indent=1) + "\n")


if __name__ == "__main__":
    main()
