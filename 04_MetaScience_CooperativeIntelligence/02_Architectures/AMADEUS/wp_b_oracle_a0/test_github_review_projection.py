import unittest

from github_review_projection import REPOSITORY, project


def pull(n, state="open", draft=False, day="06", repo=REPOSITORY):
    return {"number": n, "state": state, "draft": draft, "base": {"repo": {"full_name": repo}},
            "updated_at": f"2026-12-{day}T22:00:00Z", "head": {"sha": f"{n:040x}"},
            "body": "not used", "title": "not used"}


def review(n, domain):
    return dict(number=n, domain=domain, os="Tech", rank=n, minutes=15, owner_ref="reviewer")


def run(pulls, reviews, capacity=30):
    return project(dict(captured_at="2026-12-06T23:22:26Z", pulls=pulls),
                   dict(reviews=reviews, capacity_minutes=capacity, freshness_days=3))


class GitHubReviewProjectionTests(unittest.TestCase):
    def test_only_nominated_ready_pr_counts(self):
        r = run([pull(1), pull(2, draft=True), pull(3, state="closed"), pull(4, day="01"),
                 pull(9)], [review(n, f"LD{n:02d}") for n in range(1, 6)])
        self.assertEqual([c["reason"] for c in r["review_checks"]],
                         ["eligible", "draft", "closed", "stale", "missing"])
        rows = r["allocation"]["domains"]
        self.assertEqual([row["state"] for row in rows], ["allocated"] + ["seek_evidence"] * 7)
        self.assertTrue(rows[0]["evidence_ref"].endswith(f"/pull/1/commits/{1:040x}"))
        self.assertEqual(r["allocation"]["unused_minutes"], 15)
        self.assertNotIn("not used", str(r))

    def test_no_inference_without_nominations(self):
        r = run([pull(1)], [], 60)
        self.assertEqual(r["allocation"]["unused_minutes"], 60)
        self.assertEqual(r["review_checks"], [])

    def test_capacity_and_repeatability(self):
        p = [pull(2), pull(1)]
        v = [review(2, "LD02"), review(1, "LD01")]
        self.assertEqual(run(p, v, 15), run(p[::-1], v[::-1], 15))
        self.assertEqual(run(p, v, 15)["allocation"]["domains"][1]["state"],
                         "not_allocated_capacity")

    def test_no_foreign_or_future_observation(self):
        for invalid in [pull(1, repo="elsewhere/private"), pull(1, day="07")]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                run([invalid], [review(1, "LD01")])

    def test_duplicate_observation_or_nomination_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate PR observation"):
            run([pull(1), pull(1)], [])
        with self.assertRaisesRegex(ValueError, "duplicate review nomination"):
            run([pull(1)], [review(1, "LD01"), review(1, "LD02")])


if __name__ == "__main__":
    unittest.main()
