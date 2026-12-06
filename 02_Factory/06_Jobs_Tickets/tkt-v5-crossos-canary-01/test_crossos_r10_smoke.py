import json
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from crossos_canary_fixture import EXPECTED, digest, wire
from crossos_r10_smoke import candidate, check


class R10BridgeTest(unittest.TestCase):
    def test_artifact_and_ack_must_both_correspond(self):
        body = wire(EXPECTED)
        result = candidate(body, digest(body), "a" * 40)
        self.assertEqual(result["schema"], "aspace.r10-receipt.v1")
        self.assertEqual(result["proof"], ["fixture-only:artifact-sha256:" + digest(body)])
        self.assertIsNone(result["recorded_at"])
        for args in [(body, digest("{}"), "a" * 40),
                     ("{}", digest("{}"), "a" * 40),
                     (body, digest(body), "a" * 7)]:
            with self.assertRaises(ValueError):
                candidate(*args)

    def test_calls_validate_only_on_temporary_files_and_propagates_rejection(self):
        with TemporaryDirectory() as path:
            validator, allowlist = (Path(path) / name for name in ("r10-receive", "shas.txt"))
            validator.touch()
            allowlist.write_text("b" * 40 + "\n")
            def inspect(argv, **kw):
                self.assertEqual(argv[1], "validate")
                self.assertEqual(Path(argv[7]), allowlist.resolve())
                self.assertEqual(json.loads(Path(argv[5]).read_text()), {"entry_ids": [], "mission_ids": []})
                self.assertEqual(json.loads(Path(argv[3]).read_text())["sha"], "a" * 40)
                return CompletedProcess(argv, 2, "", "V3 fixture rejection")
            with patch("crossos_r10_smoke.subprocess.run", side_effect=inspect):
                out = check(validator, allowlist, "a" * 40)
            self.assertEqual(out.returncode, 2)
            self.assertFalse(Path(out.args[3]).exists())
            self.assertEqual(len(list(Path(path).iterdir())), 2)
