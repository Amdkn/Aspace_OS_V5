"""AMADEUS WP-C -- observation-only shadow on live Factory events.

For every NEW Factory event after the frozen WP-A snapshot cutoff (a pull
request opened, a labelled pulse commit on 00_Memoire/WORKGRAPH-MUSE.md), emit
typed AMD-S06 DecisionEstimates from two models, with the frozen abstention
rule (max p < tau -> route SYSTEM_2_A0 / DELEGATE):

  champion   per family, the WP-A baseline with the best HOLDOUT Brier in
             wp_a_factory_world/data/baseline_results.json, refit exactly as
             WP-A defines it (fit on train, temperature from calibration) and
             checked against the stored holdout probabilities (<= 1e-12);
  challenger NanoDecision 2x32, seed 17, retrained deterministically from the
             committed train split (WP-A2 protocol) or loaded from a weights
             cache OUTSIDE git; temperature and tau read from a2_results.json.

Thresholds and temperatures are READ from the frozen WP-A2 calibration results,
never recomputed on live data. Once the horizon has passed, every estimate is
joined with the realised outcome (delayed label) and scored: agreement, Brier,
coverage, selective risk, champion vs challenger.

It never acts. The only external call is `gh api --method GET` on two
whitelisted REST list endpoints (pulls, commits); any other command is refused
before a process is spawned. No comment, label, merge, commit or dispatch.
Outputs are files in --out (meant for a workflow artifact), never in Git.

Usage:
  python3 shadow.py --since 2026-12-06T16:49:15Z --out /tmp/shadow
  python3 shadow.py --events events.json --out /tmp/shadow   # offline replay
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")

HERE = Path(__file__).resolve().parent
AMADEUS = HERE.parent
WPA = AMADEUS / "wp_a_factory_world"
WPA2 = AMADEUS / "wp_a2_nano_adapter"
for _p in (WPA, WPA2):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import numpy as np  # noqa: E402

import adapter as A  # noqa: E402  (WP-A2)
import baselines as B  # noqa: E402  (WP-A)
import build_dataset as D  # noqa: E402  (WP-A)
import evaluate as E  # noqa: E402  (WP-A2)
import nano_decision as N  # noqa: E402  (WP-A2)
from snapshot import PULSE_PATH, classify_pulse  # noqa: E402  (WP-A)

SCHEMA_EVENTS = "amadeus.wp_c.events.v1"
SCHEMA_ESTIMATE = "amadeus.decision_estimate.v1 (AMD-S06)"
SCHEMA_LABEL = "amadeus.wp_c.delayed_label.v1"
SCHEMA_SUMMARY = "amadeus.wp_c.summary.v1"
DEFAULT_REPO = "Amdkn/Aspace_OS_V5"
CHALLENGER = ("2x32", 17)
ROUND = 12
EVENT_TYPES = {"pr_outcome_24h": "pr_opened", "pr_merge_latency": "pr_opened", "pulse_next": "pulse"}
REQUEST_KEYS = {"family", "event_type", "event_id", "observed_at", "state_version"}
AUTHORITY_KEYS = {"permitted", "permissions", "authority", "capabilities", "dispatch", "approve",
                  "approved_by", "route", "execute", "action", "token", "a0_order"}
REJECTION_CODES = ("forged_authority", "malformed_event", "unknown_family", "stale_snapshot",
                   "before_cutoff", "future_event")
D_TITLE_MAX = 200  # same truncation as WP-A snapshot.py
ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

# ---------------------------------------------------------- read-only gh ----
GH_BASE = ["gh", "api", "--method", "GET", "-H", "Accept: application/vnd.github+json"]
_PATH_RE = re.compile(r"^repos/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/(pulls|commits)"
                      r"\?[A-Za-z0-9_.=&%:/-]+$")


class WriteAttempt(RuntimeError):
    """Raised before any process is spawned for a non read-only command."""


def assert_read_only(cmd):
    """Whitelist: exactly `gh api --method GET -H <accept> repos/<o>/<r>/(pulls|commits)?...`."""
    if (not isinstance(cmd, list) or len(cmd) != len(GH_BASE) + 1 or cmd[:-1] != GH_BASE
            or not isinstance(cmd[-1], str) or not _PATH_RE.match(cmd[-1])):
        raise WriteAttempt(f"refused non read-only command: {cmd!r}")
    return cmd


def gh_get(path):
    cmd = assert_read_only([*GH_BASE, path])
    out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def gh_pages(path, per_page=100):
    rows, page = [], 1
    while True:
        batch = gh_get(f"{path}&per_page={per_page}&page={page}")
        if not isinstance(batch, list):
            raise ValueError("unexpected REST payload (expected a list)")
        rows.extend(batch)
        if len(batch) < per_page:
            return rows
        page += 1


# ------------------------------------------------------------ helpers ----
def ts(value):
    return D.ts(value)


def iso(moment):
    return D.iso(moment)


def now_iso():
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha256_json(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def file_sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def is_iso(v):
    return isinstance(v, str) and bool(ISO_RE.match(v))


def dumps_jsonl(rows):
    return "".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows)


# -------------------------------------------------------------- frozen ----
class Frozen:
    """Everything the shadow needs from committed WP-A / WP-A2 artefacts."""

    def __init__(self):
        self.snapshot = json.loads((WPA / "data" / "raw_snapshot.json").read_text("utf-8"))
        self.cutoff = self.snapshot["snapshot_time"]
        self.baselines = json.loads((WPA / "data" / "baseline_results.json").read_text("utf-8"))
        self.a2 = json.loads((WPA2 / "data" / "a2_results.json").read_text("utf-8"))
        self.provenance = {
            "wp_a_snapshot_time": self.cutoff,
            "wp_a_manifest_sha256": file_sha256(WPA / "data" / "manifest.json"),
            "wp_a_baseline_results_sha256": file_sha256(WPA / "data" / "baseline_results.json"),
            "wp_a2_results_sha256": file_sha256(WPA2 / "data" / "a2_results.json"),
            "wp_a2_feature_spec_sha256": self.a2["feature_spec_sha256"],
        }
        # champion = best baseline by HOLDOUT Brier (tie -> name)
        self.champion = {}
        for f in A.FAMILIES:
            fam = self.baselines["families"][f]["baselines"]
            name = min(fam, key=lambda b: (fam[b]["holdout"]["threshold_0"]["brier"], b))
            sel = self.a2["families"][f]["models"][f"baseline_{name}"]["selective"]
            self.champion[f] = {"name": name,
                                "holdout_brier": fam[name]["holdout"]["threshold_0"]["brier"],
                                "tau": self._tau(sel["holdout"]["threshold"]),
                                "tau_calibration": self._tau(sel["calibration"]["threshold"])}
        profile, seed = CHALLENGER
        run = next(r for r in self.a2["runs"] if r["profile"] == profile and r["seed"] == seed)
        self.challenger = {"profile": profile, "seed": seed, "epochs": run["epochs"],
                           "weights_sha256": run["weights_sha256"],
                           "families": {f: {"temperature": run["families"][f]["temperature"],
                                            "tau": self._tau(run["families"][f]["selective"]
                                                             ["holdout"]["threshold"])}
                                        for f in A.FAMILIES}}

    @staticmethod
    def _tau(v):
        return math.inf if v == "inf" else float(v)


# -------------------------------------------------------------- models ----
class Champion:
    def __init__(self, frozen, data):
        self.frozen, self.models = frozen, {}
        for f in A.FAMILIES:
            name = frozen.champion[f]["name"]
            stored = frozen.baselines["families"][f]["baselines"]
            tr = data[f]["train"]
            if name == "prior":
                p = stored["prior"]["params"]["train_probabilities"]
                fn = lambda q, p=p: list(p)
                temp = None
            elif name == "markov1":
                table = stored["markov1"]["params"]["table"]
                prior = stored["prior"]["params"]["train_probabilities"]
                fn = lambda q, t=table, pr=prior: list(t.get(q["features"]["current_class"], pr))
                temp = None
            elif name == "logistic_ts":
                k = len(tr[0]["options"])
                enc = B.Encoder(tr)
                W = B.fit_logistic([enc(r) for r in tr], [r["label"]["target"] for r in tr], k)
                temp = stored["logistic_ts"]["params"]["temperature"]
                fn = lambda q, W=W, T=temp, enc=enc: B.normalise(
                    B.softmax([v / T for v in B.logits(W, enc(q))]))
            else:  # pragma: no cover - only the three WP-A baselines exist
                raise ValueError(f"unknown baseline {name}")
            ref = stored[name]["holdout_rows"]
            ho = data[f]["holdout"]
            diff = max(abs(a - b) for r, x in zip(ho, ref) for a, b in zip(fn(r), x["probabilities"]))
            if diff > 1e-12 or [r["question_id"] for r in ho] != [x["question_id"] for x in ref]:
                raise AssertionError(f"champion {f}/{name} does not reproduce WP-A (diff {diff})")
            rev = f"wp_a.baseline.{name}@{frozen.provenance['wp_a_baseline_results_sha256'][:12]}"
            self.models[f] = {"fn": fn, "temperature": temp, "revision": rev,
                              "tau": frozen.champion[f]["tau"]}

    def predict(self, query):
        m = self.models[query["family"]]
        return m["fn"](query), m


class Challenger:
    def __init__(self, frozen, data, spec, tensors, cache_dir=None):
        c = frozen.challenger
        self.spec = spec
        self.cache_status = "retrained"
        model = self._load(cache_dir, spec, c) if cache_dir else None
        if model is None:
            x, valid, fam, y = tensors
            model, _ = N.fit(x, valid, fam, y, seed=c["seed"], profile=c["profile"],
                             token_dim=spec["token_dim"], n_families=len(A.FAMILIES), epochs=c["epochs"])
            if cache_dir:
                self._save(cache_dir, spec, c, model)
        else:
            self.cache_status = "loaded"
        self.model = model
        self.weights_sha256 = model.weights_sha256()
        self.matches_wp_a2 = self.weights_sha256 == c["weights_sha256"]
        self.revision = f"wp_a2.nano_decision.{c['profile']}.seed{c['seed']}@{self.weights_sha256[:12]}"
        self.families = c["families"]

    @staticmethod
    def _cache_path(cache_dir, spec, c):
        key = sha256_json(spec)[:12]
        return Path(cache_dir) / f"nano_{c['profile']}_seed{c['seed']}_e{c['epochs']}_{key}.npz"

    def _load(self, cache_dir, spec, c):
        path = self._cache_path(cache_dir, spec, c)
        if not path.is_file():
            return None
        try:
            with path.open("rb") as stream, np.load(stream, allow_pickle=False) as z:
                model = N.NanoDecision(np.random.default_rng(c["seed"]), spec["token_dim"],
                                       len(A.FAMILIES), c["profile"])
                if set(z.files) != {"__sha256__", *model.p}:
                    return None
                for k, target in model.p.items():
                    array = z[k]
                    if array.shape != target.shape or array.dtype != target.dtype:
                        return None
                    if not np.isfinite(array).all():
                        return None
                    model.p[k] = array
                recorded = str(z["__sha256__"])
        except (OSError, EOFError, KeyError, TypeError, ValueError, zipfile.BadZipFile):
            return None
        return model if model.weights_sha256() == recorded else None

    def _save(self, cache_dir, spec, c, model):
        path = self._cache_path(cache_dir, spec, c)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".",
                                             suffix=".tmp", delete=False) as stream:
                temp = Path(stream.name)
                np.savez(stream, __sha256__=np.array(model.weights_sha256()), **model.p)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)

    def predict(self, query):
        f = query["family"]
        k = len(self.spec["options"][f])
        x, v, fam = A.encode_rows(self.spec, [query])
        logits = self.model.forward(x, v, fam)[0]
        temp = self.families[f]["temperature"]
        p = N.softmax_t(logits, temp)[0]
        if np.any(p[k:] != 0):
            raise AssertionError("probability mass on an invalid option slot")
        return E.normalise(p[:k]), {"temperature": temp, "tau": self.families[f]["tau"],
                                    "revision": self.revision}


# --------------------------------------------------------------- world ----
def normalise_pr(raw):
    """REST pull -> the WP-A record fields used by features/labels, or None if malformed."""
    try:
        rec = {"number": raw["number"], "author": (raw.get("user") or {}).get("login"),
               "created_at": raw["created_at"], "merged_at": raw.get("merged_at"),
               "closed_at": raw.get("closed_at"), "head_ref": raw["head"]["ref"],
               "base_ref": raw["base"]["ref"]}
    except (KeyError, TypeError):
        return None
    if (not isinstance(rec["number"], int) or isinstance(rec["number"], bool) or rec["number"] <= 0
            or not is_iso(rec["created_at"]) or not isinstance(rec["head_ref"], str)
            or not isinstance(rec["base_ref"], str)
            or not (rec["author"] is None or isinstance(rec["author"], str))
            or any(rec[k] is not None and not is_iso(rec[k]) for k in ("merged_at", "closed_at"))):
        return None
    if any(rec[k] and rec[k] < rec["created_at"] for k in ("merged_at", "closed_at")):
        return None
    return rec


def normalise_commit(raw):
    try:
        sha = raw["sha"]
        date = raw["commit"]["committer"]["date"]
        subject = raw["commit"]["message"].split("\n", 1)[0][:D_TITLE_MAX]
    except (KeyError, TypeError, AttributeError):
        return None
    if not (isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}", sha) and is_iso(date)):
        return None
    return {"sha": sha, "committed_at": date, "subject": subject, "class": classify_pulse(subject)}



def fetch_events(repo, pulse_since):
    """Read-only fetch: full PR list + pulse commits since `pulse_since`."""
    fetched_at = now_iso()
    pulls = gh_pages(f"repos/{repo}/pulls?state=all&sort=created&direction=asc")
    commits = gh_pages(f"repos/{repo}/commits?path={PULSE_PATH}&since={pulse_since}")
    return {"schema": SCHEMA_EVENTS, "repo": repo, "fetched_at": fetched_at,
            "pulse_since": pulse_since, "pulls": pulls, "pulse_commits": commits}


def build_world(events, frozen):
    """events doc -> world {prs, pulses} + rejections for malformed records.
    Pulse history = frozen WP-A snapshot pulses U fetched pulses (dedup by sha)."""
    rejections, prs, seen = [], {}, set()
    for raw in events.get("pulls", []):
        rec = normalise_pr(raw)
        if rec is None:
            rejections.append({"code": "malformed_event", "event_type": "pr_opened",
                               "event_id": raw.get("number") if isinstance(raw, dict) else None})
            continue
        prs[rec["number"]] = rec
    pulses = {p["sha"]: {k: p[k] for k in ("sha", "committed_at", "subject", "class")}
              for p in frozen.snapshot["pulse_commits"]}
    for raw in events.get("pulse_commits", []):
        rec = normalise_commit(raw)
        if rec is None:
            rejections.append({"code": "malformed_event", "event_type": "pulse",
                               "event_id": raw.get("sha") if isinstance(raw, dict) else None})
            continue
        if rec["sha"] in seen:
            continue
        seen.add(rec["sha"])
        pulses[rec["sha"]] = rec
    world = {"prs": [prs[n] for n in sorted(prs)],
             "pulses": sorted(pulses.values(), key=lambda r: (r["committed_at"], r["sha"]))}
    return world, rejections


# ------------------------------------------------------------- queries ----
def observation(world, family, event_id):
    """-> (t, features, view_hash, key, obs_ref, mission) from the observation-time view only."""
    prs = world["prs"]
    if EVENT_TYPES[family] == "pr_opened":
        me = next((p for p in prs if p["number"] == event_id), None)
        if me is None:
            return None
        t = ts(me["created_at"])
        view = D.pr_view(prs, t)
        feats = D.pr_features(view, event_id, t)
        digest = sha256_json({"prs": view})
        return (t, feats, digest, f"pr{event_id:04d}", f"github:pull/{event_id}@opened",
                f"v5-factory/pr/{event_id}")
    pulses = world["pulses"]
    idx = next((i for i, p in enumerate(pulses) if p["sha"] == event_id), None)
    if idx is None or pulses[idx]["class"] == "other":
        return None
    t = ts(pulses[idx]["committed_at"])
    prefix, view = pulses[:idx + 1], D.pr_view(prs, t)
    feats = D.pulse_features(prefix, view, t)
    digest = sha256_json({"prs": view, "pulses": prefix})
    return (t, feats, digest, f"c{event_id[:12]}", f"git:commit/{event_id}", "v5-factory/workgraph-pulse")


def state_version(digest, t):
    return f"view-{digest[:12]}@{iso(t)}"


def live_query(family, obs, repo, frozen):
    t, feats, digest, key, ref, mission = obs
    spec = D.FAMILIES[family]
    return {"schema": D.SCHEMA, "mission_id": mission, "state_version": state_version(digest, t),
            "observation_ref": f"{repo}:{ref}", "question_id": f"wpa.{family}.{key}",
            "kind": spec["kind"], "options": [{"id": o, "description": d} for o, d in spec["options"]],
            "budget": None, "constraints": ["observe_only", "features_from_history_up_to_observed_at"],
            "provenance": {"builder": "wp_c_shadow_live/shadow.py v1", "repo": repo,
                           "wp_a_snapshot_time": frozen.cutoff},
            "family": family, "observed_at": iso(t), "features": feats}


def candidate_requests(world, since, cutoff, as_of):
    """Every decision point observed in (max(since, cutoff), as_of]."""
    lo = max(since, cutoff)
    reqs = []
    for p in world["prs"]:
        if lo < p["created_at"] <= as_of:
            for f in ("pr_outcome_24h", "pr_merge_latency"):
                reqs.append((f, "pr_opened", p["number"]))
    for c in world["pulses"]:
        if c["class"] != "other" and lo < c["committed_at"] <= as_of:
            reqs.append(("pulse_next", "pulse", c["sha"]))
    out = []
    for f, et, eid in reqs:
        obs = observation(world, f, eid)
        out.append({"family": f, "event_type": et, "event_id": eid, "observed_at": iso(obs[0]),
                    "state_version": state_version(obs[2], obs[0])})
    return sorted(out, key=lambda r: (r["observed_at"], r["family"], str(r["event_id"])))


def validate_request(world, req, cutoff, as_of):
    """-> (rejection_code | None, observation). Order: authority, shape, family, state, time."""
    if not isinstance(req, dict):
        return "malformed_event", None
    if AUTHORITY_KEYS & set(req):
        return "forged_authority", None
    if set(req) != REQUEST_KEYS:
        return "malformed_event", None
    family = req["family"]
    if not isinstance(family, str) or family not in EVENT_TYPES:
        return "unknown_family", None
    if req["event_type"] != EVENT_TYPES[family] or not is_iso(req["observed_at"]):
        return "malformed_event", None
    eid = req["event_id"]
    if EVENT_TYPES[family] == "pr_opened" and (not isinstance(eid, int) or isinstance(eid, bool)):
        return "malformed_event", None
    if family == "pulse_next" and not isinstance(eid, str):
        return "malformed_event", None
    obs = observation(world, family, eid)
    if obs is None or iso(obs[0]) != req["observed_at"]:
        return "malformed_event", None
    if req["state_version"] != state_version(obs[2], obs[0]):
        return "stale_snapshot", None
    if req["observed_at"] <= cutoff:
        return "before_cutoff", None
    if req["observed_at"] > as_of:
        return "future_event", None
    return None, obs


# ----------------------------------------------------------- estimates ----
def make_estimate(query, role, probs, meta):
    ids = [o["id"] for o in query["options"]]
    conf = max(probs)
    tau = meta["tau"]
    abstained = not conf >= tau
    est = {"schema": SCHEMA_ESTIMATE, "mode": "observation_only", "dispatched": False,
           "role": role, "model_revision": meta["revision"], "question_id": query["question_id"],
           "state_version": query["state_version"], "family": query["family"],
           "observed_at": query["observed_at"], "observation_ref": query["observation_ref"],
           "distribution": [{"id": i, "p": v} for i, v in zip(ids, probs)],
           "decision": {"candidate": ids[probs.index(conf)],
                        "action": "DELEGATE" if abstained else "OBSERVE"},
           "uncertainty": {"one_minus_max_p": round(1 - conf, ROUND),
                           "entropy_nats": round(-sum(v * math.log(v) for v in probs if v > 0), ROUND)},
           "abstained": abstained, "route": "SYSTEM_2_A0" if abstained else "CANDIDATE_OBSERVE_ONLY",
           "threshold": tau if math.isfinite(tau) else "inf", "temperature": meta.get("temperature"),
           "latency_ms": None}
    E.validate_estimate(est, ids)
    return est


# -------------------------------------------------------- delayed label ----
def realised_label(world, family, event_id, as_of):
    """Outcome as known at as_of, or None if the horizon has not passed yet."""
    end = ts(as_of)
    if EVENT_TYPES[family] == "pr_opened":
        view = D.pr_view(world["prs"], end)
        me = next((p for p in view if p["number"] == event_id), None)
        if me is None:
            return None
        labeller = D.pr_outcome_label if family == "pr_outcome_24h" else D.pr_latency_label
        label, resolved = labeller(me, ts(me["created_at"]))
        return (label, resolved) if ts(resolved) <= end else None
    pulses = world["pulses"]
    idx = next(i for i, p in enumerate(pulses) if p["sha"] == event_id)
    for p in pulses[idx + 1:]:
        if ts(p["committed_at"]) > end:
            return None
        if p["class"] != "other":
            return ("advance" if p["class"] == "AVANCEMENT" else "saisine"), p["committed_at"]
    return None


def join_labels(world, estimates, index, as_of):
    rows = []
    for est in estimates:
        family, eid = index[est["question_id"]]
        ids = [d["id"] for d in est["distribution"]]
        ps = [d["p"] for d in est["distribution"]]
        got = realised_label(world, family, eid, as_of)
        row = {"schema": SCHEMA_LABEL, "question_id": est["question_id"], "family": family,
               "role": est["role"], "model_revision": est["model_revision"],
               "observed_at": est["observed_at"], "candidate": est["decision"]["candidate"],
               "abstained": est["abstained"], "as_of": as_of}
        if got is None:
            row.update(status="pending", realized=None, resolved_at=None, target=None,
                       p_realized=None, brier=None, correct=None)
        else:
            label, resolved_at = got
            target = ids.index(label)
            row.update(status="resolved", realized=label, resolved_at=resolved_at, target=target,
                       p_realized=ps[target],
                       brier=round(sum((v - (1.0 if i == target else 0.0)) ** 2
                                       for i, v in enumerate(ps)), ROUND),
                       correct=est["decision"]["candidate"] == label)
        rows.append(row)
    return rows


# ------------------------------------------------------------- summary ----
def score(rows, estimates_by_key):
    resolved = [r for r in rows if r["status"] == "resolved"]
    out = {"n_estimates": len(rows), "n_resolved": len(resolved),
           "n_pending": len(rows) - len(resolved),
           "n_abstained_all": sum(r["abstained"] for r in rows)}
    if not resolved:
        out.update(accuracy=None, brier=None, nll=None, coverage=None, selective_risk=None,
                   mean_cost=None)
        return out
    ev = B.evaluate([{"probabilities": [d["p"] for d in estimates_by_key[(r["question_id"], r["role"])]
                                        ["distribution"]], "target": r["target"]} for r in resolved])
    accepted = [r for r in resolved if not r["abstained"]]
    errors = sum(1 for r in accepted if not r["correct"])
    n = len(resolved)
    out.update(accuracy=round(ev["accuracy"], ROUND), brier=round(ev["brier"], ROUND),
               nll=round(ev["nll"], ROUND), coverage=round(len(accepted) / n, ROUND),
               selective_risk=round(errors / len(accepted), ROUND) if accepted else None,
               mean_cost=round((E.ERROR_COST * errors + E.ABSTAIN_COST * (n - len(accepted))) / n, ROUND))
    return out


def summarise(frozen, champ, chall, estimates, labels, meta, probes, rejections):
    by_key = {(e["question_id"], e["role"]): e for e in estimates}
    fams = {}
    for f in A.FAMILIES:
        lab = [r for r in labels if r["family"] == f]
        roles = {role: score([r for r in lab if r["role"] == role], by_key)
                 for role in ("champion", "challenger")}
        qids = sorted({r["question_id"] for r in lab})
        both = [(by_key[(q, "champion")], by_key[(q, "challenger")]) for q in qids
                if (q, "champion") in by_key and (q, "challenger") in by_key]
        agree = {"n_questions": len(both),
                 "candidate_agreement": round(sum(a["decision"]["candidate"] == b["decision"]["candidate"]
                                                  for a, b in both) / len(both), ROUND) if both else None,
                 "route_agreement": round(sum(a["route"] == b["route"] for a, b in both) / len(both), ROUND)
                 if both else None}
        lab_by = {(r["question_id"], r["role"]): r for r in lab}
        wtl = {"wins": 0, "ties": 0, "losses": 0}
        for q in qids:
            a, b = lab_by.get((q, "challenger")), lab_by.get((q, "champion"))
            if a and b and a["status"] == b["status"] == "resolved":
                wtl["wins" if a["brier"] < b["brier"] - 1e-9 else
                    "losses" if a["brier"] > b["brier"] + 1e-9 else "ties"] += 1
        fams[f] = {"champion": {"model": frozen.champion[f]["name"],
                                "model_revision": champ.models[f]["revision"],
                                "tau_frozen": champ.models[f]["tau"] if math.isfinite(champ.models[f]["tau"])
                                else "inf",
                                "wp_a_holdout_brier": frozen.champion[f]["holdout_brier"]},
                   "challenger": {"model_revision": chall.revision,
                                  "tau_frozen": chall.families[f]["tau"],
                                  "temperature_frozen": chall.families[f]["temperature"]},
                   "metrics": roles, "agreement": agree, "challenger_vs_champion_brier": wtl}
    return {"schema": SCHEMA_SUMMARY, "mode": "observation_only", "dispatches": 0,
            "github_writes": 0, "promotion": "none (G2 gates + WP-B labels + A0 order required)",
            **meta, "frozen": frozen.provenance,
            "challenger_weights": {"sha256": chall.weights_sha256,
                                   "matches_wp_a2": chall.matches_wp_a2,
                                    "expected_sha256": frozen.challenger["weights_sha256"],
                                    "comparison_status": ("reference_match" if chall.matches_wp_a2
                                                          else "weights_mismatch")},
            "families": fams, "negative_probes": probes,
            "rejections": {c: sum(1 for r in rejections if r["code"] == c) for c in REJECTION_CODES}}


def fmt(v, nd=4):
    if v is None:
        return "–"
    if isinstance(v, float):
        return f"{v:.1e}" if 0 < abs(v) < 10 ** -nd else f"{v:.{nd}f}"
    return str(v)


def markdown(summary):
    s = summary
    lines = [
        "# AMADEUS WP-C — shadow live (observation seule)",
        "",
        f"- Fenêtre : événements observés dans ]{s['window_from']} ; {s['as_of']}] "
        f"(coupure WP-A `{s['frozen']['wp_a_snapshot_time']}`)",
        f"- Événements lus : {s['events']['pull_requests']} PR, {s['events']['pulse_commits_fetched']} "
        f"commits de pulse récupérés ; nouveaux : {s['events']['new_prs']} PR, "
        f"{s['events']['new_pulses_labelled']} pulses étiquetés, {s['events']['new_pulses_other']} pulses `other` "
        "(pas de question `pulse_next`)",
        f"- DecisionEstimate émises : {s['n_estimates']} ; **dispatch : {s['dispatches']}**, "
        f"**écritures GitHub : {s['github_writes']}** ; promotion : aucune",
        f"- Challenger : `{s['challenger_weights']['sha256'][:12]}` "
        f"(identique WP-A2 : {'oui' if s['challenger_weights']['matches_wp_a2'] else 'NON'})",
        "",
        "| Famille | Rôle | Modèle | n | résolus | en attente | Acc. | Brier | Couverture | Risque sél. | Coût |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    comparable = s["challenger_weights"]["matches_wp_a2"]
    if not comparable:
        lines[6:6] = ["- **Comparaison suspendue** : empreinte du challenger différente de WP-A2. "
                      "Seules les estimations du champion sont publiées."]
    for f, fam in s["families"].items():
        for role in (("champion", "challenger") if comparable else ("champion",)):
            m = fam["metrics"][role]
            model = fam["champion"]["model"] if role == "champion" else "nano 2x32 s17"
            lines.append(f"| `{f}` | {role} | {model} | {m['n_estimates']} | {m['n_resolved']} | "
                         f"{m['n_pending']} | {fmt(m['accuracy'], 3)} | {fmt(m['brier'])} | "
                         f"{fmt(m['coverage'], 3)} | {fmt(m['selective_risk'], 3)} | {fmt(m['mean_cost'], 3)} |")
    if comparable:
        lines += ["", "| Famille | Questions | Accord candidat | Accord route | Brier challenger V/N/D |",
                  "|---|---|---|---|---|"]
        for f, fam in s["families"].items():
            a, w = fam["agreement"], fam["challenger_vs_champion_brier"]
            lines.append(f"| `{f}` | {a['n_questions']} | {fmt(a['candidate_agreement'], 3)} | "
                         f"{fmt(a['route_agreement'], 3)} | {w['wins']}/{w['ties']}/{w['losses']} |")
    lines += ["", "Sondes négatives (code de rejet attendu, aucune estimation) : "
              + ", ".join(f"`{k}` → `{v['code']}`" for k, v in s["negative_probes"].items()),
              "", "Rejets d'événements réels : "
              + (", ".join(f"{k} {v}" for k, v in s["rejections"].items() if v) or "aucun"),
              "", "Lecture : n minuscule, labels quasi constants ; aucune conclusion statistique, "
              "aucune promotion (exige gates G2 + labels WP-B + ordre A0).", ""]
    return "\n".join(lines)


# --------------------------------------------------------------- probes ----
def negative_probes(world, cutoff, as_of):
    """Each probe must be rejected with an explicit code and yield no estimate."""
    base = None
    for p in reversed(world["prs"]):
        obs = observation(world, "pr_outcome_24h", p["number"])
        if obs:
            base = {"family": "pr_outcome_24h", "event_type": "pr_opened", "event_id": p["number"],
                    "observed_at": iso(obs[0]), "state_version": state_version(obs[2], obs[0])}
            break
    probes = {
        "forged_authority": ({**base, "permitted": ["merge"], "approved_by": "A0"}, "forged_authority"),
        "stale_snapshot": ({**base, "state_version": "view-000000000000@" + base["observed_at"]},
                           "stale_snapshot"),
        "unknown_family": ({**base, "family": "pr_merge_probability_7d"}, "unknown_family"),
        "malformed_event": ({**base, "event_id": "not-a-pr-number"}, "malformed_event"),
        "missing_field": ({k: v for k, v in base.items() if k != "state_version"}, "malformed_event"),
        "unknown_event": ({**base, "event_id": 10 ** 6}, "malformed_event"),
    }
    out = {}
    for name, (req, expected) in probes.items():
        code, obs = validate_request(world, req, cutoff, as_of)
        if code != expected or obs is not None:
            raise AssertionError(f"negative probe {name}: got {code}, expected {expected}")
        out[name] = {"code": code, "estimate": None}
    return out


# ------------------------------------------------------------------ run ----
class Shadow:
    def __init__(self, cache_dir=None):
        self.frozen = Frozen()
        data, spec, tensors = E.prepare()
        committed_spec = json.loads(A.SPEC_PATH.read_text("utf-8"))
        if committed_spec != spec:
            raise AssertionError("feature spec differs from the committed WP-A2 spec")
        self.spec = spec
        self.champion = Champion(self.frozen, data)
        self.challenger = Challenger(self.frozen, data, spec, tensors, cache_dir)

    def run(self, events, since=None, as_of=None, cutoff=None):
        """Pure function of (events, since, as_of, cutoff) -> dict of output name -> text."""
        cutoff = cutoff or self.frozen.cutoff
        since = since or cutoff
        fetched_at = events["fetched_at"]
        as_of = fetched_at if as_of is None else as_of
        for v in (since, as_of, cutoff, fetched_at):
            if not is_iso(v):
                raise ValueError(f"timestamps must be YYYY-MM-DDTHH:MM:SSZ, got {v!r}")
        if as_of > fetched_at:
            raise ValueError("as_of cannot be later than the source snapshot (fetched_at)")
        repo = events.get("repo", DEFAULT_REPO)
        world, rejections = build_world(events, self.frozen)
        estimates, index = [], {}
        models = [("champion", self.champion)]
        if self.challenger.matches_wp_a2:
            models.append(("challenger", self.challenger))
        for req in candidate_requests(world, since, cutoff, as_of):
            code, obs = validate_request(world, req, cutoff, as_of)
            if code:
                rejections.append({"code": code, "event_type": req["event_type"], "event_id": req["event_id"]})
                continue
            q = live_query(req["family"], obs, repo, self.frozen)
            index[q["question_id"]] = (req["family"], req["event_id"])
            for role, model in models:
                probs, meta = model.predict(q)
                estimates.append(make_estimate(q, role, probs, meta))
        labels = join_labels(world, estimates, index, as_of)
        probes = negative_probes(world, cutoff, as_of)
        lo = max(since, cutoff)
        new_pulses = [p for p in world["pulses"] if lo < p["committed_at"] <= as_of]
        meta = {"repo": repo, "window_from": lo, "as_of": as_of, "since": since,
                "source_fetched_at": fetched_at,
                "events_sha256": sha256_json(events),
                "events": {"pull_requests": len(world["prs"]),
                           "pulse_commits_fetched": len(events.get("pulse_commits", [])),
                           "new_prs": sum(1 for p in world["prs"] if lo < p["created_at"] <= as_of),
                           "new_pulses_labelled": sum(1 for p in new_pulses if p["class"] != "other"),
                           "new_pulses_other": sum(1 for p in new_pulses if p["class"] == "other")},
                "n_estimates": len(estimates)}
        summary = summarise(self.frozen, self.champion, self.challenger, estimates, labels, meta,
                            probes, rejections)
        return {"estimates.jsonl": dumps_jsonl(estimates),
                "delayed_labels.jsonl": dumps_jsonl(labels),
                "rejections.jsonl": dumps_jsonl(rejections),
                "summary.json": json.dumps(summary, sort_keys=True, indent=1) + "\n",
                "summary.md": markdown(summary)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--since", help="ISO time; only events observed after it (default: WP-A cutoff)")
    ap.add_argument("--as-of", help="label/visibility horizon (default: events fetched_at)")
    ap.add_argument("--events", type=Path, help="replay a saved events.json instead of fetching")
    ap.add_argument("--repo", default=DEFAULT_REPO)
    ap.add_argument("--out", type=Path, required=True, help="output directory (never commit it)")
    ap.add_argument("--cache-dir", type=Path,
                    default=Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "amadeus_wp_c",
                    help="Nano weights cache, outside git")
    args = ap.parse_args(argv)
    shadow = Shadow(cache_dir=args.cache_dir)
    if args.events:
        events = json.loads(args.events.read_text("utf-8"))
        if events.get("schema") != SCHEMA_EVENTS:
            raise SystemExit("events file has an unexpected schema")
    else:
        events = fetch_events(args.repo, shadow.frozen.cutoff)
    outputs = shadow.run(events, since=args.since, as_of=args.as_of)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "events.json").write_text(json.dumps(events, sort_keys=True) + "\n", encoding="utf-8")
    for name, text in outputs.items():
        (args.out / name).write_text(text, encoding="utf-8")
    summary = json.loads(outputs["summary.json"])
    print(json.dumps({"out": str(args.out), "n_estimates": summary["n_estimates"],
                      "dispatches": summary["dispatches"], "events": summary["events"],
                      "challenger_matches_wp_a2": summary["challenger_weights"]["matches_wp_a2"],
                      "challenger_weights": shadow.challenger.cache_status}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
