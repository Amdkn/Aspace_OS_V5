#!/usr/bin/env python3
"""
02_Factory/muse_a0_handoff_orchestrator.py
==========================================
Orchestrateur Handoff & Heartbeat 24/7 pour Muse (Incarnation d'A0 Amadeus).
Gère la synchronisation bidirectionnelle :
  1. Shared Brain MCP (00_Memoire/shared_brain/memory.jsonl)
  2. Pi Durable Handoff (00_Memoire/muse_a0_heartbeat_state.json & SQLite)
  3. Surveillance et Convergence des Forks dans 01_Forkable/
"""

import argparse
from contextlib import contextmanager
import datetime as dt
import errno
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED_BRAIN = ROOT / "00_Memoire" / "shared_brain" / "memory.jsonl"
HEARTBEAT_STATE = ROOT / "00_Memoire" / "muse_a0_heartbeat_state.json"
FORKABLE_DIR = ROOT / "01_Forkable"


@contextmanager
def _journal_lock(stream):
    """Serialize cooperating instances; do not rewrite or replace the ledger."""
    if os.name == "nt":
        import msvcrt

        # Blocking LK_LOCK retries in one-second steps and can exhaust its
        # attempts when many resumes arrive together. Bound our own retry.
        deadline = time.monotonic() + 5
        delay = 0.005
        while True:
            try:
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Shared Brain journal lock timed out; no write") from exc
                time.sleep(min(delay, remaining))
                delay = min(delay * 2, 0.05)
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def _record_key(record):
    if record.get("type") == "entity" and isinstance(record.get("name"), str):
        return ("entity", record["name"])
    fields = ("from", "to", "relationType")
    if record.get("type") == "relation" and all(isinstance(record.get(k), str) for k in fields):
        return ("relation", *(record[k] for k in fields))
    return None


def _muse_records():
    records = []
    records.append(
        {
            "type": "entity",
            "name": "Muse_Browser_Agent",
            "entityType": "AutonomousBrowserOperator",
            "observations": [
                "Incarnation operationnelle de A0 Amadeus pour les taches de navigateur 24/7",
                "Mandat Holonique Tri-Couche : Visionnaire (7D), Manager (578 Holons), Technicien (Browser & Cloud)",
                "Zero friction humaine : provisionne automatiquement les tokens et webhooks via sa session active",
                "Gouverneur de la plateforme transactionnelle AMP (LD01) et des vitrines 1P (The OMK Office)",
            ],
        }
    )

    records.append(
        {
            "type": "relation",
            "from": "A0_Amadeus",
            "to": "Muse_Browser_Agent",
            "relationType": "incarnated_by",
        }
    )
    records.append(
        {
            "type": "relation",
            "from": "Muse_Browser_Agent",
            "to": "Aspace_OS_V5",
            "relationType": "operates_browser_autonomy",
        }
    )

    return records


def sync_shared_brain_mandate(journal=None):
    """Append only missing records; refuse to append after malformed JSONL."""
    path = SHARED_BRAIN if journal is None else Path(journal)
    # No O_CREAT: preserve the no-op when a Shared Brain is not initialized.
    # O_APPEND: even a writer not using our lock cannot be overwritten.
    try:
        fd = os.open(path, os.O_RDWR | os.O_APPEND | getattr(os, "O_BINARY", 0))
    except FileNotFoundError:
        return 0
    with os.fdopen(fd, "a+b") as stream, _journal_lock(stream):
        stream.seek(0)
        seen, last = set(), b""
        for n, raw in enumerate(stream, 1):
            last = raw
            if not raw.strip():
                continue
            try:
                record = json.loads(raw.decode("utf-8"))
            except (UnicodeError, ValueError) as exc:
                raise ValueError(f"Shared Brain JSONL invalid at line {n}; no write") from exc
            if not isinstance(record, dict):
                raise ValueError(f"Shared Brain JSONL requires an object at line {n}; no write")
            key = _record_key(record)
            if key is not None:
                seen.add(key)
        missing = [r for r in _muse_records() if _record_key(r) not in seen]
        if not missing:
            return 0
        separator = b"\n" if last and not last.endswith(b"\n") else b""
        suffix = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in missing)
        stream.write(separator + suffix.encode("utf-8"))
        stream.flush()
        os.fsync(stream.fileno())
        return len(missing)


