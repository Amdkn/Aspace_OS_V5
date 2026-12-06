"""AMADEUS WP-A2 -- deterministic, offline DecisionQuery -> Nano tensor adapter.

Each DecisionQuery becomes a small SET of option tokens (Nano's unit of
computation is a token set with a validity mask, like the Toy World task slots):

    token j = [ query context features | family one-hot | option one-hot ]

for every option j of the query, padded to MAX_OPTIONS with mask=False.
The query context block is identical for every token; the option one-hot
(global option vocabulary, one slot per (family, option_id)) is what lets
the per-token score differ.

Query context features (versioned in data/feature_spec.json):
  numeric      signed log1p(|v|) then z-score; mean/std computed per family on
               the TRAIN split only (std==0 -> 1). Columns are shared by feature
               name across families; a feature absent from a family is 0.
  hour_utc     sin/cos of the hour (fixed transform, no statistics)
  categorical  one-hot over the levels seen in TRAIN (union over families);
               unseen level -> all zeros. weekday is categorical.

Reads only query["family"], query["features"], query["options"]. Never reads
label, split, resolved_at or any post-observation field. Stdlib + NumPy.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")  # bounded, reproducible CPU use
os.environ.setdefault("OMP_NUM_THREADS", "1")

import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
WPA_DATA = HERE.parent / "wp_a_factory_world" / "data"
DATA = HERE / "data"
SPEC_PATH = DATA / "feature_spec.json"
FAMILIES = ("pr_outcome_24h", "pr_merge_latency", "pulse_next")
SPLITS = ("train", "calibration", "holdout")
SPEC_VERSION = "amadeus.wp_a2.feature_spec.v1"
MAX_OPTIONS = 4
CYCLIC = {"hour_utc": 24.0}
CATEGORICAL = {"weekday"}  # plus every string-valued feature


def load_family(family, data_dir=WPA_DATA):
    rows = [json.loads(x) for x in (Path(data_dir) / f"{family}.jsonl").read_text("utf-8").splitlines()]
    return {s: [r for r in rows if r["split"] == s] for s in SPLITS}


def load_all(data_dir=WPA_DATA):
    return {f: load_family(f, data_dir) for f in FAMILIES}


def _signed_log(v):
    return math.copysign(math.log1p(abs(v)), v)


def _is_cat(name, value):
    return name in CATEGORICAL or isinstance(value, str)


def build_spec(train_by_family, manifest_sha=None):
    """Feature spec from TRAIN rows only. `train_by_family`: {family: [query, ...]}."""
    numeric, categorical = set(), {}
    stats, options = {}, {}
    for family in FAMILIES:
        rows = train_by_family[family]
        if not rows:
            raise ValueError(f"empty train split for {family}")
        names = sorted(rows[0]["features"])
        fam_num = [k for k in names if k not in CYCLIC and not _is_cat(k, rows[0]["features"][k])]
        for k in names:
            if k in CYCLIC or k in fam_num:
                continue
            categorical.setdefault(k, set()).update(str(r["features"][k]) for r in rows)
        numeric.update(fam_num)
        fam_stats = {}
        for k in fam_num:
            col = [_signed_log(float(r["features"][k])) for r in rows]
            mean = sum(col) / len(col)
            std = math.sqrt(sum((x - mean) ** 2 for x in col) / len(col)) or 1.0
            fam_stats[k] = {"mean": round(mean, 12), "std": round(std, 12)}
        stats[family] = fam_stats
        options[family] = [o["id"] for o in rows[0]["options"]]
    option_vocab = [f"{f}:{o}" for f in FAMILIES for o in options[f]]
    columns = (sorted(numeric) + [f"{k}_{t}" for k in sorted(CYCLIC) for t in ("sin", "cos")]
               + [f"{k}={lv}" for k in sorted(categorical) for lv in sorted(categorical[k])])
    train_ids = sorted(r["question_id"] for f in FAMILIES for r in train_by_family[f])
    return {
        "version": SPEC_VERSION,
        "families": list(FAMILIES),
        "max_options": MAX_OPTIONS,
        "numeric": sorted(numeric),
        "numeric_transform": "signed log1p then z-score with per-family TRAIN mean/std",
        "cyclic": CYCLIC,
        "categorical": {k: sorted(v) for k, v in sorted(categorical.items())},
        "normalization": stats,
        "options": options,
        "option_vocab": option_vocab,
        "context_columns": columns,
        "token_dim": len(columns) + len(FAMILIES) + len(option_vocab),
        "fitted_on": {"split": "train", "n": len(train_ids),
                      "question_ids_sha256": hashlib.sha256("\n".join(train_ids).encode()).hexdigest(),
                      "source_manifest_sha256": manifest_sha},
    }


def spec_from_data(data):
    manifest = json.loads((WPA_DATA / "manifest.json").read_text("utf-8"))
    shas = {f: manifest["families"][f]["sha256"] for f in FAMILIES}
    return build_spec({f: data[f]["train"] for f in FAMILIES}, shas)


def encode_query(spec, query):
    """-> (tokens float32 [MAX_OPTIONS, token_dim], mask bool [MAX_OPTIONS])."""
    family = query["family"]
    if family not in spec["families"]:
        raise ValueError(f"unknown family {family}")
    ids = [o["id"] for o in query["options"]]
    if ids != spec["options"][family]:
        raise ValueError(f"option IDs {ids} differ from spec for {family}")
    feats = query["features"]
    stats = spec["normalization"][family]
    ctx = []
    for k in spec["numeric"]:
        if k in stats and k in feats:
            ctx.append((_signed_log(float(feats[k])) - stats[k]["mean"]) / stats[k]["std"])
        else:
            ctx.append(0.0)
    for k, period in sorted(spec["cyclic"].items()):
        angle = 2 * math.pi * float(feats[k]) / period if k in feats else None
        ctx.extend((math.sin(angle), math.cos(angle)) if angle is not None else (0.0, 0.0))
    for k, levels in spec["categorical"].items():
        value = str(feats[k]) if k in feats else None
        ctx.extend(1.0 if value == lv else 0.0 for lv in levels)
    fam = [1.0 if f == family else 0.0 for f in spec["families"]]
    vocab = spec["option_vocab"]
    tokens = np.zeros((spec["max_options"], spec["token_dim"]), dtype=np.float32)
    mask = np.zeros(spec["max_options"], dtype=bool)
    base = ctx + fam
    for j, oid in enumerate(ids):
        onehot = [0.0] * len(vocab)
        onehot[vocab.index(f"{family}:{oid}")] = 1.0
        tokens[j] = base + onehot
        mask[j] = True
    return tokens, mask


def encode_rows(spec, rows):
    """-> X [n, MAX_OPTIONS, D], mask [n, MAX_OPTIONS], family index [n]."""
    enc = [encode_query(spec, r) for r in rows]
    fam = np.asarray([spec["families"].index(r["family"]) for r in rows], dtype=np.int64)
    return np.stack([e[0] for e in enc]), np.stack([e[1] for e in enc]), fam


def targets(rows):
    return np.asarray([r["label"]["target"] for r in rows], dtype=np.int64)


def write_spec(spec, path=SPEC_PATH):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(spec, indent=1, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    s = spec_from_data(load_all())
    write_spec(s)
    print(json.dumps({"version": s["version"], "token_dim": s["token_dim"],
                      "context_columns": len(s["context_columns"]),
                      "option_vocab": len(s["option_vocab"])}))
