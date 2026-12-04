"""Tests only the file-local journal writer; no heartbeat, vault or dispatch."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import threading
import unittest

from muse_a0_handoff_orchestrator import sync_shared_brain_mandate


class MuseMemoryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.journal = Path(tmp.name) / "fixture.jsonl"

    def rows(self):
        return [json.loads(x) for x in self.journal.read_text().splitlines() if x.strip()]

    def test_missing_journal_is_not_created(self):
        self.assertEqual(sync_shared_brain_mandate(self.journal), 0)
        self.assertFalse(self.journal.exists())

    def test_replays_do_not_mutate_bytes(self):
        self.journal.touch()
        self.assertEqual(sync_shared_brain_mandate(self.journal), 3)
        original = self.journal.read_bytes()
        for _ in range(10):
            self.assertEqual(sync_shared_brain_mandate(self.journal), 0)
        self.assertEqual(self.journal.read_bytes(), original)

    def test_existing_differently_formatted_records_are_preserved(self):
        old = b' {"name" : "Muse_Browser_Agent", "type" : "entity"}\r\n'
        self.journal.write_bytes(old)
        self.assertEqual(sync_shared_brain_mandate(self.journal), 2)
        self.assertTrue(self.journal.read_bytes().startswith(old))
        self.assertEqual(len(self.rows()), 3)

    def test_partial_link_recovers_only_missing_independent_relation(self):
        old = (b'{"type":"entity","name":"Muse_Browser_Agent"}\n'
               b'{"relationType":"incarnated_by","to":"Muse_Browser_Agent","from":"A0_Amadeus","type":"relation"}')
        self.journal.write_bytes(old)
        self.assertEqual(sync_shared_brain_mandate(self.journal), 1)
        self.assertTrue(self.journal.read_bytes().startswith(old+b"\n"))
        self.assertEqual(self.rows()[-1]["relationType"], "operates_browser_autonomy")

    def test_corrupt_tail_fails_without_touching_bytes(self):
        old = b'{"type":"entity","name":"Unrelated"}\n{"type":"relation"'
        self.journal.write_bytes(old)
        with self.assertRaisesRegex(ValueError, "invalid at line 2"):
            sync_shared_brain_mandate(self.journal)
        self.assertEqual(self.journal.read_bytes(), old)

    @unittest.skipUnless(os.name == "posix", "contention replay verified on POSIX flock")
    def test_concurrent_writers_single_records(self):
        self.journal.touch()
        barrier = threading.Barrier(16)
        def writer(_):
            barrier.wait(timeout=10)
            return sync_shared_brain_mandate(self.journal)
        with ThreadPoolExecutor(max_workers=16) as pool:
            results = list(pool.map(writer, range(16)))
        self.assertEqual(sorted(results), [0]*15+[3])
        self.assertEqual(len(self.rows()), 3)
