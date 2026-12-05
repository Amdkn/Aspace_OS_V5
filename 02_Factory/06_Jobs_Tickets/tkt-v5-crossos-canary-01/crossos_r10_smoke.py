"""Read-only bridge from the synthetic CrossOS result to r10-receive validate.

Runs only against scratch data. Never calls consign or opens the real ledger.
The caller supplies independently resolved full SHAs; this program does not
resolve Git objects or certify a real canary run.
"""
import argparse
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3
import subprocess
from tempfile import TemporaryDirectory

from crossos_canary_fixture import EXPECTED, KEY, digest, init, observe, run


def candidate(body, ack, sha):
    if not isinstance(body, str) or json.loads(body) != EXPECTED or ack != digest(body):
        raise ValueError("fixture artifact does not match the expected body and acknowledgement")
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("full lowercase Git SHA required")
    return {
        "schema": "aspace.r10-receipt.v1",
        "entry_id": "G-20260101-001",
        "mission_id": "FIXTURE-ONLY-V5-CROSSOS-R10",
        "issuer": "Synthetic fixture, not an agent attestation",
        "observed_at": "2026-01-01T00:00:00+00:00",
        "recorded_at": None,
        "sha": sha,
        "proof": ["fixture-only:artifact-sha256:" + digest(body)],
        "summary": "Synthetic readback for structural validation only; do not consign.",
    }


def check(validator, resolved_shas, sha):
    with closing(sqlite3.connect(":memory:")) as db:
        init(db)
        if run(db) != "VERIFIED":
            raise RuntimeError("fixture did not verify")
        body = observe(db, KEY)
        ack = db.execute("SELECT ack FROM claims WHERE id=?", (KEY,)).fetchone()[0]
        deposit = candidate(body, ack, sha)
    validator = Path(validator).resolve(strict=True)
    resolved_shas = Path(resolved_shas).resolve(strict=True)
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        deposit_path = tmp / "deposit.json"
        ledger = tmp / "ledger.json"
        deposit_path.write_text(json.dumps(deposit), encoding="utf-8")
        ledger.write_text('{"entry_ids":[],"mission_ids":[]}', encoding="utf-8")
        return subprocess.run(
            [str(validator), "validate", "--deposit", str(deposit_path),
             "--ledger", str(ledger), "--shas", str(resolved_shas)],
            capture_output=True, encoding="utf-8", timeout=10, check=False,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validator", required=True)
    parser.add_argument("--resolved-shas", required=True)
    parser.add_argument("--fixture-sha", required=True)
    args = parser.parse_args()
    result = check(args.validator, args.resolved_shas, args.fixture_sha)
    print(json.dumps({"mode": "OFFLINE_FIXTURE_VALIDATE_ONLY",
                      "validator_exit_code": result.returncode,
                      "validation_output": result.stdout.strip() or result.stderr.strip(),
                      "consigned": False, "real_canary": False}))
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
