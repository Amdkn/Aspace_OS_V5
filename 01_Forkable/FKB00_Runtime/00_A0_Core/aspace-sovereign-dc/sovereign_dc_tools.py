"""A'Space Sovereign DC — Typed MCP Facade (Packs 1-4, full Desktop Commander parity).

Exposes 26 MCP tools over Streamable HTTP (127.0.0.1:54302/mcp) behind the
OAuth 2.1 relay (127.0.0.1:54300/mcp):
- Core 6 canonical AMF tools (forwarded to dynamic V3 AMF gateway)
- Pack 1 (amf-fs-pro): read, read_multiple, list_directory, get_file_info,
  search_files, search_content, write_file, edit_block, create_directory,
  move_file, rollback (mutations routed through AMF m0 durable receipts!)
- Pack 2 (amf-proc-pro): run_command, read_output, send_input, stop,
  list_sessions, list_running (routed through AMF process broker)
- Pack 3 (amf-browser-m1): browser_status, browser_pending
- Pack 4 (amf-observability): amf_receipts_adr0012

All tools carry MCP ToolAnnotations (readOnlyHint / destructiveHint) so Gemini
and ChatGPT automatically separate Read-Only vs Write/Destructive actions.
"""
from __future__ import annotations

import argparse
import asyncio
import fnmatch
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from mcp.types import ToolAnnotations

from adr0012_receipt_bridge import project_m0_receipts
from sovereign_dc_bridge import forward as amf_forward

DC_ROOT = Path.home() / ".aspace" / "dc"
DATA_DIR = DC_ROOT / "data"
MANIFEST_PATH = DC_ROOT / "run" / "runtime.json"

RO = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
WR = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False)
WR_IDEM = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False)


def _allowed_root() -> Path:
    try:
        m = json.loads(MANIFEST_PATH.read_text(encoding="utf-8-sig"))
        return Path(m.get("allowed_root") or Path.home()).resolve()
    except Exception:
        return Path.home().resolve()


def _fs_scope() -> str:
    return "fs:" + str(_allowed_root())


def _proc_scope() -> str:
    return "process:root:" + str(_allowed_root())


def _resolve_bounded(raw_path: str) -> Path:
    if not raw_path or "\x00" in raw_path:
        raise ValueError("Invalid path")
    root = _allowed_root()
    p = Path(raw_path).expanduser()
    if not p.is_absolute():
        p = root / p
    resolved = p.resolve(strict=False)
    try:
        resolved.relative_to(root)
    except ValueError:
        raise PermissionError(f"Path outside allowed_root ({root}): {resolved}")
    return resolved


