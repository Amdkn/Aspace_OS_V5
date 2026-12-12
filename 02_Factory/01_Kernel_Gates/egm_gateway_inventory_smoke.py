"""Check actual EGM inventory/replay without invoking inference or dispatch."""
import json
import runpy
import shutil
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
GATEWAY = Path("01_Forkable/FKB01_Inference/03_Inference_FreeCloud/aspace_freecloud_gateway.py")


def forbid(*args, **kwargs):
    raise RuntimeError("outbound network or child process attempted during inventory smoke")


def main():
    with TemporaryDirectory(prefix="egm-inventory-") as tmp:
        scratch = Path(tmp)
        (scratch / GATEWAY).parent.mkdir(parents=True)
        shutil.copyfile(ROOT / GATEWAY, scratch / GATEWAY)
        shutil.copyfile(ROOT / ".gitmodules", scratch / ".gitmodules")
        expected = {
            line.partition(" = ")[2].strip()
            for line in (scratch / ".gitmodules").read_text(encoding="utf-8").splitlines()
            if line.strip().startswith("path = ")
        }
        with patch("urllib.request.urlopen", side_effect=forbid), \
             patch("socket.create_connection", side_effect=forbid), \
             patch("socket.socket.connect", side_effect=forbid), \
             patch("subprocess.Popen", side_effect=forbid):
            ledger = runpy.run_path(str(scratch / GATEWAY))["LEDGER"]
            first = ledger.enqueue_submodule_evolution_missions()
            second = ledger.enqueue_submodule_evolution_missions()
            with sqlite3.connect(scratch / "00_Memoire/egm_missions.db") as db:
                rows = db.execute("select target_submodule,status from goldfish_missions").fetchall()
                used = db.execute("select sum(used_today) from provider_health").fetchone()[0]
        if not expected or first != len(expected) or second != 0 or used != 0 or (
            sorted(rows) != sorted((path, "QUEUED") for path in expected)
        ):
            raise SystemExit("EGM inventory mismatch, duplicate, or unexpected dispatch")
        print(json.dumps({"scope": "disposable_inventory_only", "queue_rows": len(rows),
                          "replay_inserts": second, "provider_usage": used,
                          "external_dispatch_proved": False}))


if __name__ == "__main__":
    main()
