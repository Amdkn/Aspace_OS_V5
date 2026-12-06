"""AMADEUS WP-A Factory World -- OFFLINE deterministic DecisionQuery builder.

Input : data/raw_snapshot.json (frozen, produced once by snapshot.py).
Output: data/<family>.jsonl (one DecisionQuery per line, AMD-S06 field names)
        data/manifest.json (counts per split/family, SHA-256 of every JSONL).

Families (all labels = what actually happened in the V5 history):
  pr_outcome_24h   choice  : state of a PR 24 h after it was opened
                             {merged, closed_unmerged, still_open}
  pr_merge_latency ordinal : time from opening to merge
                             {lt_15m, 15m_1h, 1h_24h, ge_24h_or_unmerged}
  pulse_next       binary  : class of the next labelled Workgraph pulse
                             {advance (AVANCEMENT), saisine (SAISINE)}

No-leakage contract: every feature of a query observed at time t is computed
from `pr_view(prs, t)` / the pulse prefix up to t, i.e. from a copy of the
history in which events after t are erased. Mutable fields whose history the
REST API does not expose (title, draft flag, final diff size, check runs) are
never used as features. No network access.
"""
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
SNAPSHOT = DATA / "raw_snapshot.json"
BUILDER = "wp_a_factory_world/build_dataset.py v1"
SCHEMA = "amadeus.decision_query.v1 (AMD-S06)"
SPLIT_FRACTIONS = (0.70, 0.15, 0.15)
SPLITS = ("train", "calibration", "holdout")
HORIZON_MIN = 24 * 60
MINUTES_CAP = 7 * 24 * 60.0
BRANCH_PREFIXES = ("a0", "amadeus", "claude", "dependabot", "docs", "feat", "fix",
                   "integration", "research", "ryan")

FAMILIES = {
    "pr_outcome_24h": {
        "kind": "choice",
        "options": [("merged", "PR merged within 24 h of opening"),
                    ("closed_unmerged", "PR closed without merge within 24 h"),
                    ("still_open", "PR still open 24 h after opening")],
    },
    "pr_merge_latency": {
        "kind": "ordinal",
        "options": [("lt_15m", "merged less than 15 min after opening"),
                    ("15m_1h", "merged between 15 min and 1 h"),
                    ("1h_24h", "merged between 1 h and 24 h"),
                    ("ge_24h_or_unmerged", "merged after 24 h or not merged")],
    },
    "pulse_next": {
        "kind": "binary",
        "options": [("advance", "next labelled pulse is AVANCEMENT"),
                    ("saisine", "next labelled pulse is SAISINE (no advance)")],
    },
}


def ts(value):
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def minutes(a, b):
    return (b - a).total_seconds() / 60.0


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------- views ----
def pr_view(prs, t):
    """History of PRs as it could be observed at time t (future erased)."""
    view = []
    for p in prs:
        if ts(p["created_at"]) > t:
            continue
        q = {k: p[k] for k in ("number", "author", "created_at", "head_ref", "base_ref")}
        q["merged_at"] = p["merged_at"] if p["merged_at"] and ts(p["merged_at"]) <= t else None
        q["closed_at"] = p["closed_at"] if p["closed_at"] and ts(p["closed_at"]) <= t else None
        view.append(q)
    return view


def branch_prefix(ref):
    head = ref.split("/", 1)[0] if "/" in ref else "none"
    return head if head in BRANCH_PREFIXES else "other"


def history_features(view, t, exclude_number=None):
    """Repository-level features from an observation-time view only."""
    others = [p for p in view if p["number"] != exclude_number]
    merges = sorted(ts(p["merged_at"]) for p in others if p["merged_at"])
    open_now = [p for p in others if ts(p["created_at"]) < t and not p["closed_at"]]
    last10 = [minutes(ts(p["created_at"]), ts(p["merged_at"]))
              for p in sorted((p for p in others if p["merged_at"]),
                              key=lambda p: (p["merged_at"], p["number"]))[-10:]]
    last10.sort()
    if last10:
        mid = len(last10) // 2
        median = last10[mid] if len(last10) % 2 else (last10[mid - 1] + last10[mid]) / 2
    else:
        median = float(MINUTES_CAP)
    since_merge = min(MINUTES_CAP, minutes(merges[-1], t)) if merges else float(MINUTES_CAP)
    return {
        "prior_prs": sum(1 for p in others if ts(p["created_at"]) < t),
        "open_prs": len(open_now),
        "merges_last_24h": sum(1 for m in merges if minutes(m, t) <= 24 * 60),
        "minutes_since_last_merge": round(since_merge, 3),
        "median_ttm_last10_min": round(median, 3),
    }