def scan_forkable_modules() -> dict[str, dict]:
    """Audite l'état des forks sous 01_Forkable/."""
    status_map = {}
    if not FORKABLE_DIR.exists():
        return status_map

    for p in FORKABLE_DIR.iterdir():
        if p.is_dir() and not p.name.startswith("."):
            git_dir = p / ".git"
            submodules = list(p.glob("*/.git"))
            status_map[p.name] = {
                "path": str(p.relative_to(ROOT)),
                "is_git": git_dir.exists(),
                "submodules_count": len(submodules),
                "ready_for_convergence": True,
            }
    return status_map


def check_github_vault() -> list[str]:
    """Vérifie les secrets configurés dans GitHub Actions via gh CLI."""
    gh_bin = shutil.which("gh")
    if not gh_bin:
        return ["gh_cli_not_installed"]

    try:
        proc = subprocess.run(
            ["gh", "secret", "list", "--repo", "Amdkn/Aspace_OS_V5"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if proc.returncode == 0:
            lines = proc.stdout.strip().splitlines()
            secrets = [line.split()[0] for line in lines if line.strip()]
            return secrets
        return [f"gh_error_{proc.returncode}"]
    except Exception as exc:
        return [f"exception_{exc}"]


def run_heartbeat():
    """Exécute un cycle de battement de cœur 24/7."""
    sync_shared_brain_mandate()
    forks = scan_forkable_modules()
    vault_secrets = check_github_vault()

    now_utc = dt.datetime.now(dt.timezone.utc).isoformat()
    state = {
        "heartbeat_timestamp_utc": now_utc,
        "avatar": "A0_Amadeus_incarnated_in_Muse",
        "posture": "Visionnaire / Manager / Technicien",
        "human_sovereign_status": "Amadou_Kone_S0_OutOfTheLoop_Sanctuary",
        "github_vault_secrets_configured": vault_secrets,
        "active_integrations": {
            "google_apps_script": "Aspace_Gateway_GAS.js (Project 1z3Ffl39...)",
            "workspace_studio": "Trigger onWorkspaceStudioSheetEdit on B_LD01_BUSINESS_OS",
            "google_chat": "Target space: SOB Hub > 01 Growth OS",
            "github_actions": "Workflow aspace-n8n-gws-orchestrator.yml (dispatch: gws_webhook_trigger)",
        },
        "forkable_modules_convergence": forks,
        "next_autonomous_actions": [
            "Surveillance automatique du déploiement de la Web App Apps Script",
            "Création du Webhook Google Chat dans SOB Hub > 01 Growth OS par Muse dans le navigateur",
            "Raccordement du déclencheur Workspace Studio par Muse",
            "Surveillance des tests de la Cohorte 25 B2B dans Google Sheets",
        ],
    }

    HEARTBEAT_STATE.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Heartbeat state updated: {HEARTBEAT_STATE}")
    return state


def run_handoff(mandate_text: str):
    """Génère un paquet de passation formel pour Muse."""
    hb = run_heartbeat()

    handoff_package = {
        "handoff_id": f"HANDOFF-MUSE-{dt.datetime.now(dt.timezone.utc).strftime('%Y%m%d-%H%M%S')}",
        "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "sender": "Antigravity_Pair_Agent",
        "receiver": "Muse_Browser_Agent_A0",
        "mandate": mandate_text,
        "system_status": hb,
        "protocol": "Zero-Human-Attention (DeepSeek Superagent Law 1: Take as little human attention as possible)",
    }

    handoff_file = ROOT / "00_Memoire" / "muse_handoff_package.json"
    handoff_file.write_text(json.dumps(handoff_package, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Handoff package generated: {handoff_file}")
    return handoff_package


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Muse A0 Handoff & Heartbeat Orchestrator")
    parser.add_argument("action", choices=["heartbeat", "handoff", "sync-brain", "vault-check"], default="heartbeat", nargs="?")
    parser.add_argument("--mandate", type=str, default="Exécuter en totale autonomie sans bloquer l'humain")
    args = parser.parse_args()

    if args.action == "heartbeat":
        run_heartbeat()
    elif args.action == "handoff":
        run_handoff(args.mandate)
    elif args.action == "sync-brain":
        print(f"Shared Brain: {sync_shared_brain_mandate()} new record(s).")
    elif args.action == "vault-check":
        print("Vault secrets:", check_github_vault())
