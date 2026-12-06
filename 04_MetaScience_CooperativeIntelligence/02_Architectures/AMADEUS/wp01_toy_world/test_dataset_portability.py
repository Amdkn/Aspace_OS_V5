import builtins
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dataset import generate


class TestPortableDataset(unittest.TestCase):
    def test_platform_newline_cannot_change_published_bytes(self):
        real_open = builtins.open

        def windows_default_open(path, mode="r", *args, **kwargs):
            if mode == "w" and kwargs.get("newline") is None:
                kwargs["newline"] = "\r\n"
            return real_open(path, mode, *args, **kwargs)

        with tempfile.TemporaryDirectory() as linux, tempfile.TemporaryDirectory() as windows:
            normal = generate(linux)
            with patch("builtins.open", side_effect=windows_default_open):
                simulated = generate(windows)
            self.assertEqual(simulated, normal)
            for name in ["train.jsonl", "validation.jsonl", "test.jsonl", "manifest.json"]:
                self.assertEqual((Path(linux) / name).read_bytes(), (Path(windows) / name).read_bytes())

    def test_invalid_counts_leave_existing_dataset_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            generate(tmp, {"train": 2, "validation": 1, "test": 1})
            directory = Path(tmp)
            before = {p.name: p.read_bytes() for p in directory.iterdir()}
            for counts in (
                {},
                {"train": 1, "validation": 1},
                {"train": 1, "validation": 1, "test": 1, "typo": 1},
                {"train": 1, "validation": 1, "test": 0},
                {"train": 1, "validation": 1, "test": -1},
                {"train": 1, "validation": 1, "test": 16},
                {"train": 1, "validation": 1, "test": True},
            ):
                with self.subTest(counts=counts):
                    with self.assertRaises(ValueError):
                        generate(tmp, counts)
                    self.assertEqual({p.name: p.read_bytes() for p in directory.iterdir()}, before)
