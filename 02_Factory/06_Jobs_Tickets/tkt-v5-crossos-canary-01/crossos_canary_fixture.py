"""Offline contract fixture for V5-CROSSOS-CANARY-01, not a runtime adapter.

Run: python3 crossos_canary_fixture.py
DAG: Life plan -> Tech admission -> private SQLite artifact -> receipt -> LD01 readback.
Each test owns a disposable local database. No providers, network, real domains, or dispatch.
The receipt below is a fixture format, NOT R10. The integrated run still requires verified
D-N055/Tech capabilities, the canonical R10 verifier, and independent judgment.
"""
import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

KEY = "V5-CROSSOS-CANARY-01:synthetic:v1"
PLAN = {
    "ikigai": "Reduce coordination for a synthetic inventory check",
    "12wy": {"cycle": "FIXTURE-C1", "week": 1, "due": "2099-01-07"},
    "para": "fixture://projects/inventory/check",
    "gtd": "Verify three synthetic inventory entries",
    "deal": {"target_human_handoffs": 0},
}
CAPABILITY = "fixture.inventory.count.v1"
MOCK_INVENTORY = ("fictional-a", "fictional-b", "fictional-c")
BUSINESS = "Areas/LD01/Zora (fixture)"
EXPECTED = {
    "request_id": KEY, "checked_entries": 3, "recipient": BUSINESS,
    "provenance": {"life": PLAN["para"], "tech": CAPABILITY, "business": BUSINESS},
}

def wire(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))

def digest(payload):
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()

