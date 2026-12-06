import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from preflight_muse_journal_append import JOURNAL, preflight, validate


class MuseJournalPreflightTest(unittest.TestCase):
    def test_near_total_truncation_and_larger_rewrite_are_rejected(self):
        original = b"historical row with previous receipt\n" * 36500
        short = b"latest workgraph pulse only\n" * 120
        for damaged in (short, original[:20] + short + original):
            with self.subTest(length=len(damaged)), self.assertRaisesRegex(ValueError, "rewrites"):
                validate(original, damaged)
        self.assertEqual(validate(original, original + short)["appended_lines"], 120)

    def test_exact_history_including_newlines_is_required(self):
        for damaged in (b"b\r\na\r\nc\n", b"a\nb\nc\n", b"a\r\nb\r"):
            with self.subTest(damaged=damaged), self.assertRaises(ValueError):
                validate(b"a\r\nb\r\n", damaged)
        self.assertEqual(validate(b"a\r\nb\r\n", b"a\r\nb\r\nc\n")["appended_bytes"], 2)

    def test_noop_has_no_append(self):
        self.assertEqual(validate(b"old\n", b"old\n")["status"], "unchanged")

    def test_rejects_blank_partial_and_binary_suffixes(self):
        for suffix in (b" \n", b"partial", b"\0\n", b"\xff\n"):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                validate(b"old\n", b"old\n" + suffix)

    def test_git_pins_committed_source_and_rejects_stale_tip(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            def git(*cmd):
                return subprocess.check_output(["git", "-C", td, *cmd], stderr=subprocess.PIPE).decode().strip()
            git("init", "-q")
            path = root / JOURNAL
            path.parent.mkdir()
            path.write_bytes(b"old receipt\n")
            git("add", JOURNAL)
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "base")
            head = git("rev-parse", "HEAD")
            path.write_bytes(b"changed working copy not trusted\n")
            candidate = b"old receipt\nnew receipt\n"
            read = preflight(root, head, candidate)
            self.assertEqual(read["base_sha256"], hashlib.sha256(b"old receipt\n").hexdigest())
            self.assertEqual(read["appended_lines"], 1)
            self.assertEqual(git("rev-parse", "HEAD"), head)
            tool = Path(__file__).with_name("preflight_muse_journal_append.py")
            draft = root / "candidate.md"
            for body, exitcode, status in [(candidate, 0, "append"), (b"old receipt\n", 10, "unchanged"),
                                           (b"replacement\n", 2, "rejected")]:
                draft.write_bytes(body)
                run = subprocess.run([sys.executable, str(tool), "--repo", td, "--expected-head",
                                      head, "--candidate", str(draft)], capture_output=True, text=True)
                self.assertEqual(run.returncode, exitcode)
                self.assertEqual(json.loads(run.stdout)["status"], status)
                self.assertNotIn("old receipt", run.stdout)
            git("add", JOURNAL)
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "rival")
            with self.assertRaisesRegex(ValueError, "HEAD changed"):
                preflight(root, head, candidate)


if __name__ == "__main__":
    unittest.main()
