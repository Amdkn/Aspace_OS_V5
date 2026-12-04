"""Native, immutable Factory observations for AMADEUS research (schema v0.1).

    python factory_observation.py ARCHIVE.sqlite EXPECTED_SHA256

Pass a digest obtained from a trusted archive reference, not from the same
untrusted delivery. Output is historical, read-only, and has no dispatcher.
Only structural fields are read; no mandates, outputs, paths or real IDs are
returned. Ordinal references are scoped to one archive and must not be used
as a cross-snapshot or live identity.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sqlite3

SCHEMA = "aspace.factory-observation.v0.1"
MAX_ARCHIVE = 16 * 1024 * 1024

_QUERY = """
SELECT s.wid, s.step_key, s.seq, s.writer, s.attempts,
  CASE WHEN s.status LIKE 'waiting for writer lock:%' THEN 'waiting_writer_lock'
       WHEN s.status IN ('queued','running','completed','failed','cancelled') THEN s.status
       ELSE 'unknown' END,
  CASE WHEN w.status LIKE 'waiting for writer lock:%' THEN 'waiting_writer_lock'
       WHEN w.status IN ('queued','running','completed','failed','cancelled') THEN w.status
       ELSE 'unknown' END,
  w.wid IS NOT NULL, s.worktree IS NOT NULL AND s.worktree != '',
  l.worktree IS NOT NULL, h.wid, h.step_key, h.writer,
  COALESCE(h.worktree = l.worktree, 0),
  COALESCE(h.status = 'running', 0)
FROM durable_steps s
LEFT JOIN durable_workflows w ON w.wid = s.wid
LEFT JOIN writer_locks l ON l.worktree = s.worktree
LEFT JOIN durable_steps h ON h.wid = l.holder_wid AND h.step_key = l.holder_key
ORDER BY s.wid, s.seq, s.step_key
"""


def read_archive(path, expected_sha256):
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_ARCHIVE + 1)
    if len(raw) > MAX_ARCHIVE or not raw.startswith(b"SQLite format 3\x00"):
        raise ValueError("not a supported SQLite archive")
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected_sha256:
        raise ValueError("archive does not match expected content digest")
    db = sqlite3.connect(":memory:")
    try:
        db.deserialize(raw)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        physical = {r[0] for r in db.execute(
            "SELECT name FROM sqlite_schema WHERE type='table' AND sql NOT LIKE 'CREATE VIRTUAL%'")}
        if not {"durable_steps", "durable_workflows", "writer_locks"} <= physical:
            raise ValueError("Factory observation requires three physical runtime tables")
        rows = db.execute(_QUERY).fetchall()
        if len(rows) != db.execute("SELECT COUNT(*) FROM durable_steps").fetchone()[0]:
            raise ValueError("ambiguous step-to-lock linkage")
    finally:
        db.close()
    return project(rows, digest)


def project(rows, digest):
    aliases = {}
    for row in rows:
        wid, key = row[:2]
        if not wid or not key or (wid, key) in aliases:
            raise ValueError("invalid or ambiguous source step identity")
        aliases[(wid, key)] = f"step-{len(aliases) + 1:04d}"
    flows, records = {}, []
    for row in rows:
        (wid, key, seq, writer, attempts, step_status, workflow_status,
         has_workflow, has_target, has_lock, holder_wid, holder_key,
         holder_writer, same_target, holder_running) = row
        if not has_workflow or type(seq) is not int or seq < 0:
            raise ValueError("orphan step or invalid sequence")
        flow = flows.setdefault(wid, f"workflow-{len(flows) + 1:04d}")
        holder = aliases.get((holder_wid, holder_key))
        if writer == 0:
            relation = "not_applicable"
        elif writer != 1 or not has_target:
            relation = "unknown"
        elif not has_lock:
            relation = "no_record_at_capture"
        elif not holder or holder_writer != 1 or not same_target:
            relation, holder = "unresolved_holder", None
        else:
            relation = "held_by_step" if holder == aliases[(wid, key)] else "held_by_other_step"
        records.append({
            "step": aliases[(wid, key)], "workflow": flow, "sequence": seq,
            "reported": {"step_state": step_status, "workflow_state": workflow_status,
                         "writer_intent": {0: False, 1: True}.get(writer),
                         "attempts": attempts if type(attempts) is int and attempts >= 0 else None},
            "corroborated_in_archive": {
                "writer_lock_relation": relation,
                "holder_step": holder if relation in {"held_by_step", "held_by_other_step"} else None,
                "holder_reported_running": bool(holder_running) if relation in
                    {"held_by_step", "held_by_other_step"} else None,
            },
            "unknown": ["dependencies", "effective_permissions", "live_lease_state",
                        "execution_budget", "completion_proof",
                        "service_health", "service_versions"],
            "completion_verified": None,
        })
    return {"schema": SCHEMA, "source": {"kind": "factory_sqlite_archive", "sha256": digest},
            "records": records, "execution_authority": "none"}


def summarize(report):
    rows = report["records"]
    return {"schema": report["schema"], "source": report["source"],
            "workflows": len({r["workflow"] for r in rows}), "steps": len(rows),
            "corroborated_lock_relations": dict(Counter(
                r["corroborated_in_archive"]["writer_lock_relation"] for r in rows)),
            "verified_completions": sum(r["completion_verified"] is True for r in rows),
            "unverified_completion_state": sum(r["completion_verified"] is None for r in rows),
            "execution_authority": report["execution_authority"]}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    cli.add_argument("expected_sha256")
    cli.add_argument("--summary", action="store_true")
    args = cli.parse_args()
    report = read_archive(args.archive, args.expected_sha256)
    print(json.dumps(summarize(report) if args.summary else report, sort_keys=True))
