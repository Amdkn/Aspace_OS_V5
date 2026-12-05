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
