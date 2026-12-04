import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from factory_observation import read_archive, summarize


class ObservationTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / "fixture.sqlite"
        with sqlite3.connect(self.path) as db:
            db.executescript("""
            CREATE TABLE durable_workflows(wid TEXT PRIMARY KEY, status TEXT);
            CREATE TABLE durable_steps(wid TEXT, step_key TEXT, seq INTEGER, writer INTEGER,
              attempts INTEGER, status TEXT, worktree TEXT, output TEXT, PRIMARY KEY(wid, step_key));
            CREATE TABLE writer_locks(worktree TEXT PRIMARY KEY, holder_wid TEXT, holder_key TEXT);
            INSERT INTO durable_workflows VALUES ('private-workflow','running');
            INSERT INTO durable_steps VALUES
              ('private-workflow','a',1,1,1,'running','private-path','secret-payload'),
              ('private-workflow','b',2,1,2,'waiting for writer lock: private-path','private-path',NULL),
              ('private-workflow','c',3,0,0,'completed','private-path','fabricated evidence'),
              ('private-workflow','d',4,1,0,'queued','dangling-target',NULL),
              ('private-workflow','e',5,1,0,'queued','unused-target',NULL);
            INSERT INTO writer_locks VALUES
              ('private-path','private-workflow','a'),
              ('dangling-target','private-workflow','missing-step');
            """)

    def read(self):
        content = self.path.read_bytes()
        result = read_archive(self.path, hashlib.sha256(content).hexdigest())
        self.assertEqual(self.path.read_bytes(), content)
        return result

    def test_lock_join_and_signal_provenance(self):
        result = self.read()
        r = result["records"]
        self.assertEqual([x["corroborated_in_archive"]["writer_lock_relation"] for x in r],
            ["held_by_step", "held_by_other_step", "not_applicable", "unresolved_holder",
             "no_record_at_capture"])
        self.assertEqual(r[1]["corroborated_in_archive"]["holder_step"], r[0]["step"])
        self.assertEqual(r[2]["reported"]["step_state"], "completed")
        self.assertTrue(all(x["completion_verified"] is None for x in r))
        self.assertEqual(summarize(result)["verified_completions"], 0)
        self.assertEqual(result["execution_authority"], "none")

    def test_no_paths_ids_or_payloads_in_json(self):
        wire = json.dumps(self.read())
        for secret in ("private-workflow", "private-path", "secret-payload",
                       "missing-step", "fabricated evidence", "dangling-target"):
            self.assertNotIn(secret, wire)

    def test_wrong_digest_rejected(self):
        with self.assertRaisesRegex(ValueError, "digest"):
            read_archive(self.path, "0" * 64)

    def test_orphan_step_rejected(self):
        with sqlite3.connect(self.path) as db:
            db.execute("DELETE FROM durable_workflows")
        with self.assertRaisesRegex(ValueError, "orphan"):
            self.read()

    def test_ledger_unavailable_not_treated_as_no_locks(self):
        with sqlite3.connect(self.path) as db:
            db.execute("DROP TABLE writer_locks")
        with self.assertRaisesRegex(ValueError, "physical"):
            self.read()

    def test_repeat_is_identical(self):
        self.assertEqual(self.read(), self.read())


if __name__ == "__main__":
    unittest.main()
