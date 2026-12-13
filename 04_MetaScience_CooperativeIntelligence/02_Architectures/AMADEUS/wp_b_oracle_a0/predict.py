#!/usr/bin/env python3
"""AMADEUS WP-B -- "Amadeus suggests, A0 confirms": DecisionEstimates.

Stored dates are local Oracle session dates in New York. Distinct Monday-to-Sunday
weeks, completed before the target week, determine Nano eligibility and splits.
Session-level baselines retain all observations before the target session.

Before the Sunday uplink of week t (a date YYYY-MM-DD), produce one
DecisionEstimate (AMD-S06) per Oracle A0 question from context available
STRICTLY BEFORE t:
  * labels of weeks < t (data/oracle_labels.jsonl, written by import_oracle.py);
  * git activity of the 7 days before t (commits, merge commits; local `git log` only);
  * WP-C shadow summary counts (summary.json) if given and its as_of < t.
Nothing about weeks >= t is ever read (tested by rewriting the future).

Models (per question):
  persistence  last observed answer, smoothed: p = (1-ALPHA) on it + ALPHA uniform
               (ALPHA=0.5 fixed a priori); no history -> uniform.
  frequency    Laplace prior (count_k + 1) / (n + K) over weeks < t.
  nano_2x32    WP-A2 Nano decision head (nano_decision.py, imported unchanged),
               profile 2x32, seed 17, 60 epochs, ONLY when >= MIN_WEEKS (default 8)
               history weeks exist; trained on the early history weeks, temperature
               on the calibration weeks only.
Calibration weeks = the last max(2, n // 4) history weeks. On them, per question:
  * champion = lowest mean Brier (tie: frequency, persistence, nano_2x32);
  * abstention threshold tau = WP-A2 frozen rule (cost 1 per accepted error,
    0.25 per A0 referral; candidates {0} U conf U {inf}; tie -> lowest tau),
    computed from the champion's calibration predictions only.
Below MIN_WEEKS: status "insufficient_data", baselines only, champion = frequency,
tau = inf (abstain = always ask A0).
Routes: SUGGEST_A0_CONFIRMS (max p >= tau) / ASK_A0. A0 answers in both cases:
nothing is ever written to Airtable or acted upon.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import subprocess
import sys
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")

import numpy as np  # noqa: E402

import import_oracle as IO  # noqa: E402

HERE = Path(__file__).resolve().parent
WPA2 = HERE.parent / "wp_a2_nano_adapter"
if str(WPA2) not in sys.path:
    sys.path.append(str(WPA2))  # appended: our own modules keep priority
import nano_decision as N  # noqa: E402  (WP-A2 Nano head, unchanged)

REPO_ROOT = HERE.parents[3]
DATA = HERE / "data"
CONTEXT_LOG = DATA / "context_log.jsonl"
ESTIMATE_SCHEMA = "amadeus.decision_estimate.v1 (AMD-S06)"
SUGGESTION_SCHEMA = "amadeus.wp_b.suggestions.v1"
MIN_WEEKS = 8
ALPHA = 0.5
ERROR_COST = 1.0
ABSTAIN_COST = 0.25
NANO_PROFILE = "2x32"
NANO_SEED = 17
MODEL_ORDER = ("frequency", "persistence", "nano_2x32")  # tie-break order
ROUND = 12
CONTEXT_KEYS = ("git_commits", "git_merges", "shadow_estimates", "shadow_resolved", "shadow_abstained")


# ------------------------------------------------------------- basics ----
def sunday_on_or_after(day):
    return day + dt.timedelta(days=(6 - day.weekday()) % 7)


def by_week(labels):
    """{week: {code: target}} -- the only view of labels the models get."""
    out = {}
    for r in labels:
        out.setdefault(r["week"], {})[r["code"]] = r["label"]["target"]
    return out


def history(weeks_map, t):
    return sorted(w for w in weeks_map if w < t)


def local_week_start(session):
    """Monday for an already-local New York civil date (not a UTC timestamp)."""
    day = dt.date.fromisoformat(session)
    return (day - dt.timedelta(days=day.weekday())).isoformat()


def completed_week_groups(sessions, target):
    """Group session dates without pooling labels or rewriting any receipt."""
    groups = {}
    boundary = local_week_start(target)
    for session in sorted(sessions):
        bucket = local_week_start(session)
        if bucket < boundary:
            groups.setdefault(bucket, []).append(session)
    return groups


def normalise(p):
    q = [round(float(x), ROUND) for x in p]
    i = q.index(max(q))
    q[i] = round(q[i] + (1.0 - sum(q)), ROUND)
    return q


def entropy(p):
    return -sum(x * math.log(x) for x in p if x > 0)


def brier(p, target):
    return sum((v - (i == target)) ** 2 for i, v in enumerate(p))


def choose_threshold(conf, correct):
    """WP-A2 frozen abstention rule (copied from wp_a2_nano_adapter/evaluate.py)."""
    if not conf:
        return math.inf
    candidates = sorted({0.0, *[float(c) for c in conf]}) + [math.inf]
    best = None
    for tau in candidates:
        cost = sum(ERROR_COST * (1 - ok) if c >= tau else ABSTAIN_COST for c, ok in zip(conf, correct))
        key = (round(cost / len(conf), ROUND), tau)
        if best is None or key < best[0]:
            best = (key, tau)
    return best[1]


# -------------------------------------------------------- baselines ----
def persistence(weeks_map, hist, code, k):
    for w in reversed(hist):
        if code in weeks_map[w]:
            p = [ALPHA / k] * k
            p[weeks_map[w][code]] += 1 - ALPHA
            return p
    return [1.0 / k] * k


def frequency(weeks_map, hist, code, k):
    counts = [1.0] * k
    for w in hist:
        if code in weeks_map[w]:
            counts[weeks_map[w][code]] += 1
    s = sum(counts)
    return [c / s for c in counts]


BASELINES = {"persistence": persistence, "frequency": frequency}


# ------------------------------------------------------------ context ----
class ContextProvider:
    """Context counts for a week t, from data observed before t only.

    Priority: an explicit entry (context log captured by an earlier run of
    predict.py, or injected by tests) else a local `git log` over [t-7d, t) UTC.
    Shadow counts exist only in captured entries (WP-C artefacts expire).
    """

    def __init__(self, entries=None, repo=REPO_ROOT, use_git=True):
        self.entries = dict(entries or {})
        self.repo, self.use_git = repo, use_git
        self._cache = {}

    def git_counts(self, t):
        if not self.use_git:
            return {"git_commits": None, "git_merges": None}
        if t in self._cache:
            return self._cache[t]
        end = dt.date.fromisoformat(t)
        start = end - dt.timedelta(days=7)
        out = {}
        for key, flag in (("git_commits", "--no-merges"), ("git_merges", "--merges")):
            try:
                proc = subprocess.run(["git", "-C", str(self.repo), "log", "--all", flag, "--format=%H",
                                       f"--since={start.isoformat()}T00:00:00Z",
                                       f"--until={end.isoformat()}T00:00:00Z"],
                                      capture_output=True, text=True, check=True, timeout=30)
                out[key] = len({x for x in proc.stdout.split() if x})
            except (OSError, subprocess.SubprocessError):
                out[key] = None
        self._cache[t] = out
        return out

    def __call__(self, t):
        base = {k: None for k in CONTEXT_KEYS}
        if t in self.entries:
            base.update({k: self.entries[t].get(k) for k in CONTEXT_KEYS})
            return base
        base.update(self.git_counts(t))
        return base


def shadow_counts(summary, t):
    """Counts from a WP-C summary.json, used only if its as_of is before week t."""
    if not summary or not str(summary.get("as_of", "9999")) < f"{t}T00:00:00Z":
        return {}
    out = {"shadow_estimates": 0, "shadow_resolved": 0, "shadow_abstained": 0}
    for fam in summary.get("families", {}).values():
        for m in fam.get("metrics", {}).values():
            out["shadow_estimates"] += int(m.get("n_estimates") or 0)
            out["shadow_resolved"] += int(m.get("n_resolved") or 0)
            out["shadow_abstained"] += int(m.get("n_abstained_all") or 0)
    return out


def git_is_shallow(repo=REPO_ROOT):
    try:
        out = subprocess.run(["git", "-C", str(repo), "rev-parse", "--is-shallow-repository"],
                             capture_output=True, text=True, timeout=10).stdout.strip()
        return out == "true"
    except (OSError, subprocess.SubprocessError):
        return None


# --------------------------------------------------------------- Nano ----
class Featuriser:
    """Week context -> option token set, WP-A2 pattern:
    token j = [ lagged answers one-hot | numeric context | missing flags ] ||
              question one-hot || option one-hot (global vocabulary)."""

    def __init__(self, schema):
        self.qs = schema["questions"]
        self.codes = [q["code"] for q in self.qs]
        self.k = {q["code"]: len(q["options"]) for q in self.qs}
        self.offset, o = {}, 0
        for q in self.qs:
            self.offset[q["code"]] = o
            o += self.k[q["code"]]
        self.n_opt_vocab = o
        self.max_options = max(self.k.values())
        self.mean = self.std = None

    def raw(self, weeks_map, t, ctx):
        prev = history(weeks_map, local_week_start(t))
        lag = weeks_map[prev[-1]] if prev else {}
        lag_vec, lag_missing = [], []
        for c in self.codes:
            v = [0.0] * self.k[c]
            if c in lag:
                v[lag[c]] = 1.0
            lag_vec += v
            lag_missing.append(0.0 if c in lag else 1.0)
        num = [math.log1p(ctx[k]) if ctx.get(k) is not None else 0.0 for k in CONTEXT_KEYS]
        num_missing = [0.0 if ctx.get(k) is not None else 1.0 for k in CONTEXT_KEYS]
        return lag_vec + lag_missing, num, num_missing

    def fit_stats(self, nums):
        arr = np.array(nums, dtype=np.float64)
        self.mean = arr.mean(axis=0)
        std = arr.std(axis=0)
        self.std = np.where(std > 0, std, 1.0)

    def tokens(self, weeks_map, t, ctx, code):
        cat, num, miss = self.raw(weeks_map, t, ctx)
        z = ((np.array(num) - self.mean) / self.std).tolist()
        base = cat + z + miss
        qhot = [1.0 if c == code else 0.0 for c in self.codes]
        x = np.zeros((self.max_options, len(base) + len(qhot) + self.n_opt_vocab), np.float32)
        valid = np.zeros(self.max_options, bool)
        for j in range(self.k[code]):
            ohot = [0.0] * self.n_opt_vocab
            ohot[self.offset[code] + j] = 1.0
            x[j] = base + qhot + ohot
            valid[j] = True
        return x, valid

    def batch(self, items):
        xs, vs, fam = zip(*[(x, v, self.codes.index(c)) for x, v, c in items])
        return np.stack(xs), np.stack(vs), np.array(fam)


def train_nano(schema, weeks_map, train_weeks, ctx_of):
    f = Featuriser(schema)
    rows = [(w, c) for w in train_weeks for c in f.codes if c in weeks_map[w]]
    if not rows:
        return None
    f.fit_stats([f.raw(weeks_map, w, ctx_of(w))[1] for w in train_weeks])
    items = [(*f.tokens(weeks_map, w, ctx_of(w), c), c) for w, c in rows]
    x, valid, fam = f.batch(items)
    y = np.array([weeks_map[w][c] for w, c in rows])
    model, hist = N.fit(x, valid, fam, y, seed=NANO_SEED, profile=NANO_PROFILE,
                        token_dim=x.shape[2], n_families=len(f.codes))
    return {"model": model, "feat": f, "loss_last": hist[-1], "n_train_rows": len(rows),
            "revision": f"wp_b.nano_decision.{NANO_PROFILE}.seed{NANO_SEED}@{model.weights_sha256()[:12]}"}


def nano_logits(nano, weeks_map, t, ctx, code):
    x, valid, fam = nano["feat"].batch([(*nano["feat"].tokens(weeks_map, t, ctx, code), code)])
    logits, _ = nano["model"].forward(x, valid, fam)
    return logits


def nano_probs(nano, logits, code, k):
    return N.softmax_t(logits, nano["temperature"])[0, :k].tolist()


# ------------------------------------------------------------- predict ----
def state_version(weeks_map, hist, t):
    digest = hashlib.sha256(json.dumps([[w, weeks_map[w]] for w in hist], sort_keys=True)
                            .encode()).hexdigest()[:12]
    return f"oracle-a0@{t}#hist-{digest}"


def predict_week(schema, labels, t, ctx_of, *, min_weeks=MIN_WEEKS):
    """Pure function of (labels of weeks < t, contexts of weeks <= t) -> suggestions dict."""
    weeks_map = by_week(labels)
    hist = history(weeks_map, t)
    weeks_map = {w: weeks_map[w] for w in hist}  # nothing about weeks >= t survives
    groups = completed_week_groups(hist, t)
    buckets = list(groups)
    n = len(buckets)
    enough = n >= min_weeks
    n_cal = min(max(2, n // 4), n - 1) if enough and n else 0
    train_buckets, cal_buckets = (buckets[:-n_cal], buckets[-n_cal:]) if n_cal else (buckets, [])
    train_w = [w for bucket in train_buckets for w in groups[bucket]]
    cal_w = [w for bucket in cal_buckets for w in groups[bucket]]
    nano = None
    if enough and cal_w:
        nano = train_nano(schema, weeks_map, train_w, ctx_of)
    sv = state_version(weeks_map, hist, t)
    ctx_t = ctx_of(t)
    cal_logits = {}
    if nano:  # one temperature over all questions, calibration weeks only
        rows = [(w, q["code"]) for w in cal_w for q in schema["questions"] if q["code"] in weeks_map[w]]
        if rows:
            lg = np.concatenate([nano_logits(nano, weeks_map, w, ctx_of(w), c) for w, c in rows])
            nano["temperature"] = N.choose_temperature(lg, np.array([weeks_map[w][c] for w, c in rows]))
            for (w, c), row in zip(rows, lg):
                cal_logits[(w, c)] = row[None, :]
        else:
            nano = None
    estimates = []
    for q in schema["questions"]:
        code, k, opts = q["code"], len(q["options"]), q["options"]
        n_labels = sum(1 for w in hist if code in weeks_map[w])
        models = {name: fn(weeks_map, hist, code, k) for name, fn in BASELINES.items()}
        if nano:
            models["nano_2x32"] = nano_probs(nano, nano_logits(nano, weeks_map, t, ctx_t, code), code, k)
        champion, tau, cal_info = "frequency", math.inf, None
        if enough:
            cal_rows = [w for w in cal_w if code in weeks_map[w]]
            if cal_rows:
                cal_p = {}
                for name, fn in BASELINES.items():  # walk-forward inside the history
                    cal_p[name] = [fn(weeks_map, history(weeks_map, local_week_start(w)), code, k) for w in cal_rows]
                if nano:
                    cal_p["nano_2x32"] = [nano_probs(nano, cal_logits[(w, code)], code, k) for w in cal_rows]
                tgt = [weeks_map[w][code] for w in cal_rows]
                scores = {m: sum(brier(p, y) for p, y in zip(ps, tgt)) / len(tgt) for m, ps in cal_p.items()}
                champion = min(scores, key=lambda m: (round(scores[m], ROUND), MODEL_ORDER.index(m)))
                conf = [max(p) for p in cal_p[champion]]
                ok = [int(p.index(max(p)) == y) for p, y in zip(cal_p[champion], tgt)]
                tau = choose_threshold(conf, ok)
                cal_info = {"weeks": cal_rows, "brier": {m: round(s, ROUND) for m, s in scores.items()}}
        p = normalise(models[champion])
        conf = max(p)
        cand = opts[p.index(conf)]["id"]
        accept = conf >= tau
        estimates.append({
            "schema": ESTIMATE_SCHEMA, "week": t, "code": code, "question_id": q["question_id"],
            "kind": q["kind"], "health": q["health"], "state_version": sv,
            "model_revision": nano["revision"] if champion == "nano_2x32" else f"wp_b.{champion}.v1",
            "champion": champion,
            "distribution": [{"id": o["id"], "p": v} for o, v in zip(opts, p)],
            "candidate": cand,
            "uncertainty": {"entropy_nats": round(entropy(p), ROUND), "one_minus_max_p": round(1 - conf, ROUND)},
            "abstain": not accept, "route": "SUGGEST_A0_CONFIRMS" if accept else "ASK_A0",
            "threshold": tau if math.isfinite(tau) else "inf",
            "n_history_labels": n_labels, "calibration": cal_info,
            "models": {m: normalise(v) for m, v in models.items()},
            "cost": {"parameters": nano["model"].n_parameters()} if champion == "nano_2x32" else {"parameters": 0},
            "latency_ms": None, "dispatched": False})
    return {
        "schema": SUGGESTION_SCHEMA, "week": t, "state_version": sv,
        "status": "ok" if enough else "insufficient_data",
        "n_history_weeks": n, "n_history_sessions": len(hist), "min_weeks": min_weeks,
        # Keep the legacy date arrays while also exposing unambiguous week boundaries.
        "split": {"train_weeks": train_w, "calibration_weeks": cal_w,
                  "train_week_starts": train_buckets, "calibration_week_starts": cal_buckets},
        "context": ctx_t,
        "nano": ({"revision": nano["revision"], "temperature": nano["temperature"],
                  "n_train_rows": nano["n_train_rows"], "final_train_loss": nano["loss_last"]}
                 if nano else {"status": "not trained", "reason": f"{n} < {min_weeks} history weeks"
                               if not enough else "no calibration rows"}),
        "estimates": estimates, "writes": {"airtable": 0, "github": 0}}


# ------------------------------------------------------------ markdown ----
def markdown(sug, schema):
    names = {q["code"]: q for q in schema["questions"]}
    lines = [f"# Amadeus suggère, A0 confirme — semaine du {sug['week']}", ""]
    if sug["status"] != "ok":
        lines += [f"**Données insuffisantes** : {sug['n_history_weeks']} semaine(s) d'historique "
                  f"(< {sug['min_weeks']}). Aucune suggestion fiable : réponds aux 10 questions librement.", ""]
    lines += ["| Q | Suggestion | Confiance | Action |", "|---|---|---|---|"]
    for e in sug["estimates"]:
        q = names[e["code"]]
        label = next(o["airtable_name"] for o in q["options"] if o["id"] == e["candidate"])
        conf = 1 - e["uncertainty"]["one_minus_max_p"]
        if e["n_history_labels"] == 0:
            label, act = "—", ("santé non importée (défaut)" if q["health"] else "pas d'historique") + " → réponds"
        else:
            act = "confirme ou corrige" if e["route"] == "SUGGEST_A0_CONFIRMS" else "réponds (je m'abstiens)"
        lines.append(f"| {e['code']} {q['field_name'].split(' ', 1)[1]} | {label} | {conf:.0%} | {act} |")
    lines += ["", "Rien n'est écrit dans Airtable : c'est ta réponse du dimanche qui fait foi."]
    return "\n".join(lines) + "\n"


def load_context_log(path=CONTEXT_LOG):
    p = Path(path)
    if not p.exists():
        return {}
    return {r["week"]: r for r in (json.loads(x) for x in p.read_text("utf-8").splitlines() if x.strip())}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Amadeus suggests, A0 confirms (WP-B)")
    ap.add_argument("--labels", default=str(IO.DEFAULT_OUT))
    ap.add_argument("--week", default=None, help="target Sunday YYYY-MM-DD (default: next Sunday on/after today UTC)")
    ap.add_argument("--min-weeks", type=int, default=MIN_WEEKS)
    ap.add_argument("--shadow-summary", default=None, help="WP-C summary.json (used only if as_of < week)")
    ap.add_argument("--context-log", default=str(CONTEXT_LOG))
    ap.add_argument("--record-context", action="store_true",
                    help="append the target week's context counts to --context-log (counts only)")
    ap.add_argument("--no-git", action="store_true")
    ap.add_argument("--out", required=True, help="output directory for suggestions_<week>.json/.md")
    args = ap.parse_args(argv)
    week = args.week or sunday_on_or_after(dt.datetime.now(dt.timezone.utc).date()).isoformat()
    IO.parse_week(week)
    schema = IO.load_schema()
    labels = IO.load_labels(args.labels)
    log = load_context_log(args.context_log)
    provider = ContextProvider(log, use_git=not args.no_git)
    if week not in log:
        live = provider(week)
        if args.shadow_summary:
            live.update(shadow_counts(json.loads(Path(args.shadow_summary).read_text("utf-8")), week))
        provider.entries[week] = live
    sug = predict_week(schema, labels, week, provider, min_weeks=args.min_weeks)
    sug["git_shallow"] = git_is_shallow() if not args.no_git else None
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"suggestions_{week}.json").write_text(json.dumps(sug, indent=1, ensure_ascii=False, sort_keys=True)
                                                  + "\n", encoding="utf-8")
    (out / f"suggestions_{week}.md").write_text(markdown(sug, schema), encoding="utf-8")
    if args.record_context and week not in log:
        with open(args.context_log, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"week": week, **provider.entries[week]}, sort_keys=True) + "\n")
    print(json.dumps({"week": week, "status": sug["status"], "n_history_weeks": sug["n_history_weeks"],
                      "ask_a0": sum(e["abstain"] for e in sug["estimates"]), "out": str(out)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
