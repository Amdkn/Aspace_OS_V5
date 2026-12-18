"""Read-only ADR 0012 / WorkGraph V6 receipt projection over AMF m0.sqlite3.

Never creates a competing ledger: m0.sqlite3 remains the single source of truth
for durable filesystem mutations, and gateway_usage.sqlite3 for tool telemetry.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DATA_DIR = Path.home() / ".aspace" / "dc" / "data"
M0_DB = DATA_DIR / "m0.sqlite3"
USAGE_DB = DATA_DIR / "gateway_usage.sqlite3"
ADR0012_SCHEMA = "aspace.adr0012.receipt.v1"


def project_m0_receipts(
    limit: int = 20,
    workgraph_ref: str = "workgraph:v6:amf:sovereign-dc",
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    path = db_path or M0_DB
    if not path.exists():
        return []
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=2.0)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT operation_id, fingerprint, capability, capability_version, "
            "action, state, policy_decision, policy_version, effect_digest, "
            "compensation_ref, claimed_at, started_at, finished_at "
            "FROM operations ORDER BY claimed_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    finally:
        con.close()

    projected: list[dict[str, Any]] = []
    for r in rows:
        projected.append({
            "schema": ADR0012_SCHEMA,
            "receipt_id": f"amf:m0:{r['operation_id']}",
            "operation_id": r["operation_id"],
            "fingerprint": r["fingerprint"],
            "capability": r["capability"],
            "capability_version": r["capability_version"],
            "action": r["action"],
            "state": r["state"],
            "policy": {
                "decision": r["policy_decision"],
                "version": r["policy_version"],
            },
            "effect_digest": r["effect_digest"],
            "compensation_ref": r["compensation_ref"],
            "timestamps": {
                "claimed_at": r["claimed_at"],
                "started_at": r["started_at"],
                "finished_at": r["finished_at"],
            },
            "provenance": {
                "source_ledger": "m0.sqlite3",
                "competing_ledger": False,
                "workgraph_ref": workgraph_ref,
                "projected_at": datetime.now(timezone.utc).isoformat(),
            },
        })
    return projected


def main() -> None:
    parser = argparse.ArgumentParser(description="Project AMF m0 receipts to ADR 0012 / WorkGraph V6 format")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--workgraph-ref", default="workgraph:v6:amf:sovereign-dc")
    args = parser.parse_args()
    print(json.dumps(project_m0_receipts(args.limit, args.workgraph_ref), indent=2))


if __name__ == "__main__":
    main()
