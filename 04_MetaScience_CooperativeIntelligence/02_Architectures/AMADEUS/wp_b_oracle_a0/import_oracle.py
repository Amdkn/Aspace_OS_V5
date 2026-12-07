#!/usr/bin/env python3
"""AMADEUS WP-B -- offline importer of the Oracle A0 weekly answers.

Input: an export of Airtable table tblBp6UzI6FxstkvS ("Oracle A0"), either
  * JSON as returned by the Airtable MCP `list_records_for_table`:
      {"records": [{"id": "rec...", "createdTime": "...",            # optional
                    "cellValuesByFieldId": {"fld...": value, ...}}]}
    single-select values are {"id": "sel...", "name": "...", "color": "..."}
    objects (a plain string name is also accepted); rating is a number; or
  * CSV export with the Airtable field names as header (Semaine, Q01 ..., Note libre).

Output: an explicitly selected file outside Git, one labelled record per (week, question):
  {"schema", "schema_version", "week", "question_id", "code", "kind",
   "label": {"option_id", "target"}, "provenance": {...}, "synthetic"}

Rules (any refusal = exit 2, nothing written):
  * unknown choice / unknown choice id / rating outside 1..5      -> refused
  * week not ISO YYYY-MM-DD, or week > --as-of (default: today UTC) -> refused
  * duplicate weeks -> KEEP the record with the latest createdTime; if createdTime
    is absent or equal, keep the one appearing LAST in the export. Reported.
  * "Note libre" (fldRcrHnGBcv0mOWb) is dropped before validation: never a
    feature, never a label, never written, never echoed in the report.
  * Health questions Q02/Q03 are skipped before validation unless --include-health.
    Invalid health values are never copied to diagnostics.
  * Empty answers are skipped (reported per question), not imputed.
Stdlib only. Deterministic: output sorted by (week, question code).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[3]
SCHEMA_PATH = HERE / "schema.json"
DEFAULT_OUT = HERE / "data" / "oracle_labels.jsonl"
LABEL_SCHEMA = "amadeus.wp_b.oracle_label.v1"


class ImportRefused(ValueError):
    """Raised when the export violates the schema; carries all problems."""

    def __init__(self, problems):
        super().__init__("; ".join(problems))
        self.problems = problems


def load_schema(path=SCHEMA_PATH):
    schema = json.loads(Path(path).read_text("utf-8"))
    for q in schema["questions"]:
        ids = [o["id"] for o in q["options"]]
        if len(ids) != len(set(ids)) or [o["rank"] for o in q["options"]] != list(range(len(ids))):
            raise ValueError(f"bad schema options for {q['code']}")
    return schema


def parse_week(value):
    if not isinstance(value, str):
        raise ValueError("week is not a string")
    try:
        day = dt.date.fromisoformat(value.strip())
    except ValueError:
        raise ValueError("week not ISO YYYY-MM-DD") from None
    if day.isoformat() != value.strip():
        raise ValueError("week not ISO YYYY-MM-DD")
    return day


# ------------------------------------------------------------- readers ----
def _strip_private(cells, schema):
    """Drop excluded (free text) fields by id AND by name, before anything else."""
    banned = {f["field_id"] for f in schema["excluded_fields"]} | {f["name"] for f in schema["excluded_fields"]}
    return {k: v for k, v in cells.items() if k not in banned}


def read_mcp_json(text, schema):
    doc = json.loads(text)
    records = doc["records"] if isinstance(doc, dict) else doc
    synthetic = bool(isinstance(doc, dict) and doc.get("synthetic"))
    by_id = {q["field_id"]: q for q in schema["questions"]}
    week_id = schema["source"]["week_field"]["field_id"]
    out = []
    for pos, rec in enumerate(records):
        cells = _strip_private(rec.get("cellValuesByFieldId") or rec.get("fields") or {}, schema)
        # also accept name-keyed "fields" (Airtable REST shape)
        name_to_id = {q["field_name"]: q["field_id"] for q in schema["questions"]}
        name_to_id[schema["source"]["week_field"]["name"]] = week_id
        cells = {name_to_id.get(k, k): v for k, v in cells.items()}
        out.append({"record_id": rec.get("id") or f"json:row{pos}", "created": rec.get("createdTime"),
                    "position": pos, "week_raw": cells.get(week_id),
                    "answers": {fid: cells.get(fid) for fid in by_id}})
    return out, synthetic


def read_csv(text, schema):
    rows = list(csv.DictReader(text.splitlines()))
    week_name = schema["source"]["week_field"]["name"]
    out = []
    for pos, row in enumerate(rows):
        row = _strip_private(row, schema)
        out.append({"record_id": row.get("Record ID") or f"csv:row{pos + 1}", "created": row.get("Created") or None,
                    "position": pos, "week_raw": row.get(week_name),
                    "answers": {q["field_id"]: row.get(q["field_name"]) for q in schema["questions"]}})
    synthetic = "SYNTHETIC" in (rows[0].get("Record ID", "") if rows else "")
    return out, synthetic


def read_export(path, schema):
    raw = Path(path).read_bytes()
    text = raw.decode("utf-8-sig")
    fmt = "json" if text.lstrip().startswith(("{", "[")) else "csv"
    records, synthetic = (read_mcp_json if fmt == "json" else read_csv)(text, schema)
    return records, {"format": fmt, "sha256": hashlib.sha256(raw).hexdigest(),
                     "synthetic": synthetic or any("SYNTH" in r["record_id"] for r in records)}


# ---------------------------------------------------------- validation ----
def resolve_option(question, value):
    """Map an Airtable cell to a schema option, or None if empty. Raises on unknown."""
    if value is None or value == "" or value == []:
        return None
    if question["field_type"] == "rating":
        if isinstance(value, str):
            value = value.strip()
            if not value.isdecimal():
                raise ValueError(f"{question['code']}: rating not an integer")
            try:
                value = int(value)
            except ValueError:
                raise ValueError(f"{question['code']}: rating not an integer") from None
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or (isinstance(value, float) and not value.is_integer())):
            raise ValueError(f"{question['code']}: rating not an integer")
        name = str(int(value))
        choice_id = None
    elif isinstance(value, dict):
        name, choice_id = value.get("name"), value.get("id")
    elif isinstance(value, str):
        name, choice_id = value.strip(), None
    else:
        raise ValueError(f"{question['code']}: unsupported value type {type(value).__name__}")
    for opt in question["options"]:
        if opt["airtable_name"] == name:
            if choice_id and opt["airtable_choice_id"] and choice_id != opt["airtable_choice_id"]:
                raise ValueError(f"{question['code']}: choice id does not match its option")
            return opt
    raise ValueError(f"{question['code']}: unknown choice")


def build_labels(records, schema, *, as_of, include_health=False, source=None):
    source = source or {}
    problems, weekly = [], {}
    for position, rec in enumerate(records, start=1):
        location = f"row {position}"
        try:
            week = parse_week(rec["week_raw"])
        except ValueError as exc:
            problems.append(f"{location}: {exc}")
            continue
        if week > as_of:
            problems.append(f"{location}: future week exceeds as_of")
            continue
        resolved = {}
        for q in schema["questions"]:
            if q["health"] and not include_health:
                continue
            try:
                resolved[q["code"]] = resolve_option(q, rec["answers"].get(q["field_id"]))
            except ValueError as exc:
                reason = f"{q['code']}: invalid health answer" if q["health"] else str(exc)
                problems.append(f"{location}: {reason}")
        weekly.setdefault(week.isoformat(), []).append((rec, resolved))
    if problems:
        raise ImportRefused(problems)

    duplicates, labels, missing = [], [], {}
    for week in sorted(weekly):
        cands = weekly[week]
        # explicit rule: latest createdTime wins; absent/equal -> last in export wins
        keep = max(cands, key=lambda c: (c[0]["created"] or "", c[0]["position"]))
        if len(cands) > 1:
            duplicates.append({"week": week, "kept": keep[0]["record_id"],
                               "dropped": [c[0]["record_id"] for c in cands if c is not keep],
                               "rule": "latest createdTime, else last in export"})
        rec, resolved = keep
        for q in schema["questions"]:
            if q["health"] and not include_health:
                continue
            opt = resolved[q["code"]]
            if opt is None:
                missing.setdefault(q["code"], []).append(week)
                continue
            labels.append({
                "schema": LABEL_SCHEMA, "schema_version": schema["schema"], "week": week,
                "question_id": q["question_id"], "code": q["code"], "kind": q["kind"],
                "label": {"option_id": opt["id"], "target": opt["rank"]},
                "provenance": {"source": "airtable", "base_id": schema["source"]["base_id"],
                               "table_id": schema["source"]["table_id"], "record_id": rec["record_id"],
                               "field_id": q["field_id"], "export_format": source.get("format"),
                               "export_sha256": source.get("sha256")},
                "synthetic": bool(source.get("synthetic"))})
    report = {"weeks": len(weekly), "labels": len(labels), "duplicates": duplicates,
              "missing_answers": missing, "health_included": include_health,
              "free_text_dropped": True, "synthetic": bool(source.get("synthetic"))}
    return labels, report


def dumps_jsonl(rows):
    return "".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in rows)


def load_labels(path=DEFAULT_OUT):
    p = Path(path)
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text("utf-8").splitlines() if x.strip()]


def explicit_private_destination(source, requested):
    """Avoid accidental checkout publication or replacing the source export."""
    if not requested:
        raise ValueError("pass --out with an explicit destination outside Git")
    out = Path(requested).resolve()
    if out == Path(source).resolve():
        raise ValueError("label output cannot overwrite the source export")
    markers = (parent / ".git" for parent in out.parents)
    if (out.is_relative_to(REPO_ROOT.resolve())
            or any(marker.is_file() or (marker / "HEAD").is_file() for marker in markers)):
        raise ValueError("Oracle labels must be written outside Git")
    return out


def write_private_labels(out, labels):
    out.parent.mkdir(parents=True, exist_ok=True)
    scratch = None
    try:
        # NamedTemporaryFile creates a private file before any label is written.
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=out.parent,
                                         prefix=".oracle-labels-", delete=False) as stream:
            scratch = Path(stream.name)
            stream.write(dumps_jsonl(labels))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(scratch, out)
    finally:
        if scratch is not None:
            scratch.unlink(missing_ok=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--input", required=True, help="MCP JSON or CSV export of table Oracle A0")
    ap.add_argument("--out", help="explicit path outside Git for private labels")
    ap.add_argument("--as-of", default=None, help="YYYY-MM-DD; weeks after it are refused (default: today UTC)")
    ap.add_argument("--include-health", action="store_true",
                    help="also write Q02/Q03 (personal health data; owner decision)")
    ap.add_argument("--exclude-health", action="store_true", help="default; kept for explicitness")
    args = ap.parse_args(argv)
    if args.include_health and args.exclude_health:
        ap.error("--include-health and --exclude-health are exclusive")
    try:
        out = explicit_private_destination(args.input, args.out)
    except ValueError as exc:
        print(json.dumps({"status": "REFUSED", "problems": [str(exc)]}))
        return 2
    as_of = parse_week(args.as_of) if args.as_of else dt.datetime.now(dt.timezone.utc).date()
    schema = load_schema()
    try:
        records, source = read_export(args.input, schema)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, csv.Error):
        print(json.dumps({"status": "REFUSED", "problems": ["unreadable or malformed export"]}))
        return 2
    try:
        labels, report = build_labels(records, schema, as_of=as_of,
                                      include_health=args.include_health, source=source)
    except ImportRefused as exc:
        print(json.dumps({"status": "REFUSED", "problems": exc.problems}, ensure_ascii=False, indent=1))
        return 2
    try:
        write_private_labels(out, labels)
    except OSError:
        print(json.dumps({"status": "REFUSED", "problems": ["could not save the private labels"]}))
        return 2
    print(json.dumps({"status": "OK", "out": str(out), **report}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