def pr_features(view, number, t):
    me = next(p for p in view if p["number"] == number)
    feats = {
        "hour_utc": t.hour,
        "weekday": t.weekday(),
        "branch_prefix": branch_prefix(me["head_ref"]),
        "author_is_bot": int(me["author"].endswith("[bot]")) if me["author"] else 0,
        "base_is_master": int(me["base_ref"] == "master"),
    }
    feats.update(history_features(view, t, exclude_number=number))
    return feats


def pulse_features(prefix, view, t):
    """prefix = all pulse commits (any class) up to and including the current one."""
    labelled = [p for p in prefix if p["class"] != "other"]
    current = labelled[-1]["class"]
    streak = 0
    for p in reversed(labelled):
        if p["class"] != current:
            break
        streak += 1
    prev_gap = minutes(ts(labelled[-2]["committed_at"]), t) if len(labelled) > 1 else MINUTES_CAP
    last_adv = [ts(p["committed_at"]) for p in labelled if p["class"] == "AVANCEMENT"]
    feats = {
        "hour_utc": t.hour,
        "weekday": t.weekday(),
        "current_class": "advance" if current == "AVANCEMENT" else "saisine",
        "streak_len": streak,
        "minutes_since_prev_labelled": round(min(MINUTES_CAP, prev_gap), 3),
        "minutes_since_last_advance": round(min(MINUTES_CAP, minutes(last_adv[-1], t)), 3)
        if last_adv else float(MINUTES_CAP),
        "other_pulses_last_6h": sum(1 for p in prefix if p["class"] == "other"
                                    and minutes(ts(p["committed_at"]), t) <= 360),
    }
    feats.update(history_features(view, t))
    return feats


# --------------------------------------------------------------- labels ----
def pr_outcome_label(p, t):
    limit = t.timestamp() + HORIZON_MIN * 60
    if p["merged_at"] and ts(p["merged_at"]).timestamp() <= limit:
        return "merged", p["merged_at"]
    if p["closed_at"] and ts(p["closed_at"]).timestamp() <= limit:
        return "closed_unmerged", p["closed_at"]
    return "still_open", iso(datetime.fromtimestamp(limit, timezone.utc))


def pr_latency_label(p, t):
    if p["merged_at"]:
        m = minutes(t, ts(p["merged_at"]))
        for bound, opt in ((15, "lt_15m"), (60, "15m_1h"), (HORIZON_MIN, "1h_24h")):
            if m < bound:
                return opt, p["merged_at"]
    end = datetime.fromtimestamp(t.timestamp() + HORIZON_MIN * 60, timezone.utc)
    return "ge_24h_or_unmerged", iso(end)


# ---------------------------------------------------------------- build ----
def make_query(family, key, t, obs_ref, mission_id, feats, label, resolved_at, ctx):
    spec = FAMILIES[family]
    ids = [o for o, _ in spec["options"]]
    return {
        "schema": SCHEMA,
        "mission_id": mission_id,
        "state_version": f"{ctx['source_sha'][:12]}@{iso(t)}",
        "observation_ref": obs_ref,
        "question_id": f"wpa.{family}.{key}",
        "kind": spec["kind"],
        "options": [{"id": o, "description": d} for o, d in spec["options"]],
        "budget": None,
        "constraints": ["observe_only", "features_from_history_up_to_observed_at"],
        "provenance": {"builder": BUILDER, "repo": ctx["repo"], "source_sha": ctx["source_sha"],
                       "snapshot_sha256": ctx["snapshot_sha256"],
                       "snapshot_time": ctx["snapshot_time"]},
        "family": family,
        "observed_at": iso(t),
        "features": feats,
        "label": {"option_id": label, "target": ids.index(label), "resolved_at": resolved_at},
    }


