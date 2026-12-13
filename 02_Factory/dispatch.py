#!/usr/bin/env python3
"""Dispatcher réel de la Factory : confie un mandat à des agents CLI (Codex, Gemini...),
chacun dans son worktree git isolé, et n'accepte rien sans vérifications indépendantes.

Stdlib seule, multiplateforme. Honnêteté : si quelque chose n'a pas tourné, le reçu le dit.
Verdict « verified » uniquement si : exit agent == 0, diff non vide, >= 1 check, tous les checks == 0.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

FACTORY = Path(__file__).resolve().parent
REPO_ROOT = FACTORY.parent
sys.path.insert(0, str(FACTORY))
import receipt as receipt_mod  # noqa: E402

DEFAULT_TIMEOUT = 1800
_db_lock = threading.Lock()


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def now_iso() -> str:
    return datetime.now().astimezone().isoformat()


def load_executors(config_path=None) -> dict:
    p = Path(config_path) if config_path else FACTORY / "config.json"
    with open(p, encoding="utf-8") as f:
        ex = json.load(f).get("executors", {})
    return {k: v for k, v in ex.items() if isinstance(v, dict) and "cmd" in v}


def render_argv(cfg: dict, prompt: str, worktree: str) -> list:
    return [a.replace("{prompt}", prompt).replace("{worktree}", worktree) for a in cfg["cmd"]]


def resolve_binary(name: str):
    """Chemin absolu du binaire (gère les shims .cmd sous Windows) ou None."""
    return shutil.which(name)


def git(repo, *args, check=True, text=True):
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=text)
    if check and r.returncode != 0:
        err = r.stderr if text else r.stderr.decode("utf-8", "replace")
        raise RuntimeError(f"git {' '.join(args)} a échoué: {err.strip()}")
    return r


def ensure_gitignore(repo: Path):
    gi = repo / ".gitignore"
    txt = gi.read_text(encoding="utf-8") if gi.exists() else ""
    if ".worktrees/" not in [l.strip() for l in txt.splitlines()]:
        with open(gi, "a", encoding="utf-8", newline="\n") as f:
            f.write(("" if txt.endswith("\n") or not txt else "\n") + ".worktrees/\n")


# ---------- Journal durable (optionnel) ----------
class Ledger:
    """Écrit dans durable_steps (colonnes de factory.ps1). Silencieux si DB/table absente."""

    def __init__(self, db_path, wid, task):
        self.db, self.wid, self.task = db_path, wid, task
        self.ok = False
        if db_path and Path(db_path).exists():
            try:
                con = sqlite3.connect(str(db_path))
                self.ok = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='durable_steps'").fetchone() is not None
                self.has_wf = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='durable_workflows'").fetchone() is not None
                con.close()
            except sqlite3.Error:
                self.ok = False

    def _run(self, fn):
        if not self.ok:
            return
        with _db_lock:
            try:
                con = sqlite3.connect(str(self.db), timeout=10)
                fn(con)
                con.commit()
                con.close()
            except sqlite3.Error:
                pass  # journal best-effort : ne jamais casser le dispatch

    def queued(self, seq, agent, worktree):
        def f(con):
            n = now_iso()
            if self.has_wf:
                con.execute("INSERT OR IGNORE INTO durable_workflows VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                            (self.wid, f"req-{self.wid}", "conversation", "main", "dispatch", "queued", "", "", self.task[:60], n, n))
            con.execute("INSERT OR REPLACE INTO durable_steps VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (self.wid, agent, seq, agent, agent, self.task, 1, worktree, "", "queued", "safe",
                         "Intention enregistrée avant exécution (dispatch.py).", "[]", 1, n))
        self._run(f)

    def update(self, agent, status, output):
        def f(con):
            n = now_iso()
            con.execute("UPDATE durable_steps SET status=?, output=?, updated_at=? WHERE wid=? AND step_key=?",
                        (status, output, n, self.wid, agent))
            if self.has_wf:
                statuses = {row[0] for row in con.execute(
                    "SELECT DISTINCT status FROM durable_steps WHERE wid=?", (self.wid,)
                )}
                # Aggregate in the same SQLite transaction as the step update.
                if statuses == {"done"}:
                    workflow_status = "done"
                elif statuses == {"queued"}:
                    workflow_status = "queued"
                elif statuses and statuses <= {"done", "failed"}:
                    workflow_status = "failed"
                else:
                    workflow_status = "running"
                con.execute("UPDATE durable_workflows SET status=?, updated_at=? WHERE wid=?",
                            (workflow_status, n, self.wid))
        self._run(f)


# ---------- Exécution ----------
def kill_tree(proc):
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        pass
    try:
        proc.kill()
    except OSError:
        pass


def run_agent(job: dict) -> dict:
    """Lance l'exécuteur réel. Retourne pid, exit_code (None si timeout/non lancé), timed_out, error."""
    cfg, wt, outdir = job["cfg"], job["worktree"], job["outdir"]
    argv = render_argv(cfg, job["task"], str(wt))
    binary = resolve_binary(argv[0])
    if binary is None:
        return {"launched": False, "pid": None, "exit_code": None, "timed_out": False,
                "error": f"exécuteur introuvable: {argv[0]}", "argv": argv}
    argv[0] = binary
    env = dict(os.environ)
    env.update({k: str(v) for k, v in (cfg.get("env") or {}).items()})
    cwd = cfg.get("cwd", "{worktree}").replace("{worktree}", str(wt))
    kw = {"start_new_session": True} if os.name != "nt" else {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
    with open(outdir / "agent.log", "wb") as log:
        try:
            proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, **kw)
        except OSError as e:
            return {"launched": False, "pid": None, "exit_code": None, "timed_out": False,
                    "error": f"lancement impossible: {e}", "argv": argv}
        job["ledger"].update(job["agent"], "running", f"pid={proc.pid}")
        job["pid"] = proc.pid
        timed_out = False
        try:
            proc.wait(timeout=job["timeout"])
        except subprocess.TimeoutExpired:
            timed_out = True
            kill_tree(proc)
            proc.wait()
    return {"launched": True, "pid": proc.pid, "exit_code": None if timed_out else proc.returncode,
            "timed_out": timed_out, "error": None, "argv": argv}


