import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from compare_shadow_archives import compare, load_archive


def row(**fields):
    return {"family": "example", "question_id": "q1", "role": "champion",
            "model_revision": "r1", "decision": {"action": "estimate", "candidate": "yes"}, "abstained": False,
            "distribution": [{"id": "yes", "p": 1.0}], **fields}


class ArchiveTests(unittest.TestCase):
    def write(self, path, rows):
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("estimates.jsonl", "".join(json.dumps(x) + "\n" for x in rows))
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def test_identical_questions_are_not_new_on_later_runs(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d, "a.zip"), Path(d, "b.zip")
            x = load_archive(a, self.write(a, [row(), row(role="challenger")]))
            y = load_archive(b, self.write(b, [row(), row(role="challenger", abstained=True),
                                               row(question_id="q2")]))
            z = compare(x, y)
            self.assertEqual((z["previous_questions"], z["current_questions"]), (1, 2))
            self.assertEqual(z["new_questions"], 1)
            self.assertEqual(z["shared_estimates"], 2)
            self.assertEqual(z["changed_shared_estimates"], 1)

    def test_digest_and_duplicate_identity_are_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            a = Path(d, "a.zip")
            digest = self.write(a, [row(), row()])
            with self.assertRaises(ValueError):
                load_archive(a, "a" * 64)
            with self.assertRaises(ValueError):
                load_archive(a, digest)


if __name__ == "__main__":
    unittest.main()
