from concurrent.futures import ThreadPoolExecutor
import contextlib
import hashlib
import io
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import dispatch  # noqa: E402
import receipt  # noqa: E402
import verify_dispatch_bundle  # noqa: E402

FAKE = "import sys,pathlib,time\nwt=pathlib.Path(sys.argv[1])\nmode=sys.argv[2]\n" \
       "if mode=='sleep':\n    time.sleep(60)\n" \
       "if mode!='noop':\n    (wt/'hello.txt').write_text('modifié par '+sys.argv[3]+'\\n')\n" \
       "sys.exit(3 if mode=='fail' else 0)\n"

DDL = """CREATE TABLE durable_workflows (wid TEXT PRIMARY KEY, request_id TEXT UNIQUE, owner_kind TEXT, owner_id TEXT, mode TEXT, status TEXT, model_pool TEXT, active_model TEXT, labels TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE durable_steps (wid TEXT, step_key TEXT, seq INTEGER, agent TEXT, harness TEXT, task TEXT, writer INTEGER, worktree TEXT, hc_address TEXT, status TEXT, replay_policy TEXT, output TEXT, steers_json TEXT, attempts INTEGER, updated_at TEXT, PRIMARY KEY (wid, step_key));"""


def sh(*a, cwd=None):
    subprocess.run(a, cwd=cwd, check=True, capture_output=True)


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        t = Path(self._tmp.name)
        self.repo, self.jobs, self.db = t / "repo", t / "jobs", t / "factory.sqlite"
        self.repo.mkdir()
        sh("git", "init", "-q", cwd=self.repo)
        sh("git", "config", "user.email", "t@t", cwd=self.repo)
        sh("git", "config", "user.name", "t", cwd=self.repo)
        (self.repo / "hello.txt").write_text("origine\n")
        sh("git", "add", "-A", cwd=self.repo)
        sh("git", "commit", "-q", "-m", "init", cwd=self.repo)
        self.fake = t / "fake_agent.py"
        self.fake.write_text(FAKE)

    def ex(self, mode="edit", **kw):
        d = {"cmd": [sys.executable, str(self.fake), "{worktree}", mode, "{prompt}"], "cwd": "{worktree}", "timeout_s": 30}
        d.update(kw)
        return d

    def run_d(self, agents, executors, verify=("python -c \"import sys; sys.exit(0)\"",), **kw):
        return dispatch.run_dispatch(agents, "mandat de test", list(verify), self.repo, executors=executors,
                                     jobs_dir=self.jobs, db_path=self.db, **kw)

    def test_verified_real_process_diff_and_check(self):
        sqlite3.connect(self.db).executescript(DDL)
        out = self.run_d(["fake"], {"fake": self.ex()},
                         verify=["python -c \"import pathlib,sys; sys.exit(0 if 'modifié' in pathlib.Path('hello.txt').read_text(encoding='utf-8') else 1)\""])
        r = out["results"][0]
        self.assertEqual(r["verdict"], "verified", r)
        self.assertEqual(out["acceptable"], ["fake"])
        self.assertIsInstance(r["pid"], int)
        self.assertGreater(r["diff_bytes"], 0)
        jd = Path(r["job_dir"])
        rc = json.loads((jd / "receipt.json").read_text(encoding="utf-8"))
        self.assertEqual(receipt.validate(rc), [])
        self.assertEqual(rc["verdict"], "verified")
        self.assertEqual(len(rc["diff_sha256"]), 64)
        self.assertIn("modifié", (jd / "diff.patch").read_text(encoding="utf-8"))
        self.assertTrue((jd / "agent.log").exists())
        self.assertTrue(Path(r["worktree"]).exists())  # vérifié : worktree conservé
        # journal durable : statut final + PID consigné
        row = sqlite3.connect(self.db).execute("SELECT status, output, worktree FROM durable_steps WHERE wid=?", (out["wid"],)).fetchone()
        self.assertEqual(row[0], "done")
        self.assertIn("verdict=verified", row[1])
        self.assertEqual(row[2], r["worktree"])
        self.assertIn(".worktrees/", (self.repo / ".gitignore").read_text())

    def test_same_workflow_id_is_reserved_once_under_concurrency(self):
        with sqlite3.connect(self.db) as db:
            db.executescript(DDL)
        wid = "same-workflow"
        ex = {"fake": self.ex()}

        def submit(_):
            try:
                return self.run_d(["fake"], ex, wid=wid)
            except ValueError as exc:
                self.assertIn("déjà réservé", str(exc))
                return None

        with ThreadPoolExecutor(max_workers=4) as pool:
            outputs = [r for r in pool.map(submit, range(4)) if r is not None]
        self.assertEqual(len(outputs), 1)
        self.assertEqual(outputs[0]["acceptable"], ["fake"])
        paths = list((self.jobs / wid / "fake").glob("*"))
        before = {p.name: p.read_bytes() for p in paths}
        self.assertIn("receipt.json", before)
        self.assertIsNone(submit(4))
        self.assertEqual({p.name: p.read_bytes() for p in paths}, before)
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("SELECT status, attempts FROM durable_steps WHERE wid=?", (wid,)
                                        ).fetchall(), [("done", 1)])

    def test_partial_claim_is_not_replayed_and_dry_run_does_not_reserve(self):
        ex = {"fake": self.ex()}
        wid = "partial-run"
        dry = self.run_d(["fake"], ex, wid=wid, dry_run=True)
        self.assertTrue(dry["dry_run"])
        job = self.jobs / wid
        self.assertFalse(job.exists())
        job.mkdir(parents=True)  # Reserved, interrupted before any evidence.
        with self.assertRaisesRegex(ValueError, "déjà réservé"):
            self.run_d(["fake"], ex, wid=wid)
        self.assertEqual(list(job.iterdir()), [])
        self.assertFalse((self.repo / ".gitignore").exists())

    def test_inspect_wid_reconciles_completed_partial_and_missing_without_running(self):
        def inspect(wid):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(dispatch.main(["--inspect-wid", wid], jobs_dir=self.jobs), 0)
            return json.loads(out.getvalue())

        self.assertEqual(inspect("missing")["reservation"], "not_observed")
        self.assertFalse(self.jobs.exists())
        (self.jobs / "incomplete").mkdir(parents=True)
        self.assertEqual(inspect("incomplete")["agents"], [])
        self.assertEqual(inspect("incomplete")["reservation"], "observed")
        self.run_d(["fake"], {"fake": self.ex()}, wid="prior")
        directory = self.jobs / "prior" / "fake"
        before = {p.name: p.read_bytes() for p in directory.iterdir()}
        result = inspect("prior")
        self.assertEqual(result["agents"], [{
            "agent": "fake", "receipt_present": True, "result_present": True}])
        self.assertFalse(result["verified"])
        self.assertEqual({p.name: p.read_bytes() for p in directory.iterdir()}, before)

    def test_bundle_readback_rejects_corruption_and_never_reexecutes_checks(self):
        out = self.run_d(["fake"], {"fake": self.ex()})
        jd = Path(out["results"][0]["job_dir"])
        saved = hashlib.sha256((jd / "receipt.json").read_bytes()).hexdigest()
        cli = Path(verify_dispatch_bundle.__file__)
        cmd = [sys.executable, str(cli), str(jd), "--expected-receipt-sha256", saved]
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        answer = json.loads(result.stdout)
        self.assertEqual(answer["check_logs_verified"], 1)
        self.assertEqual(answer["commands_executed"], 0)
        for name in ("diff.patch", "check-1.log", "receipt.json"):
            p = jd / name
            original = p.read_bytes()
            p.write_bytes(original + b"x")
            bad = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(bad.returncode, 2, bad.stdout)
            self.assertEqual(bad.stdout, "")
            p.write_bytes(original)
        (jd / "check-1.log").unlink()
        with self.assertRaisesRegex(ValueError, "regular file required"):
            verify_dispatch_bundle.verify(jd, saved)

    def test_untracked_new_file_in_diff(self):
        (self.fake.parent / "new.py").write_text(
            "import sys,pathlib\npathlib.Path(sys.argv[1],'nouveau.txt').write_text('x')\n")
        ex = {"cmd": [sys.executable, str(self.fake.parent / "new.py"), "{worktree}"], "timeout_s": 30}
        out = self.run_d(["n"], {"n": ex})
        self.assertIn("nouveau.txt", (Path(out["results"][0]["job_dir"]) / "diff.patch").read_text())

    def test_rejected_when_check_fails(self):
        out = self.run_d(["fake"], {"fake": self.ex()}, verify=["python -c \"import sys; sys.exit(7)\""])
        r = out["results"][0]
        self.assertEqual(r["verdict"], "rejected")
        self.assertEqual(r["failing_checks"], ["verify-1"])
        self.assertEqual(out["acceptable"], [])
        self.assertFalse(Path(r["worktree"]).exists())  # rejeté : worktree retiré
        self.assertTrue((Path(r["job_dir"]) / "diff.patch").exists())  # diff conservé
        self.assertTrue(subprocess.run(["git", "-C", str(self.repo), "rev-parse", "--verify", r["branch"]], capture_output=True).returncode == 0)

    def test_worktree_drift_before_next_check_rejects_and_preserves_both_diffs(self):
        sqlite3.connect(self.db).executescript(DDL)
        out = self.run_d(["fake"], {"fake": self.ex()}, verify=[
            "python -c \"import pathlib; pathlib.Path('hello.txt').write_text('check changed output')\"",
            "python -c \"import pathlib; pathlib.Path('second-check-ran').touch()\"",
        ], keep_worktree=True)
        result = out["results"][0]
        self.assertEqual(result["verdict"], "rejected")
        self.assertEqual(out["acceptable"], [])
        self.assertIn("diff modifié", result["reason"])
        self.assertEqual(result["checks_run"], 1)
        worktree = Path(result["worktree"])
        self.assertFalse((worktree / "second-check-ran").exists())
        job_dir = Path(result["job_dir"])
        initial = (job_dir / "diff.patch").read_bytes()
        changed = (job_dir / "diff.after-check.patch").read_bytes()
        self.assertIn(b"check changed output", changed)
        self.assertNotIn(b"check changed output", initial)
        recorded = json.loads((job_dir / "receipt.json").read_text(encoding="utf-8"))
        self.assertEqual(recorded["diff_sha256"], dispatch.sha256_bytes(initial))
        self.assertEqual(recorded["checks"][0]["exit_code"], 0)
        self.assertEqual(receipt.validate(recorded), [])
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute("select status from durable_workflows").fetchone()[0], "failed")

    def test_keep_worktree_on_rejected(self):
        out = self.run_d(["fake"], {"fake": self.ex()}, verify=["python -c \"import sys; sys.exit(1)\""], keep_worktree=True)
        self.assertTrue(Path(out["results"][0]["worktree"]).exists())

    def test_rejected_empty_diff_or_agent_failure(self):
        out = self.run_d(["noop", "bad"], {"noop": self.ex("noop"), "bad": self.ex("fail")})
        by = {r["agent"]: r for r in out["results"]}
        self.assertEqual(by["noop"]["verdict"], "rejected")
        self.assertIn("diff vide", by["noop"]["reason"])
        self.assertIsNone(by["noop"]["diff_sha256"])
        self.assertEqual(by["bad"]["verdict"], "rejected")
        self.assertEqual(by["bad"]["exit_code"], 3)

    def test_missing_binary(self):
        out = self.run_d(["ghost"], {"ghost": {"cmd": ["binaire-inexistant-xyz", "{prompt}"], "timeout_s": 5}})
        r = out["results"][0]
        self.assertEqual(r["verdict"], "rejected")
        self.assertIn("exécuteur introuvable: binaire-inexistant-xyz", r["reason"])
        self.assertFalse(r["launched"])
        self.assertIsNone(r["pid"])
        rc = json.loads((Path(r["job_dir"]) / "receipt.json").read_text(encoding="utf-8"))
        self.assertEqual(rc["checks"], [])  # rien n'a tourné : le reçu le dit
        self.assertEqual(rc["verdict"], "rejected")

    def test_refuses_without_verify(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = dispatch.main(["--agent", "x", "--task", "t", "--repo", str(self.repo)],
                                 executors={"x": self.ex()}, jobs_dir=self.jobs, db_path=self.db)
        self.assertEqual(code, 2)
        self.assertIn("--verify", err.getvalue())
        self.assertFalse(self.jobs.exists())
        self.assertFalse((self.repo / ".worktrees").exists())

    def test_two_agents_parallel_own_worktrees(self):
        out = self.run_d(["a", "b"], {"a": self.ex(), "b": self.ex()})
        wts = {r["worktree"] for r in out["results"]}
        self.assertEqual(len(wts), 2)
        self.assertEqual(sorted(out["acceptable"]), ["a", "b"])
        pids = {r["pid"] for r in out["results"]}
        self.assertEqual(len(pids), 2)
        self.assertEqual(len({r["branch"] for r in out["results"]}), 2)

    def test_dry_run_creates_nothing(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = dispatch.main(["--agent", "a", "--task", "t", "--dry-run", "--repo", str(self.repo)],
                                 executors={"a": self.ex()}, jobs_dir=self.jobs, db_path=self.db)
        self.assertEqual(code, 0)
        data = json.loads(out.getvalue())
        self.assertTrue(data["dry_run"])
        self.assertIn("argv", data["plan"][0])
        self.assertFalse(self.jobs.exists())
        self.assertFalse((self.repo / ".worktrees").exists())
        self.assertFalse((self.repo / ".gitignore").exists())
        self.assertFalse(self.db.exists())

    def test_timeout_kills_and_rejects(self):
        import time
        t0 = time.time()
        out = self.run_d(["slow"], {"slow": self.ex("sleep")}, timeout=1)
        self.assertLess(time.time() - t0, 20)
        r = out["results"][0]
        self.assertTrue(r["timed_out"])
        self.assertEqual(r["verdict"], "rejected")
        self.assertIn("timeout", r["reason"])

    def test_workflow_status_aggregates_all_steps_in_any_completion_order(self):
        with sqlite3.connect(self.db) as con:
            con.executescript(DDL)
            cases = (
                (("failed", "done"), "failed"),
                (("done", "failed"), "failed"),
                (("done", "done"), "done"),
                (("failed", "failed"), "failed"),
            )
            for index, (step_states, expected) in enumerate(cases):
                with self.subTest(step_states=step_states):
                    wid = f"aggregate-{index}"
                    led = dispatch.Ledger(self.db, wid, "synthetic test")
                    led.queued(1, "first", "test-wt-1")
                    led.queued(2, "second", "test-wt-2")
                    def workflow_status():
                        return con.execute("SELECT status FROM durable_workflows WHERE wid=?",
                                           (wid,)).fetchone()[0]
                    self.assertEqual(workflow_status(), "queued")
                    led.update("first", "running", "started")
                    self.assertEqual(workflow_status(), "running")
                    led.update("first", step_states[0], "first finished")
                    intermediate = workflow_status()
                    led.update("second", step_states[1], "second finished")
                    self.assertEqual((intermediate, workflow_status()), ("running", expected))

    def test_default_config_executors(self):
        ex = dispatch.load_executors()
        for name in ("codex", "gemini"):
            self.assertIn(name, ex)
            joined = " ".join(ex[name]["cmd"])
            self.assertIn("{prompt}", joined)
        self.assertIn("{worktree}", " ".join(ex["codex"]["cmd"]))


if __name__ == "__main__":
    unittest.main()
