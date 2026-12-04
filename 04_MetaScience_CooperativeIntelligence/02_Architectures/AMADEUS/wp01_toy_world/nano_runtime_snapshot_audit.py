"""Read-only transfer preflight on the archived V5 D-N052 Factory snapshot.

python nano_runtime_snapshot_audit.py PATH.sqlite

An archived SQLite state is not a live runtime. This adapter deliberately
abstains from neural inference if the observation contract cannot be formed.
The SQL diagnostic is separate and advisory; it cannot change a workflow.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sqlite3

SOURCE_COMMIT = "d07e0fda5ae799aac9d6abf67241ea3288614920"
SOURCE_BLOB = "f2209a8f74ea37b8d20429eae42b020c080ad9a2"
MAX_BYTES = 1024 * 1024

# Runtime status is not equivalent to a completed objective independently
# verified. Neither a writer lock nor an updated_at timestamp is a version
# comparison for a service. Never manufacture these signals to fit Nano.
REQUIRED_MISSING = (
    "task_dependency_graph", "task_verification_proof", "mission_action_budget",
    "mission_simulator_step", "service_health", "observed_and_current_service_versions",
    "compatible_action_target_schema",
)

LOCK_VIEW = """
SELECT s.writer,
       CASE
         WHEN s.status LIKE 'waiting for writer lock:%' THEN 'waiting_writer_lock'
         WHEN s.status IN ('running','queued') THEN s.status
         ELSE 'other'
       END,
       l.holder_wid IS NOT NULL,
       COALESCE(l.holder_wid = s.wid AND l.holder_key = s.step_key, 0),
       COALESCE(h.writer = 1 AND h.status = 'running' AND h.worktree = l.worktree, 0)
FROM durable_steps AS s
LEFT JOIN writer_locks AS l ON l.worktree = s.worktree
LEFT JOIN durable_steps AS h ON h.wid = l.holder_wid AND h.step_key = l.holder_key
"""


def disposition(writer, status, has_lock, is_holder, holder_record_consistent):
    if not writer:
        return "observer_not_subject_to_writer_lock"
    if is_holder:
        return "recorded_writer_holds_lock" if holder_record_consistent else "review_holder_record"
    if status == "waiting_writer_lock" and has_lock and holder_record_consistent:
        return "wait_for_recorded_writer"
    if status == "running":
        # 'Running' alone does not prove an actual write or policy breach.
        return "review_running_writer_without_matching_lock"
    if status == "waiting_writer_lock":
        return "review_wait_without_matching_holder"
    return "no_action_from_snapshot"


def audit(path):
    path = path.resolve(strict=True)
    with path.open("rb") as f:
        body = f.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES or not body.startswith(b"SQLite format 3\x00"):
        raise ValueError("unexpected snapshot format or size")
    git_header = f"blob {len(body)}\x00".encode()
    if hashlib.sha1(git_header + body, usedforsecurity=False).hexdigest() != SOURCE_BLOB:
        raise ValueError("snapshot is not the pinned V5 Factory runtime snapshot")

    # Deserialize the exact verified bytes, rather than reopen the path and
    # risk reading a different file. No external filename is ever writable.
    db = sqlite3.connect(":memory:")
    try:
        db.deserialize(body)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError("snapshot integrity check failed")
        if db.execute("PRAGMA query_only").fetchone() != (1,):
            raise AssertionError("snapshot was not opened read-only")
        counts = dict(
            (table, db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in ("durable_workflows", "durable_steps", "writer_locks")
        )
        rows = db.execute(LOCK_VIEW).fetchall()
    finally:
        db.close()
    if len(rows) != counts["durable_steps"]:
        raise ValueError("non-unique writer/step associations")

    return {"origin": {"commit": SOURCE_COMMIT, "blob": SOURCE_BLOB,
                       "path": "evidence/D-N052/r4/night/factory-night-snapshot.sqlite",
                       "sha256": hashlib.sha256(body).hexdigest(),
                       "scope": "archived_factory_runtime_state"},
            "snapshot_counts": counts,
            "read_only_sql_diagnostics": dict(Counter(disposition(*r) for r in rows)),
            "neural_transfer": {"status": "abstained", "reason": "incompatible_observation_contract",
                                "missing": REQUIRED_MISSING, "forward_calls": 0},
            "effects": {"dispatches": 0, "writes": 0}}


def verify(path):
    report = audit(path)
    expected = {"observer_not_subject_to_writer_lock": 6, "recorded_writer_holds_lock": 1,
                "review_running_writer_without_matching_lock": 1, "wait_for_recorded_writer": 1}
    if report["read_only_sql_diagnostics"] != expected:
        raise AssertionError("runtime replay differs from the pinned aggregate")
    assert disposition(1, "waiting_writer_lock", 1, 0, 0) == "review_wait_without_matching_holder"
    assert disposition(1, "running", 0, 0, 0) == "review_running_writer_without_matching_lock"
    assert disposition(0, "running", 1, 0, 1) == "observer_not_subject_to_writer_lock"
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("snapshot", type=Path)
    args = cli.parse_args()
    print(json.dumps(verify(args.snapshot), ensure_ascii=False, sort_keys=True))
