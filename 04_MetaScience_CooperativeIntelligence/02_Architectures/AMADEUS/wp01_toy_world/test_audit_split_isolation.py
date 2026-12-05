"""Exit codes and provenance checks for the G1 judge-only split auditor."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from audit_split_isolation import MANIFEST, audit

SCRIPT = Path(__file__).with_name("audit_split_isolation.py")


class SplitAuditTests(unittest.TestCase):
    def manifest(self):
        return json.loads(MANIFEST.read_text(encoding="utf-8"))

    def test_frozen_overlap_counts_and_strict_exit(self):
        usual = subprocess.run([sys.executable, str(SCRIPT)], text=True, capture_output=True)
        strict = subprocess.run([sys.executable, str(SCRIPT), "--strict"], text=True, capture_output=True)
        self.assertEqual((usual.returncode, strict.returncode), (0, 1), strict.stderr)
        self.assertEqual(strict.stdout, usual.stdout)
        test = json.loads(strict.stdout)["comparisons"]["train__test"]
        self.assertEqual((test["later_cases_seen_earlier"], test["later_cases"]), (44, 48))

    def test_seed_provenance_rejects_a_disjoint_but_mislabeled_seed(self):
        m = self.manifest()
        m["splits"]["test"]["seeds"][0] = 60
        with self.assertRaisesRegex(ValueError, "range for test"):
            audit(m)

    def test_invalid_manifest_is_distinct_from_a_valid_overlapping_one(self):
        with TemporaryDirectory() as path:
            m = self.manifest()
            m["splits"]["other"] = m["splits"]["train"]
            f = Path(path) / "manifest.json"
            f.write_text(json.dumps(m), encoding="utf-8")
            run = subprocess.run([sys.executable, str(SCRIPT), "--strict", "--manifest", str(f)],
                                 text=True, capture_output=True)
        self.assertEqual(run.returncode, 2)
        self.assertEqual(run.stdout, "")
        self.assertIn("exactly train, validation, and test", run.stderr)

    def test_empty_split_does_not_pass(self):
        m = self.manifest()
        m["splits"]["test"]["seeds"] = []
        with self.assertRaisesRegex(ValueError, "Invalid seed list"):
            audit(m)
