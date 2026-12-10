import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import semantic_gate as g  # noqa: E402

# 36 car. non répétitifs, assemblés à l'exécution (jamais littéral dans le source ni le .pyc)
REAL = "".join(["ghp", "_", "Ab3dE6gH9jK2mN5p", "Q8sT1vW4yZ7bC0eF3hJ6"])


class PlaceholderTests(unittest.TestCase):
    def test_word_test_on_line_no_longer_exempts(self):
        self.assertTrue(g.real_secret_in(f'token = "{REAL}"  # test run'))

    def test_placeholder_values_exempt(self):
        self.assertFalse(g.real_secret_in("ghp_" + "x" * 36))
        self.assertFalse(g.real_secret_in("ghp_" + "a" * 36))
        self.assertFalse(g.real_secret_in("ghp_EXAMPLE" + "A1" * 15))
        self.assertFalse(g.real_secret_in("ghp_<your-token-here-0123456789abcdefghij>"))

    def test_forkable_not_excluded_and_size_cap(self):
        self.assertNotIn("01_Forkable", g.EXCLUDE_DIRS)
        self.assertEqual(g.MAX_AGENT_DOC_LINES, 60)


if __name__ == "__main__":
    unittest.main()
