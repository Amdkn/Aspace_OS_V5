import unittest
from classify_v5_git_pulse import PULSE_PATH, summarize


def row(ref, digit, paths):
    return {"ref": ref, "sha": digit * 40, "paths": paths}


class PulseTests(unittest.TestCase):
    def test_pulse_and_branch_work_are_not_delivery(self):
        result = summarize([row("master", "a", [PULSE_PATH]), row("fix/a", "b", ["test.py"])])
        groups = result["classification"]
        self.assertEqual(len(groups["pulse_only"]), 1)
        self.assertEqual(len(groups["branch_candidate"]), 1)
        self.assertFalse(result["delivery_verified"])
        self.assertIsNone(result["work_stalled"])

    def test_mixed_master_commits_are_not_hidden_by_a_pulse_path(self):
        result = summarize([row("refs/heads/master", "a", [PULSE_PATH, "test.py"])])
        self.assertEqual(len(result["classification"]["canonical_change"]), 1)

    def test_empty_paths_are_not_a_pulse(self):
        row_ = row("master", "a", None)
        result = summarize([row_, row_])
        self.assertEqual(len(result["classification"]["scope_unverified"]), 1)
        self.assertEqual(len(result["classification"]["pulse_only"]), 0)

    def test_missing_then_complete_is_order_independent(self):
        items = [row("master", "a", None), row("master", "a", [PULSE_PATH])]
        self.assertEqual(summarize(items), summarize(items[::-1]))

    def test_conflicting_path_evidence_fails(self):
        with self.assertRaises(ValueError):
            summarize([row("master", "a", [PULSE_PATH]), row("master", "a", ["test.py"])])

    def test_branch_aliases_and_canonical_membership_do_not_create_candidates(self):
        items = [row("master", "a", ["core.py"]),
                 row("refs/heads/master", "a", None),
                 row("fix/held", "a", None),
                 row("refs/heads/fix/held", "a", ["core.py"])]
        result = summarize(items)
        self.assertEqual(result, summarize(items[::-1]))
        groups = result["classification"]
        self.assertEqual(len(groups["canonical_change"]), 1)
        self.assertEqual(len(groups["also_observed_on_master"]), 1)
        self.assertEqual(groups["branch_candidate"], [])
        self.assertEqual(groups["scope_unverified"], [])

    def test_same_object_cannot_have_different_paths_across_branches(self):
        with self.assertRaisesRegex(ValueError, "contradictory paths"):
            summarize([row("master", "a", [PULSE_PATH]), row("fix/held", "a", ["test.py"])])

    def test_explicit_tag_is_not_an_integration_observation(self):
        with self.assertRaisesRegex(ValueError, "only branch"):
            summarize([row("refs/tags/master", "a", ["test.py"])])
