#!/usr/bin/env python3
"""AMADEUS WP-B -- walk-forward evaluation of the Oracle A0 suggestions.

For every labelled week t (after the first), predict.predict_week() is called
with the labels of weeks < t only (it drops anything >= t itself), then scored
against A0's real answer at t. Per question and per model (persistence,
frequency, nano_2x32 when trained, champion): accuracy / Brier / NLL / ECE
(10 fixed bins, Python mirror of system_one/decision_eval.mjs via WP-A
baselines.evaluate, cross-checked through node), plus the champion's
selective control: coverage, selective risk, mean cost (1 error / 0.25 A0).

With 0 real weeks (the state until the first uplink, 2026-12-13) it reports
"no_real_weeks" and exits 0. `--synthetic` runs on the SYNTHETIC test fixture
(tests/synthetic_fixture.py) and says so in every output; synthetic results
are never written under data/.
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

import import_oracle as IO
import predict as P

HERE = Path(__file__).resolve().parent
WPA = HERE.parent / "wp_a_factory_world"
if str(WPA) not in sys.path:
    sys.path.append(str(WPA))
import baselines as B  # noqa: E402  (WP-A stdlib mirror of decision_eval.mjs)

DECISION_EVAL = HERE.parent / "system_one" / "decision_eval.mjs"
RESULTS = P.DATA / "b_results.json"
RESULTS_SCHEMA = "amadeus.wp_b.results.v1"
MODELS = ("persistence", "frequency", "nano_2x32", "champion")


def walk_forward(schema, labels, ctx_of, min_weeks=P.MIN_WEEKS):
    weeks_map = P.by_week(labels)
    weeks = sorted(weeks_map)
    rows = []  # one per (week, question, model)
    for t in weeks:
        start = P.local_week_start(t)
        prior = [r for r in labels if r["week"] < start]
        if not prior:
            continue
        sug = P.predict_week(schema, prior, t, ctx_of, min_weeks=min_weeks)
        for e in sug["estimates"]:
            if e["code"] not in weeks_map[t]:
                continue
            target = weeks_map[t][e["code"]]
            for m, p in {**e["models"], "champion": [d["p"] for d in e["distribution"]]}.items():
                rows.append({"week": t, "code": e["code"], "model": m, "probabilities": p, "target": target,
                             "abstain": e["abstain"] if m == "champion" else None,
                             "champion": e["champion"], "status": sug["status"]})
    return rows


def selective(rows):
    n = len(rows)
    acc = [r for r in rows if not r["abstain"]]
    errors = sum(1 for r in acc if r["probabilities"].index(max(r["probabilities"])) != r["target"])
    return {"n": n, "accepted": len(acc), "coverage": round(len(acc) / n, P.ROUND),
            "selective_risk": round(errors / len(acc), P.ROUND) if acc else None,
            "mean_cost": round((P.ERROR_COST * errors + P.ABSTAIN_COST * (n - len(acc))) / n, P.ROUND)}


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
    for key, rs in row_sets.items():
        py = B.evaluate(rs)
        for m in ("accuracy", "brier", "nll", "ece", "coverage"):
            worst = max(worst, abs(py[m] - js[key][m]))
        if [g["n"] for g in py["bins"]] != [g["n"] for g in js[key]["bins"]]:
            return {"status": "FAIL", "reason": f"bin counts differ for {key}"}
    return {"status": "PASS" if worst < 1e-9 else "FAIL", "max_abs_diff": worst, "row_sets": len(row_sets)}


def summarise(schema, rows, synthetic, min_weeks, check=True):
    per_q, row_sets = {}, {}
    for q in schema["questions"]:
        code = q["code"]
        out = {"question_id": q["question_id"], "kind": q["kind"], "models": {}}
        for m in MODELS:
            rs = [r for r in rows if r["code"] == code and r["model"] == m]
            if not rs:
                continue
            pr = [{"probabilities": r["probabilities"], "target": r["target"]} for r in rs]
            ev = B.rounded(B.evaluate(pr))
            out["models"][m] = {"n": ev["n"], "accuracy": ev["accuracy"], "brier": ev["brier"], "nll": ev["nll"],
                                "ece": ev["ece"], "ece_bin_counts": [g["n"] for g in ev["bins"]]}
            row_sets[f"{code}.{m}"] = pr
            if m == "champion":
                out["selective"] = selective(rs)
                out["champion_counts"] = {c: sum(1 for r in rs if r["champion"] == c) for c in P.MODEL_ORDER}
        per_q[code] = out
    weeks = sorted({r["week"] for r in rows})
    week_starts = sorted({P.local_week_start(t) for t in weeks})
    return {"schema": RESULTS_SCHEMA, "synthetic": synthetic,
            "data_note": ("SYNTHETIC test fixture only -- says nothing about A0" if synthetic
                          else "real Oracle A0 labels"),
            "protocol": {"walk_forward": "prior completed New York weeks only; predict each session in held-out week", "min_weeks": min_weeks,
                         "calibration": "last max(2, n//4) history weeks", "abstention":
                         "WP-A2 frozen rule, cost 1 error / 0.25 A0 referral",
                         "metrics": "mirror of system_one/decision_eval.mjs, ECE 10 fixed bins"},
            "n_eval_weeks": len(week_starts), "eval_weeks": [weeks[0], weeks[-1]] if weeks else None,
            "n_eval_sessions": len(weeks),
            "n_weeks_with_nano": len({P.local_week_start(r["week"]) for r in rows if r["model"] == "nano_2x32"}),
            "questions": per_q,
            "decision_eval_crosscheck": crosscheck(row_sets) if (check and row_sets) else {"status": "SKIPPED"},
            "promotion": "none (G2 + enough weeks + A0 order required)"}


def synthetic_labels(n_weeks):
    sys.path.insert(0, str(HERE / "tests"))
    try:
        import synthetic_fixture as S
    finally:
        sys.path.pop(0)
    doc, contexts = S.generate(n_weeks=n_weeks)
    schema = IO.load_schema()
    records, _ = IO.read_mcp_json(json.dumps(doc), schema)
    labels, _ = IO.build_labels(records, schema, as_of=IO.parse_week("2099-12-31"),
                                source={"format": "json", "synthetic": True})
    return labels, contexts


def main(argv=None):
    ap = argparse.ArgumentParser(description="WP-B walk-forward evaluation")
    ap.add_argument("--labels", default=str(IO.DEFAULT_OUT))
    ap.add_argument("--synthetic", action="store_true", help="use the SYNTHETIC test fixture")
    ap.add_argument("--synthetic-weeks", type=int, default=20)
    ap.add_argument("--min-weeks", type=int, default=P.MIN_WEEKS)
    ap.add_argument("--no-git", action="store_true")
    ap.add_argument("--out", default=None, help="results JSON (default data/b_results.json for real labels)")
    args = ap.parse_args(argv)
    schema = IO.load_schema()
    if args.synthetic:
        labels, contexts = synthetic_labels(args.synthetic_weeks)
        provider = P.ContextProvider(contexts, use_git=False)
    else:
        labels = [r for r in IO.load_labels(args.labels) if not r.get("synthetic")]
        provider = P.ContextProvider(P.load_context_log(), use_git=not args.no_git)
        real_weeks = len({P.local_week_start(r["week"]) for r in labels})
        if real_weeks < 2:
            print(json.dumps({"status": "no_real_weeks", "real_weeks": real_weeks,
                              "message": "0 ou 1 semaine réelle : rien à évaluer. "
                                         "Lancer --synthetic pour vérifier la tuyauterie."}, ensure_ascii=False))
            return 0
    res = summarise(schema, walk_forward(schema, labels, provider, args.min_weeks),
                    args.synthetic, args.min_weeks)
    out = Path(args.out) if args.out else (None if args.synthetic else RESULTS)
    if out is not None:
        if args.synthetic and out.resolve().parent == P.DATA.resolve():
            print("refused: synthetic results may not be written under data/", file=sys.stderr)
            return 2
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    brief = {c: {"champion_brier": v["models"].get("champion", {}).get("brier"),
                 "frequency_brier": v["models"].get("frequency", {}).get("brier"),
                 "coverage": v.get("selective", {}).get("coverage")} for c, v in res["questions"].items()}
    print(json.dumps({"synthetic": res["synthetic"], "data_note": res["data_note"],
                      "n_eval_weeks": res["n_eval_weeks"], "n_weeks_with_nano": res["n_weeks_with_nano"],
                      "crosscheck": res["decision_eval_crosscheck"]["status"], "questions": brief},
                     ensure_ascii=False, indent=1))
    return 0 if res["decision_eval_crosscheck"]["status"] in ("PASS", "SKIPPED") else 1


if __name__ == "__main__":
    sys.exit(main())
