"""SYNTHETIC Oracle A0 exports -- FOR TESTS ONLY. NOT REAL ANSWERS FROM A0.

Every generated record id starts with "recSYNTH", the JSON export carries
"synthetic": true, and the free-text field holds a canary string that must
never reach any output. The weekly dynamics are invented (sticky domain and
project, energy loosely tied to synthetic git activity) only so that the
pipeline has something non-trivial to learn in tests.
"""
from __future__ import annotations

import datetime as dt
import json
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCHEMA = json.loads((HERE.parent / "schema.json").read_text("utf-8"))
CANARY = "SYNTHETIC-PRIVATE-CANARY-do-not-leak"
FIRST_SUNDAY = dt.date(2025, 1, 5)


def _q(code):
    return next(q for q in SCHEMA["questions"] if q["code"] == code)


def generate(n_weeks=20, seed=7, start=FIRST_SUNDAY):
    """Return (mcp_json_dict, context_entries) for n_weeks synthetic Sundays."""
    rng = random.Random(seed)
    records, contexts = [], {}
    state = {"Q01": 0, "Q05": 0}
    for i in range(n_weeks):
        week = (start + dt.timedelta(days=7 * i)).isoformat()
        commits = rng.randint(0, 60)
        contexts[week] = {"git_commits": commits, "git_merges": commits // 4,
                          "shadow_estimates": None, "shadow_resolved": None, "shadow_abstained": None}
        cells = {SCHEMA["source"]["week_field"]["field_id"]: week}
        for code in ("Q01", "Q05"):
            if rng.random() > 0.8:
                state[code] = rng.randrange(len(_q(code)["options"]))
        for q in SCHEMA["questions"]:
            code = q["code"]
            if code in state:
                k = state[code]
            elif code == "Q04":
                k = min(4, commits // 15)
            elif code == "Q10":
                k = 0 if rng.random() < 0.7 else 1
            else:
                k = rng.randrange(len(q["options"]))
            opt = q["options"][k]
            cells[q["field_id"]] = (k + 1 if q["field_type"] == "rating" else
                                    {"id": opt["airtable_choice_id"], "name": opt["airtable_name"],
                                     "color": "grayLight2"})
        cells[SCHEMA["excluded_fields"][0]["field_id"]] = f"{CANARY} week {week}"
        records.append({"id": f"recSYNTH{i:09d}", "createdTime": f"{week}T22:00:00.000Z",
                        "cellValuesByFieldId": cells})
    return {"synthetic": True, "records": records}, contexts


def to_csv(doc):
    """Same records as an Airtable-style CSV export (field names as header)."""
    import csv
    import io
    names = ([SCHEMA["source"]["week_field"]["name"]] + [q["field_name"] for q in SCHEMA["questions"]]
             + [SCHEMA["excluded_fields"][0]["name"], "Record ID"])
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(names)
    for r in doc["records"]:
        c = r["cellValuesByFieldId"]
        row = [c[SCHEMA["source"]["week_field"]["field_id"]]]
        for q in SCHEMA["questions"]:
            v = c.get(q["field_id"])
            row.append(v["name"] if isinstance(v, dict) else ("" if v is None else str(v)))
        row += [c.get(SCHEMA["excluded_fields"][0]["field_id"], ""), r["id"]]
        w.writerow(row)
    return buf.getvalue()


if __name__ == "__main__":  # regenerate the small committed fixtures
    doc, _ = generate(n_weeks=3)
    (HERE / "fixtures").mkdir(exist_ok=True)
    (HERE / "fixtures" / "synthetic_mcp_export.json").write_text(
        json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (HERE / "fixtures" / "synthetic_export.csv").write_text(to_csv(doc), encoding="utf-8")
