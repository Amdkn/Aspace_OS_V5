"""AMADEUS WP-A Factory World -- OFFLINE transparent baselines on the frozen splits.

Baselines (fitted on train only; temperature chosen on calibration only):
  prior        class frequencies of train, Laplace alpha=1 (no features)
  markov1      pulse_next only: P(next class | current class) from train, alpha=1
  logistic_ts  multinomial logistic regression (L2, full-batch gradient descent,
               zero init, fixed iterations) + temperature scaling on calibration

Metrics mirror system_one/decision_eval.mjs exactly: accuracy, multiclass Brier
(sum of squares), NLL (p clipped at 1e-15), top-label ECE with 10 fixed bins
(counts reported), coverage and selective risk at a confidence threshold.
Writes data/baseline_results.json. `--crosscheck` re-scores the holdout rows
with decision_eval.mjs through node and reports the max absolute difference.
"""
import argparse
import json
import math
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
DECISION_EVAL = HERE.parent / "system_one" / "decision_eval.mjs"
FAMILIES = ("pr_outcome_24h", "pr_merge_latency", "pulse_next")
BINS = 10
THRESHOLDS = (0.0, 0.9)
TEMPERATURES = [round(0.25 * (40.0 ** (i / 39)), 6) for i in range(40)]  # 0.25 .. 10
L2 = 0.01
LR = 0.5
ITERS = 2000
ROUND = 12


def load(family):
    rows = [json.loads(line) for line in (DATA / f"{family}.jsonl").read_text("utf-8").splitlines()]
    return {s: [r for r in rows if r["split"] == s] for s in ("train", "calibration", "holdout")}


# -------------------------------------------------------------- metrics ----
def evaluate(rows, bins=BINS, threshold=0.0):
    """Python mirror of decision_eval.mjs evaluate()."""
    if not rows:
        raise ValueError("invalid evaluation input")
    groups = [{"n": 0, "confidence": 0.0, "correct": 0} for _ in range(bins)]
    brier = nll = 0.0
    correct = accepted = errors = 0
    for r in rows:
        p, target = r["probabilities"], r["target"]
        if len(p) < 2 or not 0 <= target < len(p) or any(not math.isfinite(x) or x < 0 or x > 1
                                                          for x in p) or abs(sum(p) - 1) > 1e-8:
            raise ValueError("invalid probability row")
        conf = max(p)
        pred = p.index(conf)
        ok = int(pred == target)
        g = groups[min(bins - 1, math.floor(conf * bins))]
        g["n"] += 1
        g["confidence"] += conf
        g["correct"] += ok
        brier += sum((v - (1.0 if i == target else 0.0)) ** 2 for i, v in enumerate(p))
        nll -= math.log(max(p[target], 1e-15))
        correct += ok
        if conf >= threshold:
            accepted += 1
            errors += 1 - ok
    n = len(rows)
    ece = sum(abs(g["confidence"] - g["correct"]) / n for g in groups if g["n"])
    return {"n": n, "accuracy": correct / n, "brier": brier / n, "nll": nll / n, "ece": ece,
            "coverage": accepted / n, "selectiveRisk": errors / accepted if accepted else None,
            "bins": groups}


