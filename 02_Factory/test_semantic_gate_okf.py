"""Structural OKF checks use only the first, closed frontmatter block."""
from pathlib import Path
import tempfile
import unittest

from semantic_gate import verify_okf_frontmatter


class FrontmatterTests(unittest.TestCase):
    def check(self, contents, filename="concept.md"):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / filename
            path.write_bytes(contents)
            return verify_okf_frontmatter(path)

    def test_valid_line_endings(self):
        for nl in (b"\n", b"\r\n"):
            with self.subTest(nl=nl):
                self.assertEqual(self.check(nl.join((b"---", b"type: Project Context", b"---", b"# Body"))), [])

    def test_key_after_closing_marker_is_not_metadata(self):
        self.assertTrue(self.check(b"---\ntitle: Body only\n---\n\ntype: concept\n"))

    def test_missing_closing_marker(self):
        self.assertTrue(self.check(b"---\ntype: concept\n\n# Markdown body\n"))

    def test_long_metadata_block(self):
        self.assertEqual(self.check(b"---\n" + b"# note\n" * 35 + b"type: concept\n---\n"), [])

    def test_duplicate_top_level_type(self):
        self.assertTrue(self.check(b"---\ntype: Concept\ntype: Reference\n---\n"))

    def test_blank_type(self):
        for raw in (b"", b" # not a value"):
            with self.subTest(raw=raw):
                self.assertTrue(self.check(b"---\ntype:" + raw + b"\n---\n"))

    def test_nested_type_is_not_top_level(self):
        self.assertTrue(self.check(b"---\nmetadata:\n  type: Concept\n---\n"))

    def test_non_markdown_skip(self):
        self.assertEqual(self.check(b"not markdown", "notes.txt"), [])

    def test_missing_opening_marker(self):
        self.assertTrue(self.check(b"type: Concept\n---\n"))


if __name__ == "__main__":
    unittest.main()
