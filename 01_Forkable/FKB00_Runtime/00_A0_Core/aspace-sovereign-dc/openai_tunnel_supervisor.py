"""Resilient supervisor for OpenAI Secure MCP Tunnel (openai/tunnel-client).

Features:
- Exponential backoff (2s -> 60s) on unexpected tunnel-client exits.
- Real healthcheck against local AMF relay (127.0.0.1:54300/health) and
  tunnel-client readiness endpoint (127.0.0.1:54301/readyz).
- Structured JSONL logging under ~/.aspace/dc/logs/openai-tunnel-supervisor.jsonl.
- Never stores secrets; tunnel-client reads api_key via file: reference.
"""
from __future__ import annotations

import json
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import urlopen

DC_ROOT = Path.home() / ".aspace" / "dc"
BIN_PATH = DC_ROOT / "bin" / "tunnel-client.exe"
CONFIG_PATH = DC_ROOT / "openai-tunnel.yaml"
LOG_PATH = DC_ROOT / "logs" / "openai-tunnel-supervisor.jsonl"
CHILD_LOG_PATH = DC_ROOT / "logs" / "openai-tunnel.log"
RELAY_HEALTH_URL = "http://127.0.0.1:54300/health"
TUNNEL_READYZ_URL = "http://127.0.0.1:54301/readyz"


def log_event(event: str, **fields) -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    rec = {"ts": datetime.now(timezone.utc).isoformat(), "event": event, **fields}
    with LOG_PATH.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n")


def http_ok(url: str, timeout: float = 2.0) -> bool:
    try:
        with urlopen(url, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def main() -> None:
    if not BIN_PATH.exists():
        log_event("missing_binary", path=str(BIN_PATH))
        sys.exit(2)
    if not CONFIG_PATH.exists():
        log_event("missing_config", path=str(CONFIG_PATH))
        sys.exit(3)

    stop = False
    child: subprocess.Popen | None = None

    def handle_stop(*_):
        nonlocal stop
        stop = True
        if child and child.poll() is None:
            child.terminate()

    signal.signal(signal.SIGINT, handle_stop)
    signal.signal(signal.SIGTERM, handle_stop)

    backoff = 2.0
    log_event("supervisor_started", binary=str(BIN_PATH), config=str(CONFIG_PATH))

    while not stop:
        if not http_ok(RELAY_HEALTH_URL):
            log_event("waiting_for_relay", url=RELAY_HEALTH_URL)
            time.sleep(2.0)
            continue

        CHILD_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        out_fh = CHILD_LOG_PATH.open("ab")
        started_at = time.monotonic()
        try:
            creationflags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            child = subprocess.Popen(
                [str(BIN_PATH), "run", "--config", str(CONFIG_PATH), "--harpoon.allow-plaintext-http"],
                stdout=out_fh,
                stderr=subprocess.STDOUT,
                creationflags=creationflags,
            )
            log_event("tunnel_spawned", pid=child.pid)

            ready_logged = False
            while not stop and child.poll() is None:
                if not ready_logged and http_ok(TUNNEL_READYZ_URL, timeout=1.5):
                    ready_logged = True
                    backoff = 2.0
                    log_event("tunnel_ready", pid=child.pid, readyz=TUNNEL_READYZ_URL)
                time.sleep(3.0)

            rc = child.wait(timeout=5)
            uptime = round(time.monotonic() - started_at, 1)
            log_event("tunnel_exited", pid=child.pid, exit_code=rc, uptime_sec=uptime)
            if uptime > 60:
                backoff = 2.0
        finally:
            out_fh.close()
            child = None

        if not stop:
            log_event("backoff_sleep", seconds=backoff)
            time.sleep(backoff)
            backoff = min(backoff * 2.0, 60.0)

    log_event("supervisor_stopped")


if __name__ == "__main__":
    main()