def snapshot_diff(wt: Path, base_sha: str) -> bytes:
    git(wt, "add", "-A", "-N")
    return git(wt, "diff", "--binary", base_sha, text=False).stdout


def collect_diff(wt: Path, base_sha: str, outdir: Path):
    data = snapshot_diff(wt, base_sha)
    (outdir / "diff.patch").write_bytes(data)
    return len(data), (sha256_bytes(data) if data else None)


def run_checks(verifies, wt: Path, outdir: Path, timeout, base_sha: str, expected_sha):
    checks = []
    for i, cmd in enumerate(verifies, 1):
        try:
            r = subprocess.run(cmd, shell=True, cwd=str(wt), stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
            code, out = r.returncode, r.stdout
        except subprocess.TimeoutExpired as e:
            code, out = 124, (e.stdout or b"") + b"\n[dispatch] timeout du check\n"
        (outdir / f"check-{i}.log").write_bytes(out)
        checks.append({"name": f"verify-{i}", "command": cmd, "exit_code": code, "output_sha256": sha256_bytes(out)})
        post = snapshot_diff(wt, base_sha)
        if (sha256_bytes(post) if post else None) != expected_sha:
            (outdir / "diff.after-check.patch").write_bytes(post)
            return checks, f"diff modifié pendant verify-{i} : le reçu ne peut pas vérifier ce résultat"
    return checks, None


def process_agent(job: dict) -> dict:
    agent, wt, outdir = job["agent"], job["worktree"], job["outdir"]
    led = job["ledger"]
    res = run_agent(job)
    diff_size, diff_sha, checks, check_drift = 0, None, [], None
    if res["launched"]:
        diff_size, diff_sha = collect_diff(wt, job["base_sha"], outdir)
        checks, check_drift = run_checks(job["verify"], wt, outdir, job["timeout"], job["base_sha"], diff_sha)
    # Verdict : jamais « verified » sans preuve.
    reason = None
    if not res["launched"]:
        reason = res["error"]
    elif res["timed_out"]:
        reason = f"timeout après {job['timeout']}s (processus tué)"
    elif res["exit_code"] != 0:
        reason = f"l'agent a quitté avec le code {res['exit_code']}"
    elif check_drift:
        reason = check_drift
    elif diff_sha is None:
        reason = "diff vide : l'agent n'a rien modifié"
    elif not checks:
        reason = "aucun check exécuté"
    else:
        bad = [c["name"] for c in checks if c["exit_code"] != 0]
        if bad:
            reason = "checks en échec: " + ", ".join(bad)
    verdict = "rejected" if reason else "verified"
    rc = {
        "task_id": job["wid"], "request_id": f"req-{job['wid']}", "agent": agent, "harness": agent,
        "model": job["cfg"].get("model") or "inconnu (non relevé)",
        "inputs_sha256": sha256_bytes(json.dumps({"task": job["task"], "verify": job["verify"],
                                                  "base": job["base_sha"], "cmd": job["cfg"]["cmd"]},
                                                 sort_keys=True, ensure_ascii=False).encode("utf-8")),
        "diff_sha256": diff_sha, "checks": checks, "verdict": verdict,
        "cost": {"usd": None, "tokens": None}, "created_at": now_iso(),
    }
    errs = receipt_mod.validate(rc)
    if errs:
        rc["verdict"], verdict = "rejected", "rejected"
        reason = (reason + " ; " if reason else "") + "reçu invalide: " + "; ".join(errs)
        errs2 = receipt_mod.validate(rc)
        if errs2:
            reason += " (toujours invalide)"
    (outdir / "receipt.json").write_text(json.dumps(rc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    keep = job["keep_worktree"] or verdict == "verified"
    removed = False
    if not keep and wt.exists():
        r = git(job["repo"], "worktree", "remove", "--force", str(wt), check=False)
        removed = r.returncode == 0
    result = {
        "agent": agent, "verdict": verdict, "reason": reason, "launched": res["launched"], "pid": res["pid"],
        "exit_code": res["exit_code"], "timed_out": res["timed_out"], "argv": res["argv"],
        "diff_bytes": diff_size, "diff_sha256": diff_sha,
        "failing_checks": [c["name"] for c in checks if c["exit_code"] != 0],
        "checks_run": len(checks), "worktree": str(wt), "worktree_removed": removed,
        "branch": job["branch"], "job_dir": str(outdir),
    }
    (outdir / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    led.update(agent, "done" if verdict == "verified" else "failed",
               f"exit={res['exit_code']} verdict={verdict}" + (f" ({reason})" if reason else ""))
    return result


def new_wid():
    return "dsp-" + datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]


def validate_wid(wid):
    if not isinstance(wid, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,119}", wid):
        raise ValueError("identifiant de dispatch invalide")
    return wid


def inspect_dispatch(wid, jobs_dir):
    """Observe evidence presence after interruption, without replay or proof claims."""
    root = Path(jobs_dir) / validate_wid(wid)
    if root.is_symlink() or (root.exists() and not root.is_dir()):
        raise ValueError("dossier de dispatch non valide")
    if not root.exists():
        return {"wid": wid, "reservation": "not_observed", "agents": [], "verified": False}

    def present(path):
        return not path.is_symlink() and path.is_file()

    agents = [
        {"agent": entry.name, "receipt_present": present(entry / "receipt.json"),
         "result_present": present(entry / "result.json")}
        for entry in sorted(root.iterdir()) if not entry.is_symlink() and entry.is_dir()
    ]
    return {"wid": wid, "reservation": "observed", "agents": agents, "verified": False}


def run_dispatch(agents, task, verify, repo, base="HEAD", timeout=None, keep_worktree=False,
                 dry_run=False, executors=None, jobs_dir=None, db_path=None, wid=None):
    repo = Path(repo).resolve()
    executors = executors if executors is not None else load_executors()
    jobs_dir = Path(jobs_dir) if jobs_dir else FACTORY / "jobs"
    db_path = db_path if db_path is not None else FACTORY / "factory.sqlite"
    wid = validate_wid(new_wid() if wid is None else wid)
    if len(agents) != len(set(agents)):
        raise ValueError("un agent ne peut être déclaré deux fois dans le même dispatch")
    unknown = [a for a in agents if a not in executors]
    if unknown:
        raise ValueError("agent(s) sans exécuteur dans config.json: " + ", ".join(unknown))
    plan = []
    for i, a in enumerate(agents, 1):
        wt = repo / ".worktrees" / f"{wid}-{a}"
        argv = render_argv(executors[a], task, str(wt))
        plan.append({"agent": a, "argv": argv, "binary": resolve_binary(argv[0]), "worktree": str(wt),
                     "branch": f"dispatch/{wid}-{a}", "job_dir": str(jobs_dir / wid / a)})
    if dry_run:
        return {"dry_run": True, "wid": wid, "plan": plan, "created": False}
    base_sha = git(repo, "rev-parse", "--verify", base + "^{commit}").stdout.strip()
    # The job directory is the claim. Keep it after any partial failure: a
    # restart must reconcile the prior dispatch, not overwrite its evidence.
    try:
        (jobs_dir / wid).mkdir(parents=True, exist_ok=False)
    except FileExistsError as exc:
        raise ValueError(f"dispatch {wid} déjà réservé ; vérifier l'exécution existante") from exc
    ensure_gitignore(repo)
    ledger = Ledger(db_path, wid, task)
    jobs = []
    for i, p in enumerate(plan, 1):  # séquentiel : git worktree add n'est pas sûr en concurrence
        outdir = Path(p["job_dir"])
        outdir.mkdir(parents=True, exist_ok=True)
        ledger.queued(i, p["agent"], p["worktree"])
        git(repo, "worktree", "add", "-b", p["branch"], p["worktree"], base_sha)
        cfg = executors[p["agent"]]
        t = timeout if timeout is not None else cfg.get("timeout_s", DEFAULT_TIMEOUT)
        jobs.append({"agent": p["agent"], "cfg": cfg, "task": task, "verify": list(verify), "repo": repo,
                     "worktree": Path(p["worktree"]), "branch": p["branch"], "outdir": outdir, "wid": wid,
                     "base_sha": base_sha, "timeout": t, "keep_worktree": keep_worktree, "ledger": ledger})
    results = [None] * len(jobs)

    def work(i):
        try:
            results[i] = process_agent(jobs[i])
        except Exception as e:  # noqa: BLE001 — jamais de faux succès
            j = jobs[i]
            ledger.update(j["agent"], "failed", f"erreur dispatch: {e}")
            results[i] = {"agent": j["agent"], "verdict": "rejected", "reason": f"erreur dispatch: {e}",
                          "launched": False, "pid": None, "exit_code": None, "diff_bytes": 0,
                          "failing_checks": [], "worktree": str(j["worktree"]), "branch": j["branch"]}

    threads = [threading.Thread(target=work, args=(i,)) for i in range(len(jobs))]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return {"dry_run": False, "wid": wid, "base": base_sha, "results": results,
            "acceptable": [r["agent"] for r in results if r["verdict"] == "verified"]}


def main(argv=None, **kw):
    ap = argparse.ArgumentParser(description="Dispatcher réel : agents CLI en worktrees isolés + vérifications indépendantes.")
    ap.add_argument("--agent", action="append", help="exécuteur de config.json (répétable)")
    ap.add_argument("--task", help="mandat transmis à l'agent")
    ap.add_argument("--verify", action="append", default=[], help="commande de vérification (répétable, obligatoire)")
    ap.add_argument("--repo", default=str(REPO_ROOT))
    ap.add_argument("--base", default="HEAD")
    ap.add_argument("--wid", help="identifiant stable de reprise ; ne rejoue pas un dispatch réservé")
    ap.add_argument("--timeout", type=float, default=None, help=f"secondes (défaut: timeout_s de l'exécuteur, sinon {DEFAULT_TIMEOUT})")
    ap.add_argument("--keep-worktree", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--inspect-wid", help="lire une réservation et ses fichiers, sans relancer")
    a = ap.parse_args(argv)
    if a.inspect_wid is not None:
        if a.agent or a.task is not None or a.verify or a.wid is not None or a.dry_run:
            ap.error("--inspect-wid ne se combine pas avec un lancement")
        try:
            state = inspect_dispatch(a.inspect_wid, kw.get("jobs_dir") or FACTORY / "jobs")
        except (OSError, ValueError) as exc:
            ap.error(str(exc))
        print(json.dumps(state, sort_keys=True))
        return 0
    if not a.agent or a.task is None:
        ap.error("--agent et --task sont requis pour lancer")
    if not a.verify and not a.dry_run:
        print("Refus : aucun --verify. Sans vérification indépendante, rien ne peut être « verified ».", file=sys.stderr)
        return 2
    try:
        if a.wid is not None:
            kw["wid"] = a.wid
        out = run_dispatch(a.agent, a.task, a.verify, a.repo, a.base, a.timeout, a.keep_worktree, a.dry_run, **kw)
    except (ValueError, RuntimeError) as e:
        print(f"Erreur : {e}", file=sys.stderr)
        return 2
    print(json.dumps(out, indent=2, ensure_ascii=False))
    if out["dry_run"]:
        return 0
    return 0 if out["acceptable"] else 1


if __name__ == "__main__":
    sys.exit(main())