def build_queries(snap, snapshot_sha256):
    ctx = {"repo": snap["repo"], "source_sha": snap["source_sha"],
           "snapshot_sha256": snapshot_sha256, "snapshot_time": snap["snapshot_time"]}
    end = ts(snap["snapshot_time"])
    prs = snap["pull_requests"]
    out = {f: [] for f in FAMILIES}
    censored = {f: 0 for f in FAMILIES}
    for p in prs:
        t = ts(p["created_at"])
        feats = pr_features(pr_view(prs, t), p["number"], t)
        key = f"pr{p['number']:04d}"
        ref = f"github:{snap['repo']}/pull/{p['number']}@opened"
        mission = f"v5-factory/pr/{p['number']}"
        for family, labeller in (("pr_outcome_24h", pr_outcome_label),
                                 ("pr_merge_latency", pr_latency_label)):
            label, resolved = labeller(p, t)
            if ts(resolved) > end:  # outcome not yet known at snapshot time
                censored[family] += 1
                continue
            out[family].append(make_query(family, key, t, ref, mission, dict(feats),
                                          label, resolved, ctx))
    pulses = snap["pulse_commits"]
    labelled_idx = [i for i, p in enumerate(pulses) if p["class"] != "other"]
    for a, b in zip(labelled_idx, labelled_idx[1:]):
        cur, nxt = pulses[a], pulses[b]
        t = ts(cur["committed_at"])
        feats = pulse_features(pulses[:a + 1], pr_view(prs, t), t)
        label = "advance" if nxt["class"] == "AVANCEMENT" else "saisine"
        out["pulse_next"].append(make_query(
            "pulse_next", f"c{cur['sha'][:12]}", t, f"git:{snap['repo']}/commit/{cur['sha']}",
            "v5-factory/workgraph-pulse", feats, label, nxt["committed_at"], ctx))
    censored["pulse_next"] += 1 if labelled_idx else 0  # last labelled pulse has no successor
    return out, censored


def temporal_split(rows):
    """Oldest 70 % train, next 15 % calibration, newest 15 % holdout, with a purge:
    a row whose label resolves at/after the first observation of the next split is
    dropped, so no split ever trains on an outcome that was not yet known."""
    rows = sorted(rows, key=lambda r: (r["observed_at"], r["question_id"]))
    n = len(rows)
    n_train = int(math.floor(n * SPLIT_FRACTIONS[0]))
    n_cal = int(math.floor(n * SPLIT_FRACTIONS[1]))
    parts = [rows[:n_train], rows[n_train:n_train + n_cal], rows[n_train + n_cal:]]
    purged = {"train": 0, "calibration": 0}
    for i, name in enumerate(("train", "calibration")):
        if not parts[i + 1]:
            continue
        boundary = parts[i + 1][0]["observed_at"]
        keep = [r for r in parts[i] if r["label"]["resolved_at"] < boundary]
        purged[name] = len(parts[i]) - len(keep)
        parts[i] = keep
    for name, part in zip(SPLITS, parts):
        for r in part:
            r["split"] = name
    return parts, purged


def serialise(rows):
    return "".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n"
                   for r in rows).encode("utf-8")


def build(snapshot_path=SNAPSHOT):
    raw = Path(snapshot_path).read_bytes()
    snap = json.loads(raw)
    queries, censored = build_queries(snap, sha256_bytes(raw))
    files, manifest_fam = {}, {}
    for family in FAMILIES:
        parts, purged = temporal_split(queries[family])
        rows = [r for part in parts for r in part]
        blob = serialise(rows)
        files[f"{family}.jsonl"] = blob
        ids = [o for o, _ in FAMILIES[family]["options"]]
        splits = {}
        for name, part in zip(SPLITS, parts):
            counts = {o: 0 for o in ids}
            for r in part:
                counts[r["label"]["option_id"]] += 1
            splits[name] = {"n": len(part), "label_counts": counts,
                            "observed_from": part[0]["observed_at"] if part else None,
                            "observed_to": part[-1]["observed_at"] if part else None}
        manifest_fam[family] = {"kind": FAMILIES[family]["kind"], "options": ids,
                                "file": f"{family}.jsonl", "sha256": sha256_bytes(blob),
                                "n": len(rows), "splits": splits, "purged": purged,
                                "censored_or_unlabelled": censored[family]}
    manifest = {
        "builder": BUILDER,
        "schema": SCHEMA,
        "snapshot": {"file": "raw_snapshot.json", "sha256": sha256_bytes(raw),
                     "snapshot_time": snap["snapshot_time"], "source_sha": snap["source_sha"],
                     "pull_requests": len(snap["pull_requests"]),
                     "pulse_commits": len(snap["pulse_commits"])},
        "split_rule": "per family, sorted by (observed_at, question_id): oldest 70% train, "
                      "next 15% calibration, newest 15% holdout; purge rows whose label "
                      "resolves at/after the first observed_at of the next split",
        "total_queries": sum(m["n"] for m in manifest_fam.values()),
        "families": manifest_fam,
    }
    return files, manifest


def main():
    files, manifest = build()
    for name, blob in files.items():
        (DATA / name).write_bytes(blob)
    (DATA / "manifest.json").write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n",
                                        encoding="utf-8")
    print(json.dumps({f: {s: v["n"] for s, v in m["splits"].items()}
                      for f, m in manifest["families"].items()}, sort_keys=True))


if __name__ == "__main__":
    main()
