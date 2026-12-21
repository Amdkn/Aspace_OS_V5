"""Exercise the actual WP01 audit CLI on invalid and canonical manifests."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT / "audit_split_isolation.py"
MANIFEST = ROOT / "data" / "manifest.json"


class ManifestContractTests(unittest.TestCase):
    def run_cli(self, manifest, strict=True):
        args = [sys.executable, str(SCRIPT), "--manifest", str(manifest)]
        return subprocess.run(args + (["--strict"] if strict else []),
                              capture_output=True, text=True, check=False)

    def test_invalid_splits_never_emit_an_isolation_verdict(self):
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        cases = [
            ("train", []), ("validation", []), ("test", []),
            ("train", [True]), ("train", [1.0]), ("train", [1, 1]),
            ("train", [70]), ("train", [{"seed": 0}]),
            ("train", None), ("train", "0"),
        ]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.json"
            for split, seeds in cases:
                with self.subTest(split=split, seeds=seeds):
                    invalid = deepcopy(manifest)
                    invalid["splits"][split]["seeds"] = seeds
                    path.write_text(json.dumps(invalid), encoding="utf-8")
                    result = self.run_cli(path)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(result.stdout, "")
                    self.assertIn(f"{split}: expected a nonempty list", result.stderr)

    def test_canonical_seed_isolation_still_reports_dynamics_overlap(self):
        ordinary, strict = self.run_cli(MANIFEST, False), self.run_cli(MANIFEST)
        self.assertEqual((ordinary.returncode, strict.returncode), (0, 1))
        self.assertEqual(ordinary.stdout, strict.stdout)
        verdict = json.loads(strict.stdout)
        self.assertTrue(verdict["seed_ranges_disjoint"])
        self.assertFalse(verdict["scenario_dynamics_disjoint"])
        self.assertTrue(any(pair["shared_dynamics"] > 0 for pair in verdict["pairs"]))


if __name__ == "__main__":
    unittest.main()
