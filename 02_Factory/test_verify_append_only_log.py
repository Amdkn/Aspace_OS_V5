"""Exercise the guard against an isolated, real Git index and history."""
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil
import subprocess
import sys
import unittest

from verify_append_only_log import GuardError, LOG, check, is_append


@unittest.skipUnless(shutil.which("git"), "requires Git")
class AppendLogTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.log = self.root / LOG
        self.log.parent.mkdir(parents=True)
        self.git("init", "-q")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "user.name", "Local fixture")
        self.git("config", "core.autocrlf", "false")
        self.start = b"first\n\n- entry\n"
        self.log.write_bytes(self.start)
        self.git("add", "--", LOG)
        self.git("commit", "-qm", "start")
        self.baseline = self.git("rev-parse", "HEAD")

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root).decode().strip()

    def test_exact_new_append_is_accepted_staged_and_committed(self):
        self.log.write_bytes(self.start+b"new item\n")
        check(self.root, self.baseline)
        self.git("add", "--", LOG)
        check(self.root, self.baseline)
        self.git("commit", "-qm", "append")
        self.assertEqual(check(self.root, self.baseline), self.baseline)

    def test_working_tree_change_is_rejected(self):
        self.log.write_bytes(b"first\n- entry\n")
        with self.assertRaisesRegex(GuardError, "working tree"):
            check(self.root, self.baseline)

    def test_staged_change_is_rejected_even_if_worktree_restores_it(self):
        self.log.write_bytes(b"first\n\n- different\n")
        self.git("add", "--", LOG)
        self.log.write_bytes(self.start)
        with self.assertRaisesRegex(GuardError, "Git index"):
            check(self.root, self.baseline)

    def test_committed_change_is_rejected_against_reviewed_base(self):
        self.log.write_bytes(b"replacement\n")
        self.git("add", "--", LOG)
        self.git("commit", "-qm", "changed")
        with self.assertRaisesRegex(GuardError, "HEAD"):
            check(self.root, self.baseline)

    def test_newer_committed_and_staged_appends_are_preserved_too(self):
        self.log.write_bytes(self.start+b"new committed\n")
        self.git("add", "--", LOG)
        self.git("commit", "-qm", "new committed")
        self.log.write_bytes(self.start)
        self.git("add", "--", LOG)
        with self.assertRaisesRegex(GuardError, "Git index"):
            check(self.root, self.baseline)
        self.log.write_bytes(self.start+b"new committed\nnew staged\n")
        self.git("add", "--", LOG)
        self.log.write_bytes(self.start+b"new committed\n")
        with self.assertRaisesRegex(GuardError, "working tree"):
            check(self.root, self.baseline)

    def test_missing_refs_and_files_fail_closed(self):
        for ref in ("missing-ref", "--all"):
            with self.subTest(ref=ref), self.assertRaises(GuardError):
                check(self.root, ref)
        self.log.unlink()
        with self.assertRaisesRegex(GuardError, "missing"):
            check(self.root, self.baseline)

    def test_windows_checkout_line_endings(self):
        self.log.write_bytes(self.start.replace(b"\n", b"\r\n")+b"new\r\n")
        check(self.root, self.baseline)
        self.git("add", "--", LOG)
        with self.assertRaisesRegex(GuardError, "Git index"):
            check(self.root, self.baseline)

    def test_unterminated_line_cannot_be_extended_in_place(self):
        self.assertFalse(is_append(b"old", b"old changed\n"))
        self.assertTrue(is_append(b"old", b"old\nnew\n"))

    def test_cli_returns_nonzero_on_mismatch(self):
        script = Path(__file__).with_name("verify_append_only_log.py")
        self.log.write_bytes(b"changed\n")
        p = subprocess.run([sys.executable, str(script), "--root", str(self.root)],
                           text=True, capture_output=True)
        self.assertEqual(p.returncode, 1)
        self.assertIn("FAIL", p.stderr)
        self.assertNotIn("changed", p.stderr)
