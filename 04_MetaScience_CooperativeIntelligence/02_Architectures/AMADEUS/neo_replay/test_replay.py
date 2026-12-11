import json
from pathlib import Path
import tempfile
import unittest

from replay import GENESIS, digest, replay


def event(key, action, parent=GENESIS, evidence=None):
    return dict(id=key, action=action, previous=parent, evidence=evidence)


class ReplayTests(unittest.TestCase):
    proof = "a" * 64

    def setUp(self):
        self.start = event("s", "start")
        self.result = event("r", "record", digest(self.start))
        self.accept = event("a", "accept", digest(self.result), self.proof)
        self.journal = [self.start, self.result, self.accept]

    def test_resume_from_disk(self):
        with tempfile.TemporaryDirectory() as path:
            journal = Path(path) / "fixture.json"
            journal.write_text(json.dumps(self.journal), encoding="utf-8")
            self.assertEqual(replay(json.loads(journal.read_text(encoding="utf-8")),
                                    [self.proof], digest(self.accept)),
                             ("committed", digest(self.accept)))

    def test_duplicate_is_idempotent(self):
        self.assertEqual(replay(self.journal + [self.start, self.accept], [self.proof]),
                         replay(self.journal, [self.proof]))

    def test_conflicting_duplicate(self):
        with self.assertRaisesRegex(ValueError, "conflicting duplicate"):
            replay([self.start, {**self.result, "id": "s"}])

    def test_reorder_detected(self):
        with self.assertRaisesRegex(ValueError, "divergent"):
            replay([self.result, self.start])

    def test_truncation_detected_against_pin(self):
        with self.assertRaisesRegex(ValueError, "head mismatch"):
            replay(self.journal[:-1], expected_head=digest(self.accept))

    def test_cannot_close_without_independent_evidence_reference(self):
        with self.assertRaisesRegex(ValueError, "unapproved evidence"):
            replay(self.journal)

    def test_cannot_skip_verification(self):
        with self.assertRaisesRegex(ValueError, "invalid transition"):
            replay([self.start, event("a", "accept", digest(self.start), self.proof)],
                   [self.proof])

    def test_synthetic_retry(self):
        redo = event("t", "retry", digest(self.result))
        verified_again = event("r2", "record", digest(redo))
        self.assertEqual(replay([self.start, self.result, redo, verified_again]),
                         ("verifying", digest(verified_again)))

    def test_malformed_event_rejected(self):
        with self.assertRaisesRegex(ValueError, "invalid event values"):
            replay([{**self.start, "action": []}])


if __name__ == "__main__":
    unittest.main()
