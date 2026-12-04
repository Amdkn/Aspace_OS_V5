"""Local-only WP05-S1D canary for mutual exclusion and interrupted turns.

Consumes PREVIEW_ONLY output from the real compiler. Synthetic receipts;
no connector, dispatch API, or live heartbeat integration. Test only:
python dot_order_reservation_canary.py
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
from threading import Barrier

SCHEMA = """
CREATE TABLE orders(
  request_id TEXT PRIMARY KEY,
  mission_id TEXT NOT NULL,
  conversation TEXT NOT NULL,
  version TEXT NOT NULL,
  step_id TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('PREPARED', 'UNCERTAIN', 'VERIFIED')),
  UNIQUE(mission_id, version, step_id)
);
CREATE UNIQUE INDEX one_active_mission ON orders(mission_id) WHERE state != 'VERIFIED';
CREATE UNIQUE INDEX one_active_conversation ON orders(conversation) WHERE state != 'VERIFIED';
"""


def compiled_pair():
    script = """
    import {compileOrder} from './dot_order_preview.mjs';
    const s = {missionId:'AMD-CANARY', version:'v1', receiptSha:'a'.repeat(64),
      nextStepId:'first', phase:'READY', allowedVerbs:['VERIFY','CONTINUE'],
      remainingTurns:1, receiptVerified:true, mandateActive:true, inFlight:false,
      humanRequired:false};
    const plans = ['VERIFY','CONTINUE'].map(verb=>compileOrder(s,{verb,version:s.version}));
    const next = compileOrder({...s,version:'v2',nextStepId:'second'},
      {verb:'CONTINUE',version:'v2'});
    console.log(JSON.stringify([...plans,next]));
    """
    out = subprocess.check_output(["node", "--input-type=module", "-e", script],
                                  cwd=Path(__file__).resolve().parent, text=True)
    return json.loads(out)


def reserve(path, conversation, preview):
    if preview.get("status") != "PREVIEW_ONLY":
        return False
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("""
            SELECT 1 FROM orders WHERE request_id=?
            OR (mission_id=? AND version=? AND step_id=?)
            OR (state!='VERIFIED' AND (mission_id=? OR conversation=?))
            """, (preview["requestId"], preview["missionId"], preview["expectedVersion"],
                    preview["stepId"], preview["missionId"], conversation)).fetchone():
            return False
        db.execute("INSERT INTO orders VALUES (?,?,?,?,?,'PREPARED')",
                   (preview["requestId"], preview["missionId"], conversation,
                    preview["expectedVersion"], preview["stepId"]))
        return True


def mark_uncertain(path, request_id):
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        cursor = db.execute("UPDATE orders SET state='UNCERTAIN' WHERE request_id=? AND state='PREPARED'",
                            (request_id,))
        return cursor.rowcount == 1


def reconcile_fixture(path, receipt, *, independently_verified):
    # Only for the canary: this boolean stands for an independent fixture
    # judge. Production evidence authentication is explicitly out of scope.
    if not independently_verified or receipt.get("kind") != "effect_verified":
        return False
    with closing(sqlite3.connect(path, timeout=5)) as db, db:
        cursor = db.execute("""
            UPDATE orders SET state='VERIFIED' WHERE state='UNCERTAIN'
              AND request_id=? AND mission_id=? AND conversation=? AND version=? AND step_id=?
        """, tuple(receipt[k] for k in ("request_id", "mission_id", "conversation", "version", "step_id")))
        return cursor.rowcount == 1


def run():
    first, second, next_step = compiled_pair()
    assert first["status"] == second["status"] == next_step["status"] == "PREVIEW_ONLY"
    assert first["requestId"] != second["requestId"]  # different verbs, same frontier
    count = 32
    target = "offline-canary-conversation"
    with tempfile.TemporaryDirectory(prefix="amadeus-dot-canary-") as tmp:
        for case in range(count):
            path = Path(tmp) / f"{case}.sqlite"
            with closing(sqlite3.connect(path)) as db:
                db.executescript(SCHEMA)
            gate = Barrier(2)
            def contender(candidate):
                gate.wait(timeout=5)
                return reserve(path, target, candidate)
            with ThreadPoolExecutor(max_workers=2) as pool:
                candidates = (first, second)
                results = list(pool.map(contender, candidates))
            assert sum(results) == 1
            winner, loser = (first, second) if results[0] else (second, first)
            # All caller connections were closed. A new worker still sees this
            # uncertain frontier and cannot proceed without exact readback.
            assert mark_uncertain(path, winner["requestId"])
            assert not reserve(path, target, winner)
            assert not reserve(path, target, loser)
            assert not reserve(path, target, next_step)
            assert not reserve(path, "other-conversation", next_step)
            receipt = {"request_id": winner["requestId"], "mission_id": winner["missionId"],
                       "conversation": target, "version": "v1", "step_id": "first",
                       "kind": "effect_verified"}
            assert not reconcile_fixture(path, {**receipt, "kind": "transport_ack"},
                                         independently_verified=True)
            assert not reconcile_fixture(path, receipt, independently_verified=False)
            assert not reconcile_fixture(path, {**receipt, "version": "v2"},
                                         independently_verified=True)
            assert not reconcile_fixture(path, {**receipt, "request_id": loser["requestId"]},
                                         independently_verified=True)
            assert not reserve(path, target, next_step)
            assert reconcile_fixture(path, receipt, independently_verified=True)
            assert not reconcile_fixture(path, receipt, independently_verified=True)
            assert not reserve(path, target, loser)
            assert reserve(path, target, next_step)
        crash = Path(tmp) / "crash.sqlite"
        with closing(sqlite3.connect(crash)) as db:
            db.executescript(SCHEMA)
        program = """
import json, os, sys
from dot_order_reservation_canary import reserve, mark_uncertain
path, conversation, payload = sys.argv[1:]
plan = json.loads(payload)
assert reserve(path, conversation, plan)
assert mark_uncertain(path, plan['requestId'])
os._exit(73)
"""
        import sys
        child = subprocess.run([sys.executable, "-c", program, str(crash), target, json.dumps(first)],
                               cwd=Path(__file__).resolve().parent)
        assert child.returncode == 73
        assert all(not reserve(crash, target, p) for p in (first, second, next_step))
    return {"scope":"offline fixture only", "competing_pairs":count,
            "abrupt_process_exit_replay_blocked": True,
            "exactly_one_reservation":count, "same_frontier_replay_blocked":count,
            "uncertain_effects_blocked_until_exact_verified_fixture":count,
            "next_frontier_released_after_reconciliation":count,
            "live_dispatches":0, "live_heartbeat_modified":False}


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