def _sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def build_server():
    os.environ["FASTMCP_CHECK_FOR_UPDATES"] = "off"
    from fastmcp import FastMCP

    mcp = FastMCP("aspace-sovereign-dc")
    _orig_tool = mcp.tool

    def _str_tool(*t_args, **t_kwargs):
        def _dec(fn):
            import functools, inspect
            @functools.wraps(fn)
            async def _wrapped(*a, **kw) -> str:
                res = await fn(*a, **kw)
                return res if isinstance(res, str) else json.dumps(res, ensure_ascii=False)
            sig = inspect.signature(fn).replace(return_annotation=str)
            _wrapped.__signature__ = sig
            _wrapped.__annotations__ = dict(getattr(fn, "__annotations__", {}), **{"return": str})
            return _orig_tool(*t_args, **t_kwargs)(_wrapped)
        return _dec

    mcp.tool = _str_tool

    # =========================================================================
    # CORE 6 CANONICAL AMF TOOLS (100% backward compatible with V3/V5)
    # =========================================================================
    @mcp.tool(annotations=RO)
    async def amf_presence() -> dict:
        """Report AMF daemon presence and active workers."""
        return await amf_forward("amf_presence", {})

    @mcp.tool(annotations=RO)
    async def amf_health() -> dict:
        """Report aggregate health of filesystem, process, and browser backends."""
        return await amf_forward("amf_health", {})

    @mcp.tool(annotations=RO)
    async def amf_capabilities() -> dict:
        """List all AMF capabilities and action contracts."""
        return await amf_forward("amf_capabilities", {})

    @mcp.tool(annotations=WR)
    async def amf_execute(
        capability: str,
        action: str,
        operation_id: str,
        payload: dict,
        risk_class: str = "consequential",
        scope: str = "default",
        precondition: dict | None = None,
    ) -> dict:
        """Execute a raw AMF operation with durable receipts and replay semantics."""
        if not operation_id.strip():
            raise ValueError("operation_id required")
        return await amf_forward("amf_execute", {
            "capability": capability,
            "action": action,
            "operation_id": operation_id,
            "payload": payload,
            "risk_class": risk_class,
            "scope": scope,
            "precondition": precondition,
        })

    @mcp.tool(annotations=RO)
    async def amf_get_receipt(operation_id: str) -> dict:
        """Retrieve a durable M0 filesystem receipt by operation_id."""
        return await amf_forward("amf_get_receipt", {"operation_id": operation_id})

    @mcp.tool(annotations=RO)
    async def amf_usage(limit: int = 100) -> dict:
        """Query the AMF gateway usage ledger."""
        return await amf_forward("amf_usage", {"limit": limit})

    # =========================================================================
    # PACK 1 — FILESYSTEM PRO (Desktop Commander parity + AMF durable receipts)
    # =========================================================================
    @mcp.tool(annotations=RO)
    async def fs_read_file(path: str, start_line: int = 0, end_line: int = 0) -> dict:
        """Read a UTF-8 text file inside allowed_root via AMF M0, with optional 1-based line slicing (0 = full)."""
        target = _resolve_bounded(path)
        op_id = f"fs-read-{uuid.uuid4().hex[:16]}"
        rec = await amf_forward("amf_execute", {
            "capability": "machine.fs.read",
            "action": "read_text",
            "operation_id": op_id,
            "payload": {"path": str(target)},
            "risk_class": "read",
            "scope": _fs_scope(),
        })
        text = (rec.get("result") or {}).get("text", "")
        lines = text.splitlines()
        total_lines = len(lines)
        if start_line > 0 or end_line > 0:
            s = max(1, start_line) - 1
            e = end_line if end_line > 0 else total_lines
            text = "\n".join(lines[s:e])
        return {
            "path": str(target),
            "total_lines": total_lines,
            "content": text,
            "effect_digest": rec.get("effect_digest"),
            "operation_id": op_id,
        }

    @mcp.tool(annotations=RO)
    async def fs_read_multiple_files(paths: list[str], max_chars_per_file: int = 20000) -> dict:
        """Read multiple files in a single bounded call (max 20 files)."""
        results = []
        for raw in paths[:20]:
            try:
                p = _resolve_bounded(raw)
                txt = p.read_text(encoding="utf-8", errors="replace")
                truncated = len(txt) > max_chars_per_file
                results.append({
                    "path": str(p),
                    "ok": True,
                    "truncated": truncated,
                    "content": txt[:max_chars_per_file],
                })
            except Exception as exc:
                results.append({"path": raw, "ok": False, "error": str(exc)})
        return {"count": len(results), "files": results}

    @mcp.tool(annotations=RO)
    async def fs_list_directory(path: str, max_entries: int = 200) -> dict:
        """List files and subdirectories inside allowed_root."""
        target = _resolve_bounded(path)
        if not target.is_dir():
            raise FileNotFoundError(f"Not a directory: {target}")
        entries = []
        for idx, entry in enumerate(sorted(target.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))):
            if idx >= max_entries:
                break
            try:
                st = entry.stat()
                entries.append({
                    "name": entry.name,
                    "type": "dir" if entry.is_dir() else "file",
                    "size": st.st_size if entry.is_file() else None,
                    "modified": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(),
                })
            except OSError:
                entries.append({"name": entry.name, "type": "unknown"})
        return {"path": str(target), "count": len(entries), "entries": entries}

    @mcp.tool(annotations=RO)
    async def fs_get_file_info(path: str) -> dict:
        """Return metadata (size, type, timestamps, SHA-256) for a file or directory."""
        target = _resolve_bounded(path)
        if not target.exists():
            return {"path": str(target), "exists": False}
        st = target.stat()
        return {
            "path": str(target),
            "exists": True,
            "type": "dir" if target.is_dir() else "file",
            "size": st.st_size,
            "modified": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(),
            "sha256": _sha256_file(target) if target.is_file() and st.st_size <= 50_000_000 else None,
        }

    @mcp.tool(annotations=RO)
    async def fs_search_files(root_path: str, pattern: str, max_results: int = 100) -> dict:
        """Find files matching a glob/substring pattern inside allowed_root."""
        base = _resolve_bounded(root_path)
        pat_low = pattern.lower()
        use_glob = any(ch in pattern for ch in "*?[]")
        matches = []
        skip_dirs = {".git", "node_modules", ".venv", "__pycache__", ".next", "dist"}
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in skip_dirs]
            for fn in filenames:
                if (use_glob and fnmatch.fnmatch(fn.lower(), pat_low)) or (not use_glob and pat_low in fn.lower()):
                    matches.append(str(Path(dirpath) / fn))
                    if len(matches) >= max_results:
                        return {"root": str(base), "pattern": pattern, "truncated": True, "matches": matches}
        return {"root": str(base), "pattern": pattern, "truncated": False, "matches": matches}

    @mcp.tool(annotations=RO)
    async def fs_search_content(root_path: str, query: str, glob: str = "", max_results: int = 50) -> dict:
        """Search text/regex inside files under root_path (uses ripgrep if available)."""
        base = _resolve_bounded(root_path)
        rg = shutil.which("rg")
        if rg:
            cmd = [rg, "--line-number", "--no-heading", "--max-count", "5", "--smart-case", query, str(base)]
            if glob:
                cmd.extend(["--glob", glob])
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15,
                                  creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            lines = [ln for ln in proc.stdout.splitlines() if ln][:max_results]
            return {"engine": "ripgrep", "root": str(base), "query": query, "count": len(lines), "matches": lines}

        rx = re.compile(query, re.IGNORECASE)
        skip_dirs = {".git", "node_modules", ".venv", "__pycache__"}
        hits = []
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d not in skip_dirs]
            for fn in filenames:
                if glob and not fnmatch.fnmatch(fn, glob):
                    continue
                fp = Path(dirpath) / fn
                try:
                    if fp.stat().st_size > 2_000_000:
                        continue
                    for idx, line in enumerate(fp.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                        if rx.search(line):
                            hits.append(f"{fp}:{idx}:{line[:200]}")
                            if len(hits) >= max_results:
                                return {"engine": "python", "root": str(base), "query": query, "truncated": True, "matches": hits}
                except OSError:
                    continue
        return {"engine": "python", "root": str(base), "query": query, "truncated": False, "matches": hits}

    @mcp.tool(annotations=WR_IDEM)
    async def fs_write_file(path: str, content: str, operation_id: str = "") -> dict:
        """Write a text file via AMF M0 (durable receipt, SHA-256 digest, rollback supported)."""
        target = _resolve_bounded(path)
        op_id = operation_id or f"fs-write-{uuid.uuid4().hex[:16]}"
        return await amf_forward("amf_execute", {
            "capability": "machine.fs.write",
            "action": "write_text",
            "operation_id": op_id,
            "payload": {"path": str(target), "text": content},
            "risk_class": "reversible_write",
            "scope": _fs_scope(),
        })

    @mcp.tool(annotations=WR_IDEM)
    async def fs_edit_block(path: str, old_text: str, new_text: str, operation_id: str = "") -> dict:
        """Surgical search-and-replace edit routed through AMF M0 (produces durable receipt + rollback)."""
        target = _resolve_bounded(path)
        if not target.is_file():
            raise FileNotFoundError(f"File not found: {target}")
        current = target.read_text(encoding="utf-8")
        count = current.count(old_text)
        if count == 0:
            raise ValueError("old_text not found in file")
        if count > 1:
            raise ValueError(f"old_text matched {count} times; provide more surrounding context for a unique match")
        updated = current.replace(old_text, new_text, 1)
        op_id = operation_id or f"fs-edit-{uuid.uuid4().hex[:16]}"
        return await amf_forward("amf_execute", {
            "capability": "machine.fs.write",
            "action": "write_text",
            "operation_id": op_id,
            "payload": {"path": str(target), "text": updated},
            "risk_class": "reversible_write",
            "scope": _fs_scope(),
        })

    @mcp.tool(annotations=WR)
    async def fs_create_directory(path: str) -> dict:
        """Create a directory (and parents) inside allowed_root."""
        target = _resolve_bounded(path)
        target.mkdir(parents=True, exist_ok=True)
        return {"ok": True, "path": str(target)}

    @mcp.tool(annotations=WR)
    async def fs_move_file(source: str, destination: str) -> dict:
        """Move or rename a file/directory within allowed_root."""
        src = _resolve_bounded(source)
        dst = _resolve_bounded(destination)
        if not src.exists():
            raise FileNotFoundError(f"Source not found: {src}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        return {"ok": True, "source": str(src), "destination": str(dst)}

    @mcp.tool(annotations=WR)
    async def fs_rollback(original_operation_id: str) -> dict:
        """Compensate/rollback a previous AMF M0 filesystem mutation using its durable plan."""
        op_id = f"fs-rollback-{uuid.uuid4().hex[:16]}"
        return await amf_forward("amf_execute", {
            "capability": "machine.fs.write",
            "action": "compensate",
            "operation_id": op_id,
            "payload": {"original_operation_id": original_operation_id},
            "risk_class": "reversible_write",
            "scope": _fs_scope(),
        })

    # =========================================================================
    # PACK 2 — PROCESS & SHELL PRO (via AMF Process Broker allowlist)
    # =========================================================================
    @mcp.tool(annotations=WR)
    async def proc_run_command(
        command: str,
        cwd: str = "",
        shell: str = "powershell",
        timeout_sec: int = 12,
        operation_id: str = "",
    ) -> dict:
        """Run a command via AMF Process Broker (powershell or cmd), wait up to timeout_sec, return output."""
        work_dir = str(_resolve_bounded(cwd)) if cwd else str(_allowed_root())
        if shell.lower() == "cmd":
            import shlex
            argv = [r"C:\WINDOWS\system32\cmd.exe", "/c"] + shlex.split(command, posix=False)
        else:
            argv = [r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command]
        op_id = operation_id or f"proc-run-{uuid.uuid4().hex[:16]}"
        started = await amf_forward("amf_execute", {
            "capability": "machine.process.start",
            "action": "start",
            "operation_id": op_id,
            "payload": {"argv": argv, "cwd": work_dir},
            "risk_class": "consequential",
            "scope": _proc_scope(),
            "precondition": {"run_nonce": op_id},
        })
        sid = (started.get("result") or {}).get("session_id")
        if not sid:
            return started

        # Poll process.read until exited or timeout
        last_read: dict[str, Any] = {}
        steps = max(1, int(timeout_sec * 2))
        for _ in range(steps):
            await asyncio.sleep(0.5)
            last_read = await amf_forward("amf_execute", {
                "capability": "machine.process.read",
                "action": "read",
                "operation_id": f"proc-read-{uuid.uuid4().hex[:12]}",
                "payload": {"session_id": sid},
                "risk_class": "read",
                "scope": _proc_scope(),
            })
            res = last_read.get("result") or {}
            if not res.get("running", False):
                break
        res = last_read.get("result") or {}
        err_read = await amf_forward("amf_execute", {
            "capability": "machine.process.read",
            "action": "read",
            "operation_id": f"proc-err-{uuid.uuid4().hex[:12]}",
            "payload": {"session_id": sid, "stream": "stderr"},
            "risk_class": "read",
            "scope": _proc_scope(),
        })
        return {
            "operation_id": op_id,
            "session_id": sid,
            "pid": (started.get("result") or {}).get("pid"),
            "running": res.get("running"),
            "stdout": res.get("text", ""),
            "stderr": (err_read.get("result") or {}).get("text", ""),
        }

    @mcp.tool(annotations=RO)
    async def proc_read_output(session_id: str) -> dict:
        """Read stdout/stderr and running status of an AMF process session."""
        return await amf_forward("amf_execute", {
            "capability": "machine.process.read",
            "action": "read",
            "operation_id": f"proc-read-{uuid.uuid4().hex[:16]}",
            "payload": {"session_id": session_id},
            "risk_class": "read",
            "scope": _proc_scope(),
        })

    @mcp.tool(annotations=WR)
    async def proc_send_input(session_id: str, text: str) -> dict:
        """Send stdin text to a running AMF process session."""
        return await amf_forward("amf_execute", {
            "capability": "machine.process.interact",
            "action": "write_stdin",
            "operation_id": f"proc-stdin-{uuid.uuid4().hex[:16]}",
            "payload": {"session_id": session_id, "text": text},
            "risk_class": "consequential",
            "scope": _proc_scope(),
        })

    @mcp.tool(annotations=WR)
    async def proc_stop(session_id: str) -> dict:
        """Stop a running AMF process session."""
        return await amf_forward("amf_execute", {
            "capability": "machine.process.stop",
            "action": "stop",
            "operation_id": f"proc-stop-{uuid.uuid4().hex[:16]}",
            "payload": {"session_id": session_id},
            "risk_class": "consequential",
            "scope": _proc_scope(),
        })

    @mcp.tool(annotations=RO)
    async def proc_list_sessions(limit: int = 25) -> dict:
        """List recent/active AMF process sessions from process.sqlite3 (read-only)."""
        db = DATA_DIR / "process.sqlite3"
        if not db.exists():
            return {"sessions": []}
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2.0)
        con.row_factory = sqlite3.Row
        try:
            rows = con.execute(
                "SELECT session_id, start_operation_id, executable, cwd, pid, state, started_at, finished_at "
                "FROM process_session ORDER BY started_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return {"count": len(rows), "sessions": [dict(r) for r in rows]}
        finally:
            con.close()

    @mcp.tool(annotations=RO)
    async def proc_list_running(name_filter: str = "", limit: int = 40) -> dict:
        """List running Windows processes (read-only, optional name substring filter)."""
        ps = "Get-Process | Select-Object Id,ProcessName,@{N='MB';E={[math]::Round($_.WorkingSet64/1MB,1)}} | ConvertTo-Json -Compress"
        proc = subprocess.run(
            [r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
            capture_output=True, text=True, timeout=10,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        items = json.loads(proc.stdout or "[]")
        if isinstance(items, dict):
            items = [items]
        if name_filter:
            nf = name_filter.lower()
            items = [x for x in items if nf in str(x.get("ProcessName", "")).lower()]
        return {"count": len(items[:limit]), "processes": items[:limit]}

    # =========================================================================
    # PACK 3 — BROWSER M1 STATUS & PENDING QUEUE
    # =========================================================================
    @mcp.tool(annotations=RO)
    async def browser_status() -> dict:
        """Return live M1 Chrome Native Messaging worker health, fencing token, and capabilities."""
        m = json.loads(MANIFEST_PATH.read_text(encoding="utf-8-sig"))
        url = (m.get("health_urls") or {}).get("browser")
        if not url:
            return {"state": "UNAVAILABLE"}
        async with httpx.AsyncClient(trust_env=False, timeout=3.0) as c:
            r = await c.get(url)
            return r.json()

    @mcp.tool(annotations=RO)
    async def browser_pending_tasks() -> dict:
        """Inspect pending browser tasks queued in the M1 session daemon."""
        m = json.loads(MANIFEST_PATH.read_text(encoding="utf-8-sig"))
        port = (m.get("ports") or {}).get("session")
        if not port:
            return {"pending": []}
        async with httpx.AsyncClient(trust_env=False, timeout=3.0) as c:
            r = await c.get(f"http://127.0.0.1:{port}/browser/pending")
            return r.json()

    # =========================================================================
    # PACK 4 — ADR 0012 / WORKGRAPH V6 RECEIPTS
    # =========================================================================
    @mcp.tool(annotations=RO)
    async def amf_receipts_adr0012(limit: int = 15) -> dict:
        """Return recent M0 durable receipts projected into the ADR 0012 / WorkGraph V6 schema."""
        recs = project_m0_receipts(limit=limit)
        return {"schema": "aspace.adr0012.receipt.v1", "count": len(recs), "receipts": recs}

    return mcp


def main() -> None:
    parser = argparse.ArgumentParser(description="Sovereign DC Typed MCP Tools Server (Packs 1-4)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=54302)
    args = parser.parse_args()
    if args.host not in ("127.0.0.1", "::1"):
        raise SystemExit("Refusing non-loopback bind.")
    mcp = build_server()
    mcp.run(
        transport="streamable-http",
        host=args.host,
        port=args.port,
        show_banner=False,
        uvicorn_config={"log_config": None, "access_log": False},
    )


if __name__ == "__main__":
    main()
