"""AMADEUS WP-A2 -- train / calibrate / evaluate the Nano decision head on the
frozen WP-A Factory World splits, with selective control (abstention).

Protocol (all choices fixed before any holdout read):
  1. feature spec from TRAIN only (adapter.py) -> data/feature_spec.json
  2. fit NanoDecision on TRAIN (fixed epochs, no early stopping), seeds 17/23/41,
     profiles 4x128 (Nano default) and 2x32 (small-data variant)
  3. per family: temperature T on CALIBRATION (argmin NLL, WP-A grid)
  4. per family: abstention threshold tau on CALIBRATION (cost-weighted, below),
     frozen; holdout is scored once with T and tau fixed
  5. holdout metrics = Python mirror of system_one/decision_eval.mjs
     (wp_a_factory_world/baselines.evaluate), cross-checked through node.

Selective control: accept the candidate iff max probability >= tau, otherwise
ABSTAIN = route to System 2 / A0. tau minimises the mean calibration cost
    cost = ERROR_COST * [accepted and wrong] + ABSTAIN_COST * [abstained]
over candidate thresholds {0} U {calibration confidences} U {inf}; ties go to
the lowest tau (highest coverage). ERROR_COST=1, ABSTAIN_COST=0.25 (an A0
review is assumed to cost a quarter of a wrong autonomous decision); fixed a
priori, identical for every model including the WP-A baselines.

Writes data/a2_results.json (deterministic; no wall-clock values) and
data/a2_decision_estimates.jsonl (AMD-S06 DecisionEstimate per holdout query).
Model weights are NOT saved: they are reproducible from (seed, profile, spec)
and identified by their SHA-256 in the results.
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

import adapter as A
import nano_decision as N

HERE = Path(__file__).resolve().parent
WPA = HERE.parent / "wp_a_factory_world"
sys.path.insert(0, str(WPA))
import baselines as B  # noqa: E402  (stdlib-only WP-A module: metrics mirror + baselines)

DATA = HERE / "data"
RESULTS = DATA / "a2_results.json"
ESTIMATES = DATA / "a2_decision_estimates.jsonl"
DECISION_EVAL = HERE.parent / "system_one" / "decision_eval.mjs"
ERROR_COST = 1.0
ABSTAIN_COST = 0.25
ROUND = 12
SCALARS = ("accuracy", "brier", "nll", "ece")


# ------------------------------------------------------------- helpers ----
def normalise(p):
    """Round to 12 decimals, put the residual on the largest entry (stays in [0,1])."""
    q = [round(float(x), ROUND) for x in p]
    i = q.index(max(q))
    q[i] = round(q[i] + (1.0 - sum(q)), ROUND)
    return q


def pack(rows, probs):
    return [{"question_id": r["question_id"], "probabilities": normalise(p), "target": r["label"]["target"]}
            for r, p in zip(rows, probs)]


def choose_threshold(conf, correct):
    """Calibration-only abstention threshold (see module docstring). Labels of
    the holdout are never passed here."""
    conf = [float(c) for c in conf]
    candidates = sorted({0.0, *conf}) + [math.inf]
    best = None
    for tau in candidates:
        cost = sum(ERROR_COST * (1 - ok) if c >= tau else ABSTAIN_COST for c, ok in zip(conf, correct))
        key = (round(cost / len(conf), ROUND), tau)
        if best is None or key < best[0]:
            best = (key, tau)
    return best[1]


def selective(rows, tau):
    accepted = errors = 0
    for r in rows:
        p = r["probabilities"]
        if max(p) >= tau:
            accepted += 1
            errors += int(p.index(max(p)) != r["target"])
    n = len(rows)
    return {"threshold": tau if math.isfinite(tau) else "inf", "n": n, "accepted": accepted,
            "abstained": n - accepted, "coverage": round(accepted / n, ROUND),
            "selective_risk": round(errors / accepted, ROUND) if accepted else None,
            "mean_cost": round((ERROR_COST * errors + ABSTAIN_COST * (n - accepted)) / n, ROUND)}


def selective_from_cal(cal_rows, ho_rows):
    conf = [max(r["probabilities"]) for r in cal_rows]
    ok = [int(r["probabilities"].index(max(r["probabilities"])) == r["target"]) for r in cal_rows]
    tau = choose_threshold(conf, ok)
    return {"calibration": selective(cal_rows, tau), "holdout": selective(ho_rows, tau)}


def metrics(rows):
    return B.rounded(B.evaluate(rows, B.BINS, 0.0))


def summary(values):
    vals = [v for v in values if v is not None]
    if not vals:
        return None
    return {"mean": round(sum(vals) / len(vals), ROUND), "min": round(min(vals), ROUND),
            "max": round(max(vals), ROUND), "n_seeds": len(vals)}


# ---------------------------------------------------------------- Nano ----
def prepare(data=None):
    data = data if data is not None else A.load_all()
    spec = A.spec_from_data(data)
    train = [r for f in A.FAMILIES for r in data[f]["train"]]
    x, valid, fam = A.encode_rows(spec, train)
    return data, spec, (x, valid, fam, A.targets(train))


def run_nano(data, spec, train_tensors, profile, seed, epochs=N.EPOCHS):
    x, valid, fam, y = train_tensors
    model, history = N.fit(x, valid, fam, y, seed=seed, profile=profile, token_dim=spec["token_dim"],
                           n_families=len(A.FAMILIES), epochs=epochs)
    out = {"profile": profile, "seed": seed, "epochs": epochs, "parameters": model.n_parameters(),
           "weights_sha256": model.weights_sha256(), "train_loss_first_last": [history[0], history[-1]],
           "families": {}}
    rows_out = {}
    for f in A.FAMILIES:
        k = len(spec["options"][f])
        def logits_of(rows):
            xs, vs, fs = A.encode_rows(spec, rows)
            return model.forward(xs, vs, fs)[0]
        lc, lh = logits_of(data[f]["calibration"]), logits_of(data[f]["holdout"])
        temp = N.choose_temperature(lc, A.targets(data[f]["calibration"]))
        pc, ph = N.softmax_t(lc, temp), N.softmax_t(lh, temp)
        if np.any(pc[:, k:] != 0) or np.any(ph[:, k:] != 0):
            raise AssertionError("probability mass on an invalid option slot")
        cal_rows, ho_rows = pack(data[f]["calibration"], pc[:, :k]), pack(data[f]["holdout"], ph[:, :k])
        ho_raw = pack(data[f]["holdout"], N.softmax_t(lh, 1.0)[:, :k])
        out["families"][f] = {"temperature": temp, "calibration": metrics(cal_rows),
                              "holdout_uncalibrated": metrics(ho_raw), "holdout": metrics(ho_rows),
                              "selective": selective_from_cal(cal_rows, ho_rows)}
        rows_out[f] = {"calibration": cal_rows, "holdout": ho_rows}
    return out, rows_out, model


# ----------------------------------------------------------- baselines ----
def baseline_rows(data, stored):
    """Recompute WP-A baseline probabilities on calibration+holdout with the
    stored parameters, and check the holdout rows equal baseline_results.json."""
    out = {}
    for f in A.FAMILIES:
        fam = stored["families"][f]["baselines"]
        tr, cal, ho = data[f]["train"], data[f]["calibration"], data[f]["holdout"]
        k = len(tr[0]["options"])
        fns = {"prior": lambda rows, p=fam["prior"]["params"]["train_probabilities"]: [p] * len(rows)}
        if "markov1" in fam:
            table, prior = fam["markov1"]["params"]["table"], fam["prior"]["params"]["train_probabilities"]
            fns["markov1"] = lambda rows, t=table, pr=prior: [t.get(r["features"]["current_class"], pr)
                                                               for r in rows]
        enc = B.Encoder(tr)
        W = B.fit_logistic([enc(r) for r in tr], [r["label"]["target"] for r in tr], k)
        T = fam["logistic_ts"]["params"]["temperature"]
        fns["logistic_ts"] = lambda rows, W=W, T=T, enc=enc: [
            B.normalise(B.softmax([v / T for v in B.logits(W, enc(r))])) for r in rows]
        out[f] = {}
        for name, fn in fns.items():
            ho_rows = [{"question_id": r["question_id"], "probabilities": p, "target": r["label"]["target"]}
                       for r, p in zip(ho, fn(ho))]
            ref = fam[name]["holdout_rows"]
            diff = max(abs(a - b) for x, y in zip(ho_rows, ref) for a, b in zip(x["probabilities"], y["probabilities"]))
            if diff > 1e-12 or [x["question_id"] for x in ho_rows] != [y["question_id"] for y in ref]:
                raise AssertionError(f"baseline {f}/{name} not reproduced (diff {diff})")
            cal_rows = [{"question_id": r["question_id"], "probabilities": p, "target": r["label"]["target"]}
                        for r, p in zip(cal, fn(cal))]
            out[f][name] = {"calibration": cal_rows, "holdout": ho_rows}
    return out


def paired(nano_rows, base_rows):
    """Per-query wins/ties/losses of Nano vs a baseline (correctness and Brier)."""
    acc = {"wins": 0, "ties": 0, "losses": 0}
    brier = {"wins": 0, "ties": 0, "losses": 0}
    for a, b in zip(nano_rows, base_rows):
        assert a["question_id"] == b["question_id"]
        ca = int(a["probabilities"].index(max(a["probabilities"])) == a["target"])
        cb = int(b["probabilities"].index(max(b["probabilities"])) == b["target"])
        acc["wins" if ca > cb else "losses" if ca < cb else "ties"] += 1
        ba = sum((v - (i == a["target"])) ** 2 for i, v in enumerate(a["probabilities"]))
        bb = sum((v - (i == b["target"])) ** 2 for i, v in enumerate(b["probabilities"]))
        brier["wins" if ba < bb - 1e-9 else "losses" if ba > bb + 1e-9 else "ties"] += 1
    return {"correctness": acc, "brier": brier}


# ------------------------------------------------------------ estimates ----
def decision_estimates(spec, data, rows_by_run):
    lines = []
    for (profile, seed, sha, params), fams in rows_by_run:
        for f in A.FAMILIES:
            tau = fams[f]["tau"]
            for q, r in zip(data[f]["holdout"], fams[f]["holdout"]):
                p = r["probabilities"]
                conf = max(p)
                abstain = not conf >= tau
                ids = spec["options"][f]
                est = {"schema": "amadeus.decision_estimate.v1 (AMD-S06)",
                       "model_revision": f"wp_a2.nano_decision.{profile}.seed{seed}@{sha[:12]}",
                       "question_id": q["question_id"], "state_version": q["state_version"],
                       "distribution": [{"id": i, "p": v} for i, v in zip(ids, p)],
                       "candidate": ids[p.index(conf)],
                       "uncertainty": {"one_minus_max_p": round(1 - conf, ROUND),
                                       "entropy_nats": round(-sum(v * math.log(v) for v in p if v > 0), ROUND)},
                       "abstain": abstain, "route": "SYSTEM_2_A0" if abstain else "CANDIDATE_OBSERVE_ONLY",
                       "threshold": tau if math.isfinite(tau) else "inf",
                       "cost": {"parameters": params}, "latency_ms": None}
                validate_estimate(est, ids)
                lines.append(json.dumps(est, sort_keys=True))
    return lines


def validate_estimate(est, ids):
    ps = [d["p"] for d in est["distribution"]]
    if [d["id"] for d in est["distribution"]] != ids:
        raise ValueError("distribution IDs differ from the query options")
    if any(not math.isfinite(v) or v < 0 or v > 1 for v in ps) or abs(sum(ps) - 1) > 1e-8:
        raise ValueError("invalid distribution")


# ------------------------------------------------------------ crosscheck ----
def crosscheck(row_sets):
    if not shutil.which("node"):
        return {"status": "SKIPPED", "reason": "node not found"}
    script = (f"import {{evaluate}} from {json.dumps(DECISION_EVAL.as_uri())};"
              "let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{const p=JSON.parse(s);"
              "const o={};for(const k in p)o[k]=evaluate(p[k],10,0);console.log(JSON.stringify(o));});")
    proc = subprocess.run(["node", "--input-type=module", "-e", script], input=json.dumps(row_sets),
                          capture_output=True, text=True, check=True)
    js = json.loads(proc.stdout)
    worst = 0.0
    for key, rows in row_sets.items():
        py = B.evaluate(rows)
        for m in ("accuracy", "brier", "nll", "ece", "coverage"):
            worst = max(worst, abs(py[m] - js[key][m]))
        if [g["n"] for g in py["bins"]] != [g["n"] for g in js[key]["bins"]]:
            return {"status": "FAIL", "reason": f"bin counts differ for {key}"}
    return {"status": "PASS" if worst < 1e-9 else "FAIL", "max_abs_diff_lt": 1e-9 if worst < 1e-9 else worst,
            "row_sets": len(row_sets)}


# ------------------------------------------------------------------ main ----
def run_all(epochs=N.EPOCHS, seeds=N.SEEDS, profiles=tuple(N.PROFILES), with_baselines=True, check=True):
    data, spec, tensors = prepare()
    stored = json.loads((WPA / "data" / "baseline_results.json").read_text("utf-8"))
    runs, nano_rows, est_input = [], {}, []
    for profile in profiles:
        for seed in seeds:
            res, rows, model = run_nano(data, spec, tensors, profile, seed, epochs)
            runs.append(res)
            nano_rows[(profile, seed)] = rows
            est_input.append(((profile, seed, res["weights_sha256"], res["parameters"]),
                              {f: {"holdout": rows[f]["holdout"],
                                   "tau": (math.inf if res["families"][f]["selective"]["holdout"]["threshold"] == "inf"
                                           else res["families"][f]["selective"]["holdout"]["threshold"])}
                               for f in A.FAMILIES}))
    families = {}
    base = baseline_rows(data, stored) if with_baselines else {}
    for f in A.FAMILIES:
        fam_b = stored["families"][f]["baselines"]
        best = min(fam_b, key=lambda b: (fam_b[b]["holdout"]["threshold_0"]["nll"], b))
        models = {}
        for b in sorted(fam_b):
            entry = {"source": "wp_a_factory_world/data/baseline_results.json (re-read)",
                     "holdout": {m: fam_b[b]["holdout"]["threshold_0"][m] for m in (*SCALARS, "n")},
                     "holdout_bins": fam_b[b]["holdout"]["threshold_0"]["bins"]}
            if base:
                entry["selective"] = selective_from_cal(base[f][b]["calibration"], base[f][b]["holdout"])
            models[f"baseline_{b}"] = entry
        for profile in profiles:
            per = [r for r in runs if r["profile"] == profile]
            entry = {"seeds": [r["seed"] for r in per],
                     "holdout": {m: summary([r["families"][f]["holdout"][m] for r in per]) for m in SCALARS},
                     "holdout_uncalibrated": {m: summary([r["families"][f]["holdout_uncalibrated"][m] for r in per])
                                              for m in SCALARS},
                     "temperature": [r["families"][f]["temperature"] for r in per],
                     "selective_holdout": {
                         "threshold": [r["families"][f]["selective"]["holdout"]["threshold"] for r in per],
                         **{m: summary([r["families"][f]["selective"]["holdout"][m] for r in per])
                            for m in ("coverage", "selective_risk", "mean_cost")}},
                     "ece_bins_per_seed": {str(r["seed"]): r["families"][f]["holdout"]["bins"] for r in per}}
            if base:
                pairs = {str(s): paired(nano_rows[(profile, s)][f]["holdout"], base[f][best]["holdout"])
                         for s in entry["seeds"]}
                total = {k: {o: sum(p[k][o] for p in pairs.values()) for o in ("wins", "ties", "losses")}
                         for k in ("correctness", "brier")}
                entry["paired_vs_best_baseline"] = {"baseline": best, "per_seed": pairs, "sum_over_seeds": total}
            models[f"nano_decision_{profile}"] = entry
        families[f] = {"n": {s: len(data[f][s]) for s in A.SPLITS}, "options": spec["options"][f],
                       "best_baseline_by_holdout_nll": best, "models": models}
    results = {
        "schema": "amadeus.wp_a2.results.v1",
        "protocol": {"epochs": epochs, "batch": N.BATCH, "lr": N.LR, "optimizer": "Adam (mirror of Nano.fit)",
                     "early_stopping": "none (calibration used only for temperature and threshold)",
                     "temperature_grid": "WP-A grid 0.25..10 (40 log steps), argmin calibration NLL",
                     "selective_rule": {"accept_if": "max_p >= tau", "tau_from": "calibration only",
                                        "error_cost": ERROR_COST, "abstain_cost": ABSTAIN_COST,
                                        "tie_break": "lowest tau"},
                     "metrics": "mirror of system_one/decision_eval.mjs (ECE 10 fixed bins with counts)",
                     "seeds": list(seeds), "profiles": {p: N.PROFILES[p] for p in profiles}},
        "feature_spec_sha256": __import__("hashlib").sha256(
            (json.dumps(spec, indent=1, sort_keys=True) + "\n").encode()).hexdigest(),
        "numpy": np.__version__,
        "runs": runs,
        "families": families,
    }
    row_sets = {f"{f}/{p}/{s}": nano_rows[(p, s)][f]["holdout"] for (p, s) in nano_rows for f in A.FAMILIES}
    if check:
        results["decision_eval_crosscheck"] = crosscheck(row_sets)
    return results, spec, data, est_input


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args()
    began = time.monotonic()
    results, spec, data, est_input = run_all()
    if not args.no_write:
        A.write_spec(spec)
        RESULTS.write_text(json.dumps(results, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        ESTIMATES.write_text("\n".join(decision_estimates(spec, data, est_input)) + "\n", encoding="utf-8")
    table = {f"{f}/{m}": {**{k: (v["mean"] if isinstance(v, dict) else v) for k, v in e["holdout"].items()
                             if k in SCALARS},
                          "sel": e.get("selective_holdout") or e.get("selective", {}).get("holdout")}
             for f, fam in results["families"].items() for m, e in fam["models"].items()}
    print(json.dumps(table, indent=1, sort_keys=True))
    print(json.dumps({"crosscheck": results.get("decision_eval_crosscheck"),
                      "wall_seconds": round(time.monotonic() - began, 1)}))


if __name__ == "__main__":
    main()
