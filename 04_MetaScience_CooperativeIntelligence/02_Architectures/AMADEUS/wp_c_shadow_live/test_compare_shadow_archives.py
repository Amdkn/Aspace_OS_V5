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

    def test_small_probability_differences_never_hide_decision_or_support_changes(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d, "a.zip"), Path(d, "b.zip")
            def distribution(p, label="no"):
                return [{"id": "yes", "p": p}, {"id": label, "p": 1 - p}]

            names = ("small", "decision", "support", "large", "equal")
            old = [row(question_id=n, distribution=distribution(.75)) for n in names]
            new = [
                row(question_id="small", distribution=distribution(.7500004)),
                row(question_id="decision", distribution=distribution(.7500004), abstained=True),
                row(question_id="support", distribution=distribution(.75, "later")),
                row(question_id="large", distribution=distribution(.750002)),
                row(question_id="equal", distribution=distribution(.75)),
            ]
            result = compare(load_archive(a, self.write(a, old)), load_archive(b, self.write(b, new)))
            self.assertEqual(result["changed_shared_estimates"], 4)
            self.assertEqual(result["within_tolerance_probability_only_estimates"], 1)
            self.assertEqual(result["other_changed_shared_estimates"], 3)
            self.assertAlmostEqual(result["max_comparable_probability_delta"], .000002)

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