def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS claims (id TEXT PRIMARY KEY, ack TEXT);
        CREATE TABLE IF NOT EXISTS artifacts (id TEXT PRIMARY KEY, body TEXT NOT NULL);
    """)

def observe(db, key):
    row = db.execute("SELECT body FROM artifacts WHERE id=?", (key,)).fetchone()
    return row[0] if row else None

def run(db, *, available=True, interrupt=False):
    body = wire({
        "request_id": KEY, "checked_entries": len(MOCK_INVENTORY), "recipient": BUSINESS,
        "provenance": {"life": PLAN["para"], "tech": CAPABILITY, "business": BUSINESS},
    })
    wanted = digest(body)
    claim = db.execute("SELECT ack FROM claims WHERE id=?", (KEY,)).fetchone()
    if claim is None:
        # Availability is a precondition for new effects, not for reading
        # an existing artifact or reconciling its local receipt.
        if not available:
            return "BLOCKED_DEPENDENCY"
        with db:
            inserted = db.execute("INSERT OR IGNORE INTO claims VALUES (?,NULL)", (KEY,))
        if inserted.rowcount != 1:
            return "IN_FLIGHT_OR_UNCERTAIN"
        with db:
            db.execute("INSERT INTO artifacts VALUES (?,?)", (KEY, body))
        if interrupt:
            return "INTERRUPTED_BEFORE_ACK"
        verdict = "VERIFIED"
    else:
        if claim[0] is not None and claim[0] != wanted:
            return "REJECTED_INCOHERENT_RECEIPT"
        verdict = "RECOVERED_ACK" if claim[0] is None else "VERIFIED_NO_WRITE"
    observed = observe(db, KEY)
    if observed is None:
        return "IN_FLIGHT_OR_UNCERTAIN"
    if digest(observed) != wanted:
        return "REJECTED_INCOHERENT_ARTIFACT"
    if verdict != "VERIFIED_NO_WRITE":
        with db:
            updated = db.execute("UPDATE claims SET ack=? WHERE id=? AND ack IS NULL", (wanted, KEY))
            if updated.rowcount != 1:
                # A concurrent writer may have acknowledged after our initial read.
                # Reconcile the winner's durable value, not our attempted write.
                current = db.execute("SELECT ack FROM claims WHERE id=?", (KEY,)).fetchone()
                if current is None or current[0] is None:
                    return "IN_FLIGHT_OR_UNCERTAIN"
                if current[0] != wanted:
                    return "REJECTED_INCOHERENT_RECEIPT"
                return "VERIFIED_NO_WRITE"
    return verdict

class Contract(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.path = Path(scratch.name) / "fixture.sqlite"
        with self.open() as db:
            init(db)

    def open(self):
        return closing(sqlite3.connect(self.path))

    def count(self, db):
        return db.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0]

    def test_nominal(self):
        with self.open() as db:
            self.assertEqual(run(db), "VERIFIED")
            self.assertEqual(self.count(db), 1)
            observed = observe(db, KEY)
            self.assertEqual(json.loads(observed), EXPECTED)
            self.assertEqual(db.execute("SELECT ack FROM claims").fetchone()[0], digest(observed))

    def test_missing_dependency(self):
        with self.open() as db:
            self.assertEqual(run(db, available=False), "BLOCKED_DEPENDENCY")
            self.assertEqual(self.count(db), 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM claims").fetchone()[0], 0)

    def test_incoherent_receipt(self):
        with self.open() as db:
            self.assertEqual(run(db), "VERIFIED")
            with db:
                db.execute("UPDATE claims SET ack='fixture-not-a-valid-hash'")
            before = db.total_changes
            self.assertEqual(run(db), "REJECTED_INCOHERENT_RECEIPT")
            self.assertEqual(db.total_changes, before)
            self.assertEqual(self.count(db), 1)

    def test_dependency_outage_does_not_hide_verified_effect(self):
        with self.open() as db:
            self.assertEqual(run(db), "VERIFIED")
        with self.open() as db:
            self.assertEqual(run(db, available=False), "VERIFIED_NO_WRITE")
            self.assertEqual(db.total_changes, 0)
            self.assertEqual(self.count(db), 1)

    def test_can_recover_durable_effect_while_dependency_is_unavailable(self):
        with self.open() as db:
            self.assertEqual(run(db, interrupt=True), "INTERRUPTED_BEFORE_ACK")
        with self.open() as db:
            self.assertEqual(run(db, available=False), "RECOVERED_ACK")
            self.assertEqual(db.total_changes, 1)
            self.assertEqual(self.count(db), 1)

    def test_dependency_outage_does_not_change_uncertain_effect_into_fresh_work(self):
        with self.open() as db:
            with db:
                db.execute("INSERT INTO claims VALUES (?,NULL)", (KEY,))
            before = db.total_changes
            self.assertEqual(run(db, available=False), "IN_FLIGHT_OR_UNCERTAIN")
            self.assertEqual(db.total_changes, before)
            self.assertEqual(self.count(db), 0)

    def test_duplicate(self):
        with self.open() as db:
            self.assertEqual(run(db), "VERIFIED")
        with self.open() as db:
            self.assertEqual(run(db), "VERIFIED_NO_WRITE")
            self.assertEqual(db.total_changes, 0)
            self.assertEqual(self.count(db), 1)

    def test_parallel_duplicate(self):
        # Force both independent connections to observe an empty claim before
        # either can reserve it, rather than relying on a scheduling accident.
        gate = Barrier(2)

        class ReadBarrierConnection(sqlite3.Connection):
            def execute(self, sql, params=()):
                cursor = super().execute(sql, params)
                if sql == "SELECT ack FROM claims WHERE id=?":
                    if cursor.fetchone() is not None:
                        raise AssertionError("race did not start on an empty claim")
                    gate.wait(timeout=5)
                return cursor

        def contender():
            with closing(sqlite3.connect(self.path, factory=ReadBarrierConnection)) as db:
                return run(db)

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.submit(contender), pool.submit(contender)
            self.assertCountEqual(
                (first.result(timeout=10), second.result(timeout=10)),
                ("VERIFIED", "IN_FLIGHT_OR_UNCERTAIN"),
            )
        with self.open() as db:
            self.assertEqual(self.count(db), 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM claims").fetchone()[0], 1)
            self.assertEqual(run(db), "VERIFIED_NO_WRITE")
            self.assertEqual(db.total_changes, 0)

    def test_receipt_cannot_mask_changed_artifact(self):
        with self.open() as db:
            self.assertEqual(run(db), "VERIFIED")
            with db:
                db.execute("UPDATE artifacts SET body=? WHERE id=?", (wire({}), KEY))
            before = db.total_changes
            self.assertEqual(run(db), "REJECTED_INCOHERENT_ARTIFACT")
            self.assertEqual(db.total_changes, before)
            self.assertEqual(self.count(db), 1)

    def test_concurrent_acknowledgement_is_read_back_not_assumed(self):
        for same in (False, True):
            with self.subTest(same=same), self.open() as initial:
                with initial:
                    initial.execute("DELETE FROM claims")
                    initial.execute("DELETE FROM artifacts")
                self.assertEqual(run(initial, interrupt=True), "INTERRUPTED_BEFORE_ACK")
                original = observe(initial, KEY)
                ack = digest(original) if same else digest("different receipt")

                read_original = observe

                def interleave(db, key):
                    result = read_original(db, key)
                    with self.open() as winner:
                        with winner:
                            winner.execute("UPDATE claims SET ack=? WHERE id=?", (ack, KEY))
                    return result

                with self.open() as loser, patch(run.__module__ + ".observe", side_effect=interleave):
                    self.assertEqual(run(loser), "VERIFIED_NO_WRITE" if same
                                     else "REJECTED_INCOHERENT_RECEIPT")
                    self.assertEqual(loser.total_changes, 0)
                with self.open() as verified:
                    self.assertEqual(verified.execute("SELECT ack FROM claims").fetchone()[0], ack)
                    self.assertEqual(self.count(verified), 1)

    def test_interrupted_before_ack(self):
        with self.open() as db:
            self.assertEqual(run(db, interrupt=True), "INTERRUPTED_BEFORE_ACK")
            self.assertIsNone(db.execute("SELECT ack FROM claims").fetchone()[0])
        with self.open() as db:
            self.assertEqual(run(db), "RECOVERED_ACK")
            self.assertEqual(db.total_changes, 1)  # receipt only, no second artifact
            self.assertEqual(self.count(db), 1)
            self.assertEqual(json.loads(observe(db, KEY)), EXPECTED)
        # A second crash window: claim durably recorded, effect unavailable.
        with closing(sqlite3.connect(":memory:")) as db:
            init(db)
            with db:
                db.execute("INSERT INTO claims VALUES (?,NULL)", (KEY,))
            before = db.total_changes
            self.assertEqual(run(db), "IN_FLIGHT_OR_UNCERTAIN")
            self.assertEqual(db.total_changes, before)

if __name__ == "__main__":
    unittest.main(verbosity=2)
