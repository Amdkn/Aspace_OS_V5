"""Synthetic integration only: no live journal paths, credentials, or effects."""
import json
import re
import unittest

from replay import GENESIS, digest, replay


def unique_object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("ambiguous JSON object")
    return obj


def read_fixture(snapshot, request, fiber, approval=None):
    """Narrow fixture projection; approval is the pinned hash of completion."""
    events, head = [], GENESIS
    identity = None
    completed = False

    def append(seq, verb, evidence=None):
        nonlocal head
        event = dict(id=str(seq), previous=head, action=verb, evidence=evidence)
        events.append(event)
        head = digest(event)

    for expected, line in enumerate(snapshot.splitlines(), 1):
        row = json.loads(line, object_pairs_hook=unique_object)
        if not isinstance(row, dict) or type(row.get("seq")) is not int or row["seq"] != expected:
            raise ValueError("invalid sequence")
        if row.get("request_id") != request:
            continue
        if row.get("fiber_id") != fiber:
            raise ValueError("conflicting fiber identity")
        kind = row.get("type")
        if kind not in ("invoke-start", "invoke-complete"):
            continue
        detail = row.get("detail")
        payload = detail.get("payload_hash") if isinstance(detail, dict) else None
        if not isinstance(payload, str) or not re.fullmatch(r"[0-9a-f]{64}", payload):
            raise ValueError("missing payload identity")
        if kind == "invoke-start":
            if identity is not None:
                raise ValueError("duplicate start")
            identity = payload
            append(expected, "start")
        else:
            if identity != payload or completed:
                raise ValueError("unmatched or repeated completion")
            completed = True
            append(expected, "record")
            receipt = detail.get("receipt")
            if isinstance(receipt, dict) and receipt.get("status") == "ok" and approval == digest(row):
                append(f"{expected}:accept", "accept", approval)

    return replay(events, () if approval is None else (approval,))[0]


class FiberProjectionTests(unittest.TestCase):
    def setUp(self):
        common = dict(request_id="synthetic-1", fiber_id="fiber:fixture",
                      observed_at="2026-01-01T00:00:00+00:00",
                      recorded_at="2026-01-01T00:00:00+00:00")
        self.start = dict(**common, seq=1, type="invoke-start", detail={"payload_hash": "a" * 64})
        self.done = dict(**common, seq=2, type="invoke-complete",
                         detail={"payload_hash": "a" * 64, "receipt": {"status": "ok"}})

    def project(self, *rows, approval=None):
        return read_fixture("\n".join(json.dumps(r) for r in rows), "synthetic-1",
                            "fiber:fixture", approval)

    def test_completion_needs_independent_exact_approval(self):
        self.assertEqual(self.project(self.start, self.done), "verifying")
        self.assertEqual(self.project(self.start, self.done, approval="b" * 64), "verifying")
        self.assertEqual(self.project(self.start, self.done, approval=digest(self.done)), "committed")

    def test_interrupted_stays_open(self):
        self.assertEqual(self.project(self.start), "running")

    def test_corrupt_or_ambiguous_input_is_rejected(self):
        line = json.dumps(self.start)
        for bad in ("{broken", '{"seq":2,"seq":2}'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                read_fixture(line + "\n" + bad + "\n" + json.dumps(self.done),
                             "synthetic-1", "fiber:fixture")

    def test_gap_is_not_silently_skipped(self):
        with self.assertRaisesRegex(ValueError, "invalid sequence"):
            self.project(self.start, {**self.done, "seq": 3})

    def test_wrong_payload_is_not_matched(self):
        with self.assertRaisesRegex(ValueError, "unmatched"):
            self.project(self.start, {**self.done, "detail": {"payload_hash": "b" * 64}})

    def test_error_receipt_cannot_close(self):
        done = {**self.done, "detail": {**self.done["detail"], "receipt": {"status": "error"}}}
        self.assertEqual(self.project(self.start, done, approval=digest(done)), "verifying")
