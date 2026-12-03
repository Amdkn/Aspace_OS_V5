"""Install/check one local RigInfinity WSL systemd service.

Use a built, tested binary from the pinned RigInfinity checkout.
No network listener, SSH configuration, credentials or Windows policy changes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

UNIT = "aspace-riginfinity-dc.service"
UNIT_PATH = Path("/etc/systemd/system") / UNIT


def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def systemd_quote(value: str) -> str:
    if any(c in value for c in ("\n", "\r", "\0")):
        raise ValueError("Invalid systemd argument")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%") + '"'


def render_unit(binary: Path, state: Path, python: str, bridge: str) -> str:
    env = {
        "INFINITY_STATE_DIR": str(state),
        "INFINITY_WS_BIND": "127.0.0.1",
        "ASPACE_DC_MCP_COMMAND_JSON": json.dumps([python, bridge], separators=(",", ":")),
    }
    text = (
        "[Unit]\nDescription=Aspace RigInfinity sovereign local Machine Fabric\n"
        "After=network.target\nStartLimitIntervalSec=300\nStartLimitBurst=3\n\n"
        "[Service]\nType=simple\n"
    )
    text += "".join("Environment=" + systemd_quote(k + "=" + v) + "\n" for k, v in env.items())
    text += (
        "ExecStart=" + systemd_quote(str(binary)) + "\n"
        "Restart=on-failure\nRestartSec=15s\nUMask=0077\nTimeoutStopSec=15\n"
        "\n[Install]\nWantedBy=multi-user.target\n"
    )
    return text


def status() -> dict[str, str]:
    data = subprocess.check_output(
        ["systemctl", "show", UNIT, "-p", "LoadState", "-p", "ActiveState",
         "-p", "UnitFileState", "-p", "MainPID"], text=True
    )
    return dict(line.split("=", 1) for line in data.splitlines() if "=" in line)


def check(source: Path, destination: Path, state: Path, python: str, bridge: str) -> None:
    expected = render_unit(destination, state, python, bridge)
    actual = UNIT_PATH.read_text(encoding="utf-8")
    # The initial proven deployment used an unquoted, space-free ExecStart.
    actual = actual.replace("ExecStart=" + str(destination) + "\n",
                            "ExecStart=" + systemd_quote(str(destination)) + "\n")
    if actual != expected or digest(source) != digest(destination):
        raise RuntimeError("Installed unit or binary differs from requested configuration")
    s = status()
    if s["ActiveState"] != "active" or s["UnitFileState"] != "enabled":
        raise RuntimeError(f"Service not active/enabled: {s}")
    record = json.loads((state / "sovereign-dc-rap.json").read_text())
    if record["daemon_pid"] != int(s["MainPID"]):
        raise RuntimeError("Stale RAP discovery")
    print(json.dumps({"state": "ACTIVE", "enabled": True, "daemon_pid": record["daemon_pid"],
                      "binary_sha256": digest(destination), "manifest_url": record["manifest_url"]}))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--destination", type=Path, default=Path.home() / ".local/bin/aspace-riginfinity-daemon")
    parser.add_argument("--state-dir", type=Path, default=Path.home() / ".infinity")
    parser.add_argument("--windows-python", required=True)
    parser.add_argument("--windows-bridge", required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    source, destination, state = (p.resolve() for p in (args.binary, args.destination, args.state_dir))
    if not source.is_file() or not os.access(source, os.X_OK):
        raise RuntimeError("Expected an existing executable RigInfinity binary")
    if not Path(args.windows_python).is_file():
        raise RuntimeError("Windows Python not found through WSL")
    if args.check:
        check(source, destination, state, args.windows_python, args.windows_bridge)
        return
    if os.geteuid() != 0:
        raise RuntimeError("Run explicitly as the WSL systemd administrator")
    if UNIT_PATH.exists() or destination.exists() or status()["LoadState"] != "not-found":
        raise RuntimeError("Existing deployment; use --check; no automatic takeover")
    if (state / "daemon.sock").exists():
        raise RuntimeError("Existing daemon socket; no automatic takeover")
    unit = render_unit(destination, state, args.windows_python, args.windows_bridge)
    destination.parent.mkdir(parents=True, exist_ok=True)
    # The unit and binary are new paths; never overwrite an existing deployment.
    with destination.open("xb") as out, source.open("rb") as inp:
        shutil.copyfileobj(inp, out)
    destination.chmod(0o755)
    with UNIT_PATH.open("x", encoding="utf-8") as f:
        f.write(unit)
    try:
        subprocess.run(["systemd-analyze", "verify", str(UNIT_PATH)], check=True)
        subprocess.run(["systemctl", "daemon-reload"], check=True)
        subprocess.run(["systemctl", "enable", "--now", UNIT], check=True)
    except Exception:
        subprocess.run(["systemctl", "disable", "--now", UNIT], check=False)
        UNIT_PATH.unlink(missing_ok=True)
        destination.unlink(missing_ok=True)
        subprocess.run(["systemctl", "daemon-reload"], check=False)
        raise
    print("Service enabled; use --check after the MCP startup handshake")


if __name__ == "__main__":
    main()
