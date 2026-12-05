from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from collect_v5_git_pulse import assemble, git


class GitEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        self.g("init", "-b", "master")
        self.g("config", "user.name", "Test")
        self.g("config", "user.email", "fixture@example.invalid")
        self.root = self.commit("root", "baseline")
        self.g("checkout", "-b", "integrated")
        self.integrated = self.commit("new-file", "change")
        self.g("checkout", "master")
        self.g("merge", "--no-ff", "--no-edit", "integrated")
        self.merge = self.g("rev-parse", "HEAD").strip()
        self.pulse = self.commit("00_Memoire/WORKGRAPH-MUSE.md", "pulse")
        self.g("checkout", "-b", "candidate")
        self.candidate = self.commit("candidate-file", "later work")
        self.g("checkout", "master")

    def g(self, *args):
        return git(self.repo, *args).decode("utf-8")

    def commit(self, name, content):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        self.g("add", "--", name)
        self.g("commit", "-m", content)
        return self.g("rev-parse", "HEAD").strip()

    def test_exact_branch_reachability_and_first_parent(self):
        before = self.g("status", "--porcelain")
        out = assemble(self.repo, self.root, ["integrated", "candidate"])
        self.assertEqual(out["canonical_commits_observed"], 2)
        self.assertEqual(out["candidate_heads_already_reachable"], [
            {"ref": "integrated", "sha": self.integrated}])
        self.assertEqual(out["classification"]["canonical_change"], [{"ref": "master", "sha": self.merge}])
        self.assertEqual(out["classification"]["pulse_only"], [{"ref": "master", "sha": self.pulse}])
        self.assertEqual(out["classification"]["branch_candidate"], [{"ref": "candidate", "sha": self.candidate}])
        self.assertEqual(self.g("status", "--porcelain"), before)
        self.assertFalse(out["delivery_verified"])

    def test_partial_or_wrong_history_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "limit"):
            assemble(self.repo, self.root, limit=1)
        with self.assertRaisesRegex(ValueError, "first-parent"):
            assemble(self.repo, self.integrated)
        with self.assertRaisesRegex(ValueError, "not an ancestor"):
            assemble(self.repo, self.candidate)
