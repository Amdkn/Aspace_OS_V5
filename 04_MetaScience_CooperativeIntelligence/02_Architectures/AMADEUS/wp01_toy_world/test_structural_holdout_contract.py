"""Fail closed if the frozen WP01 suites or historical provenance change."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import cyclic_world_holdout as cyclic
import false_success_world_holdout as false_success
import interruption_world_holdout as interruption
import orphan_world_holdout as orphan
import version_conflict_world_holdout as version_conflict

HERE = Path(__file__).resolve().parent
SUITES = (
    ("orphan_world", orphan.manifest, 45, 18),
    ("interruption_world", interruption.manifest, 90, 36),
    ("false_success_world", false_success.freeze, 90, 36),
    ("cyclic_world", cyclic.freeze, 90, 36),
    ("version_conflict_world", version_conflict.freeze, 45, 18),
)


def run_suite(stem, frozen):
    return subprocess.run(
        [sys.executable, str(HERE / f"{stem}_holdout.py"), "--frozen", str(frozen)],
        cwd=HERE, capture_output=True, check=False, timeout=10,
    )


class StructuralHoldoutContract(unittest.TestCase):
    def test_each_frozen_manifest_matches_and_is_exact_world_disjoint(self):
        seen = set()
        for stem, generate, world_count, test_count in SUITES:
            with self.subTest(suite=stem):
                rows = json.loads((HERE / f"{stem}_manifest.json").read_text(encoding="utf-8"))
                self.assertEqual(rows, json.loads(json.dumps(generate())))
                self.assertEqual(world_count, len(rows))
                ids = {r["initial_sha256"] for r in rows}
                self.assertEqual(world_count, len(ids))
                self.assertFalse(ids & seen)
                seen |= ids
                self.assertEqual(test_count, sum(r["split"] == "test" for r in rows))

    def test_every_canonical_receipt_replays_identically(self):
        for stem, _, _, test_count in SUITES:
            with self.subTest(suite=stem):
                out = run_suite(stem, HERE / f"{stem}_manifest.json")
                self.assertEqual(out.returncode, 0, out.stderr.decode())
                canonical = (HERE / f"{stem}_receipt.json").read_bytes().replace(b"\r\n", b"\n")
                self.assertEqual(out.stdout.replace(b"\r\n", b"\n"), canonical)
                self.assertEqual(len(json.loads(out.stdout)), test_count)

    def test_corrupted_split_or_hash_or_omitted_case_never_emits_receipt(self):
        with tempfile.TemporaryDirectory() as temp:
            frozen = Path(temp) / "tampered.json"
            for stem, generate, _, _ in SUITES:
                rows = generate()
                corrupt = copy.deepcopy(rows)
                next(r for r in corrupt if r["split"] == "test")["split"] = "train"
                bad = copy.deepcopy(rows)
                next(r for r in bad if r["split"] == "test")["initial_sha256"] = "0" * 64
                for name, variant in (("split", corrupt), ("hash", bad), ("omission", rows[:-1])):
                    with self.subTest(suite=stem, corruption=name):
                        frozen.write_text(json.dumps(variant), encoding="utf-8")
                        out = run_suite(stem, frozen)
                        self.assertNotEqual(out.returncode, 0)
                        self.assertEqual(out.stdout, b"")
                        self.assertIn(b"frozen manifest", out.stderr.lower())


if __name__ == "__main__":
    unittest.main()
