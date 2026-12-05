"""Replay the actual Edge scope step offline: python3 this_file.py."""

import os
from pathlib import Path
import re
import subprocess
import tempfile
import textwrap
import unittest


class EdgeScopeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[2]
        cls.workflow = (root / ".github/workflows/aspace-v5-deploy-edge.yml").read_text(encoding="utf-8")
        step = cls.workflow.split("        id: edge_scope\n", 1)[1]
        run = step.split("        run: |\n", 1)[1]
        lines = []
        for line in run.splitlines():
            if line and not line.startswith("          "):
                break
            lines.append(line)
        cls.script = textwrap.dedent("\n".join(lines)) + "\n"

    def setUp(self):
        work = self.enterContext(tempfile.TemporaryDirectory())
        self.work = Path(work)
        self.origin = self.work / "origin"
        self.origin.mkdir()
        self.git(self.origin, "init", "-q", "-b", "master")
        self.git(self.origin, "config", "user.name", "Edge Scope Test")
        self.git(self.origin, "config", "user.email", "test@example.invalid")
        journal = self.origin / "00_Memoire/WORKGRAPH-MUSE.md"
        journal.parent.mkdir()
        journal.write_text("base\n", encoding="utf-8")
        source = self.origin / "source.txt"
        source.write_text("1\n", encoding="utf-8")
        self.base = self.commit("base")
        journal.write_text("pulse\n", encoding="utf-8")
        self.pulse = self.commit("pulse only")
        source.write_text("2\n", encoding="utf-8")
        self.code = self.commit("code")
        journal.rename(self.origin / "moved-journal.md")
        self.rename = self.commit("move out of journal-only path")

    @staticmethod
    def git(directory, *args):
        return subprocess.check_output(
            ["git", "-C", str(directory), *args], text=True, stderr=subprocess.PIPE
        ).strip()

    def commit(self, title):
        self.git(self.origin, "add", "-A")
        self.git(self.origin, "commit", "-qm", title)
        return self.git(self.origin, "rev-parse", "HEAD")

    def check(self, name, before, checkout, expected, *, kind="push", after=None):
        local = self.work / name
        self.git(self.work, "clone", "-q", "--depth=1", self.origin.as_uri(), str(local))
        if checkout != self.rename:
            self.git(local, "fetch", "--depth=1", "origin", checkout)
            self.git(local, "checkout", "--detach", checkout)
        # Distinct base objects must not already exist; exercise the shallow fetch.
        if kind == "push" and before in (self.base, self.pulse, self.code) and before != checkout:
            probe = subprocess.run(
                ["git", "-C", str(local), "cat-file", "-e", before],
                capture_output=True,
            )
            self.assertNotEqual(probe.returncode, 0)
        output = self.work / (name + ".out")
        env = dict(os.environ, GITHUB_OUTPUT=str(output), TRIGGER_KIND=kind,
                   PUSH_BEFORE=before, PUSH_AFTER=checkout if after is None else after)
        result = subprocess.run(
            ["bash", "-e", "-c", self.script], cwd=local, env=env,
            capture_output=True, text=True, timeout=10,
        )
        if expected is None:
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(output.exists())
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(output.read_text(encoding="utf-8"), f"eligible={str(expected).lower()}\n")

    def test_journal_and_empty_diff_do_not_admit_edge(self):
        self.check("journal", self.base, self.pulse, False)
        self.check("empty", self.rename, self.rename, False)

    def test_full_push_and_rename_not_classified_as_journal_only(self):
        self.check("mixed", self.base, self.code, True)
        self.check("code", self.pulse, self.code, True)
        self.check("rename", self.code, self.rename, True)

    def test_manual_dispatch_has_no_push_boundary_requirement(self):
        self.check("manual", "", self.rename, True, kind="workflow_dispatch", after="")

    def test_unknown_empty_and_mismatched_boundaries_fail_closed(self):
        self.check("zero", "0" * 40, self.rename, None)
        self.check("unknown", "f" * 40, self.rename, None)
        self.check("invalid", "HEAD", self.rename, None)
        self.check("wrong_tip", self.base, self.rename, None, after=self.code)
        self.check("wrong_trigger", self.base, self.rename, None, kind="schedule")

    def test_outbound_steps_use_gate_but_deterministic_check_precedes_it(self):
        check = self.workflow.index("Run Cross-Platform Deterministic Factory Gates")
        scope = self.workflow.index("id: edge_scope")
        self.assertLess(check, scope)
        for name in ("Sync to VPS", "Trigger CoolEmbrl"):
            step = self.workflow.split("      - name: " + name, 1)[1].split("      - name: ", 1)[0]
            self.assertRegex(step, re.compile(r"(?m)^        if: steps\.edge_scope\.outputs\.eligible == 'true'"))


if __name__ == "__main__":
    unittest.main()