def rounded(obj):
    if isinstance(obj, float):
        return round(obj, ROUND)
    if isinstance(obj, dict):
        return {k: rounded(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [rounded(v) for v in obj]
    return obj


def normalise(p):
    p = [round(x, ROUND) for x in p]
    p[-1] = round(1.0 - sum(p[:-1]), ROUND)
    return p


def report(rows):
    out = {"threshold_0": rounded(evaluate(rows, BINS, 0.0))}
    for th in THRESHOLDS[1:]:
        r = evaluate(rows, BINS, th)
        out[f"threshold_{th}"] = rounded({"coverage": r["coverage"],
                                          "selectiveRisk": r["selectiveRisk"]})
    return out


# ------------------------------------------------------------- features ----
class Encoder:
    """Train-fitted encoder: numeric -> signed log1p then z-score; strings and
    weekday -> one-hot over train categories (unseen -> all zeros)."""

    def __init__(self, train):
        keys = sorted(train[0]["features"])
        self.cat = [k for k in keys if isinstance(train[0]["features"][k], str) or k == "weekday"]
        self.num = [k for k in keys if k not in self.cat]
        self.levels = {k: sorted({str(r["features"][k]) for r in train}) for k in self.cat}
        cols = [[self._num(r, k) for r in train] for k in self.num]
        self.mean = [sum(c) / len(c) for c in cols]
        self.std = [math.sqrt(sum((x - m) ** 2 for x in c) / len(c)) or 1.0
                    for c, m in zip(cols, self.mean)]

    @staticmethod
    def _num(r, k):
        v = float(r["features"][k])
        if k == "hour_utc":
            return v
        return math.copysign(math.log1p(abs(v)), v)

    def __call__(self, r):
        x = [(self._num(r, k) - m) / s for k, m, s in zip(self.num, self.mean, self.std)]
        for k in self.cat:
            x.extend(1.0 if str(r["features"][k]) == lv else 0.0 for lv in self.levels[k])
        return x + [1.0]  # bias


def softmax(z):
    m = max(z)
    e = [math.exp(v - m) for v in z]
    s = sum(e)
    return [v / s for v in e]


def fit_logistic(X, y, k):
    d = len(X[0])
    W = [[0.0] * d for _ in range(k)]
    n = len(X)
    for _ in range(ITERS):
        G = [[0.0] * d for _ in range(k)]
        for x, t in zip(X, y):
            p = softmax([sum(w * v for w, v in zip(W[c], x)) for c in range(k)])
            for c in range(k):
                g = p[c] - (1.0 if c == t else 0.0)
                if g:
                    row = G[c]
                    for j, v in enumerate(x):
                        row[j] += g * v
        for c in range(k):
            for j in range(d):
                reg = L2 * W[c][j] if j < d - 1 else 0.0
                W[c][j] -= LR * (G[c][j] / n + reg)
    return W


def logits(W, x):
    return [sum(w * v for w, v in zip(row, x)) for row in W]


def nll_at(Z, y, temp):
    return sum(-math.log(max(softmax([v / temp for v in z])[t], 1e-15)) for z, t in zip(Z, y)) / len(y)


# ------------------------------------------------------------ baselines ----
def run_family(family):
    data = load(family)
    k = len(data["train"][0]["options"])
    tr, cal, ho = data["train"], data["calibration"], data["holdout"]
    y = lambda rows: [r["label"]["target"] for r in rows]
    results = {}

    counts = [1.0] * k
    for t in y(tr):
        counts[t] += 1
    prior = normalise([c / sum(counts) for c in counts])
    pack = lambda rows, probs: [{"question_id": r["question_id"], "probabilities": p,
                                 "target": r["label"]["target"]} for r, p in zip(rows, probs)]
    results["prior"] = {"params": {"alpha": 1, "train_probabilities": prior},
                        "calibration": report(pack(cal, [prior] * len(cal))),
                        "holdout": report(pack(ho, [prior] * len(ho))),
                        "holdout_rows": pack(ho, [prior] * len(ho))}

    if family == "pulse_next":
        trans = {}
        for r in tr:
            c = r["features"]["current_class"]
            trans.setdefault(c, [1.0] * k)[r["label"]["target"]] += 1
        table = {c: normalise([v / sum(cs) for v in cs]) for c, cs in sorted(trans.items())}
        probs = lambda rows: [table.get(r["features"]["current_class"], prior) for r in rows]
        results["markov1"] = {"params": {"alpha": 1, "table": table},
                              "calibration": report(pack(cal, probs(cal))),
                              "holdout": report(pack(ho, probs(ho))),
                              "holdout_rows": pack(ho, probs(ho))}

    enc = Encoder(tr)
    W = fit_logistic([enc(r) for r in tr], y(tr), k)
    Zc = [logits(W, enc(r)) for r in cal]
    best = min(TEMPERATURES, key=lambda T: (round(nll_at(Zc, y(cal), T), 12), abs(math.log(T))))
    probs = lambda rows, T: [normalise(softmax([v / T for v in logits(W, enc(r))])) for r in rows]
    results["logistic_ts"] = {
        "params": {"l2": L2, "lr": LR, "iters": ITERS, "temperature": best,
                   "n_inputs": len(enc(tr[0])), "numeric": enc.num, "categorical": enc.cat},
        "train": report(pack(tr, probs(tr, best))),
        "calibration_uncalibrated": report(pack(cal, probs(cal, 1.0))),
        "calibration": report(pack(cal, probs(cal, best))),
        "holdout_uncalibrated": report(pack(ho, probs(ho, 1.0))),
        "holdout": report(pack(ho, probs(ho, best))),
        "holdout_rows": pack(ho, probs(ho, best)),
    }
    return {"options": [o["id"] for o in tr[0]["options"]],
            "n": {s: len(v) for s, v in data.items()}, "baselines": results}


def run_all():
    manifest = json.loads((DATA / "manifest.json").read_text("utf-8"))
    return {"manifest_sha256": {f: manifest["families"][f]["sha256"] for f in FAMILIES},
            "metric_definitions": "mirror of system_one/decision_eval.mjs (Brier sum of squares, "
                                  "NLL clip 1e-15, top-label ECE 10 fixed bins)",
            "bins": BINS, "families": {f: run_family(f) for f in FAMILIES}}


def crosscheck(results):
    """Re-score every holdout row set with decision_eval.mjs via node."""
    if not shutil.which("node"):
        return {"status": "SKIPPED", "reason": "node not found"}
    payload = {f"{f}/{b}": v["holdout_rows"] for f, fam in results["families"].items()
               for b, v in fam["baselines"].items()}
    script = (f"import {{evaluate}} from {json.dumps(DECISION_EVAL.as_uri())};"
              "let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{const p=JSON.parse(s);"
              "const o={};for(const k in p)o[k]=evaluate(p[k],10,0);console.log(JSON.stringify(o));});")
    out = subprocess.run(["node", "--input-type=module", "-e", script], input=json.dumps(payload),
                         capture_output=True, text=True, check=True).stdout
    js = json.loads(out)
    worst = 0.0
    for key, rows in payload.items():
        py = evaluate(rows)
        for m in ("accuracy", "brier", "nll", "ece", "coverage"):
            worst = max(worst, abs(py[m] - js[key][m]))
        if [g["n"] for g in py["bins"]] != [g["n"] for g in js[key]["bins"]]:
            return {"status": "FAIL", "reason": f"bin counts differ for {key}"}
    return {"status": "PASS" if worst < 1e-9 else "FAIL", "max_abs_diff": worst,
            "row_sets": len(payload)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--crosscheck", action="store_true")
    args = ap.parse_args()
    results = run_all()
    (DATA / "baseline_results.json").write_text(
        json.dumps(results, sort_keys=True, indent=1) + "\n", encoding="utf-8")
    summary = {f"{f}/{b}": {m: v["holdout"]["threshold_0"][m] for m in ("accuracy", "brier", "nll", "ece")}
               for f, fam in results["families"].items() for b, v in fam["baselines"].items()}
    print(json.dumps(summary, indent=1, sort_keys=True))
    if args.crosscheck:
        print(json.dumps({"decision_eval_crosscheck": crosscheck(results)}))


if __name__ == "__main__":
    main()
