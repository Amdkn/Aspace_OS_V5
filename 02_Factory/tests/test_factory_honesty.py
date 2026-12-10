"""Honnêteté de factory.ps1 : extrait les heredocs Python (marqueurs `# py:<nom>`) et les exécute
contre un SQLite temporaire. Aucune dépendance PowerShell."""
import json
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

PS1 = Path(__file__).resolve().parent.parent / "factory.ps1"
TEXT = PS1.read_text(encoding="utf-8")


def heredoc(name):
    m = re.search(r"# py:" + re.escape(name) + r"\b[^\n]*\n\s*@'\n(.*?)\n'@", TEXT, re.S)
    assert m, f"heredoc py:{name} introuvable dans factory.ps1"
    return m.group(1)


def init_sql():
    m = re.search(r"\$initSql = @'\n(.*?)\n'@", TEXT, re.S)
    return m.group(1)


def iso(dt):
    # 7 décimales + offset comme PowerShell "o"
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%f") + "0+00:00"


class FactoryHonesty(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.db = str(self.dir / "f.sqlite")
        self.py = lambda name, *args: self._run(name, *args)
        self._run_script("init", init_sql(), self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def _run_script(self, name, code, *args):
        f = self.dir / f"{name}.py"
        f.write_text(code, encoding="utf-8")
        r = subprocess.run([sys.executable, str(f), *map(str, args)], capture_output=True, text=True)
        return r

    def _run(self, name, *args):
        r = self._run_script(name, heredoc(name), self.db, *args)
        return r, (json.loads(r.stdout) if r.stdout.strip() else None)

    def now(self, delta=timedelta(0)):
        return iso(datetime.now(timezone.utc) + delta)

    def run_step(self, wid, req, wt="/wt", writer=1, now=None, ttl=6):
        return self._run("run", wid, req, "worker", "dsh", "faire X", writer, wt,
                         now or self.now(), "a,b", "a", ttl)[1]

    def q(self, sql, *a):
        return sqlite3.connect(self.db).execute(sql, a).fetchall()

    def test_run_is_queued_not_running_and_locks(self):
        out = self.run_step("w1", "r1")
        self.assertEqual(out["status"], "queued")
        self.assertFalse(out["executed"])
        self.assertTrue(out["writerLock"])
        st = self.q("SELECT status, output FROM durable_steps WHERE wid='w1'")[0]
        self.assertEqual(st[0], "queued")
        self.assertIn("non exécuté", st[1])
        self.assertEqual(len(self.q("SELECT * FROM writer_locks")), 1)

    def test_release_removes_lock(self):
        self.run_step("w1", "r1")
        _, out = self._run("release", "/wt", "w1", self.now())
        self.assertTrue(out["released"])
        self.assertEqual(self.q("SELECT * FROM writer_locks"), [])
        _, out = self._run("release", "/wt", "w1", self.now())
        self.assertFalse(out["released"])

    def test_release_other_wid_keeps_lock(self):
        self.run_step("w1", "r1")
        _, out = self._run("release", "/wt", "w2", self.now())
        self.assertFalse(out["released"])
        self.assertEqual(len(self.q("SELECT * FROM writer_locks")), 1)

    def test_fresh_foreign_lock_blocks(self):
        self.run_step("w1", "r1")
        out = self.run_step("w2", "r2")
        self.assertEqual(out["status"], "queued")
        self.assertFalse(out["writerLock"])
        self.assertEqual(self.q("SELECT holder_wid FROM writer_locks"), [("w1",)])

    def test_stale_lock_replaced(self):
        self.run_step("w1", "r1", now=self.now(-timedelta(hours=7)))
        out = self.run_step("w2", "r2")
        self.assertTrue(out["writerLock"])
        self.assertEqual(out["staleLockReplaced"], "w1/step-1")
        self.assertEqual(self.q("SELECT holder_wid FROM writer_locks"), [("w2",)])

    def test_chain_keeps_previous_unresolved_and_all_queued(self):
        chain = json.dumps([{"agent": "scout", "task": "a"}, {"agent": "worker", "task": "suite {previous}"}])
        _, out = self._run("chain", "w3", "r3", chain, "dsh", "/wt", self.now(), "a,b", "a")
        self.assertEqual(out["status"], "queued")
        rows = self.q("SELECT status, task, output FROM durable_steps WHERE wid='w3' ORDER BY seq")
        self.assertEqual([r[0] for r in rows], ["queued", "queued"])
        self.assertIn("{previous}", rows[1][1])
        self.assertNotIn("Output of", rows[1][1])
        self.assertEqual(self.q("SELECT status FROM durable_workflows WHERE wid='w3'"), [("queued",)])

    def test_send_is_stored_not_delivered(self):
        self.run_step("w1", "r1")
        _, out = self._run("send", "w1/step-1", "steer", "hello", self.now())
        self.assertTrue(out["queued"])
        self.assertFalse(out["delivered"])

    def test_send_unknown_step_fails(self):
        r, out = self._run("send", "nope/step-1", "steer", "hello", self.now())
        self.assertEqual(r.returncode, 1)
        self.assertFalse(out["queued"])

    def test_resume_does_not_flip_status(self):
        self.run_step("w1", "r1")
        _, out = self._run("resume", "", self.now())
        self.assertFalse(out["resumed"])
        self.assertEqual(len(out["pendingSteps"]), 1)
        self.assertEqual(self.q("SELECT status FROM durable_steps"), [("queued",)])
        self.assertEqual(self.q("SELECT status FROM durable_workflows"), [("queued",)])


if __name__ == "__main__":
    unittest.main()
