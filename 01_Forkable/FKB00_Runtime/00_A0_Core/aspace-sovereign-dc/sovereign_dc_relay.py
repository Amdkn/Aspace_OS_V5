"""Sovereign DC authenticated fixed-port relay + local AMF Dashboard API.

Solves two GENESIS problems at once without modifying V3 Machine Fabric:
1. Dynamic gateway port: resolves ~/.aspace/dc/run/runtime.json per request so
   external tunnels (Tailscale Funnel / Cloudflare Tunnel) stay bound to a
   stable loopback port (default 127.0.0.1:54300) across supervisor restarts.
2. Authenticated remote MCP + local Dashboard API:
   - /mcp requires a Bearer token (constant-time check) and streams MCP
     Streamable HTTP traffic to the live loopback AMF gateway.
   - /api/dashboard is strictly loopback-only (rejects forwarded/proxied calls)
     and serves live health, usage_ledger, and m0 receipts to the Chrome
     extension dashboard (replacing mcp.desktopcommander.app).
"""
from __future__ import annotations

import argparse
import hmac
import json
import os
import secrets
import socket
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from sovereign_dc_bridge import gateway_url

DC_ROOT = Path.home() / ".aspace" / "dc"
RUN_DIR = DC_ROOT / "run"
DATA_DIR = DC_ROOT / "data"
MANIFEST_PATH = RUN_DIR / "runtime.json"
TOKEN_PATH = RUN_DIR / "relay_token.txt"
RELAY_CONFIG_PATH = RUN_DIR / "relay_config.json"
EXTENSION_ORIGIN = "chrome-extension://occamkcdejbkfmobilobgcloapndicjk"

HOP_BY_HOP = frozenset({
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length",
})


def load_or_create_token() -> str:
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    if TOKEN_PATH.exists():
        tok = TOKEN_PATH.read_text(encoding="utf-8").strip()
        if len(tok) >= 24:
            return tok
    tok = "amf_" + secrets.token_urlsafe(32)
    TOKEN_PATH.write_text(tok + "\n", encoding="utf-8")
    return tok


def rotate_token() -> str:
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    tok = "amf_" + secrets.token_urlsafe(32)
    TOKEN_PATH.write_text(tok + "\n", encoding="utf-8")
    return tok


def is_direct_loopback(request: Request) -> bool:
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1"):
        return False
    for h in ("x-forwarded-for", "x-forwarded-host", "cf-connecting-ip",
              "tailscale-user-login", "forwarded"):
        if h in request.headers:
            return False
    return True


def check_bearer(request: Request) -> bool:
    expected = load_or_create_token()
    auth = request.headers.get("authorization", "")
    candidate = ""
    if auth.lower().startswith("bearer "):
        candidate = auth[7:].strip()
    elif "x-aspace-token" in request.headers:
        candidate = request.headers.get("x-aspace-token", "").strip()
    if not candidate:
        return False
    return hmac.compare_digest(candidate, expected)


def read_manifest_safe() -> dict[str, Any]:
    if not MANIFEST_PATH.exists():
        return {"state": "STOPPED"}
    try:
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        return {"state": "ERROR", "error": str(exc)}


def read_relay_config() -> dict[str, Any]:
    if not RELAY_CONFIG_PATH.exists():
        return {"public_url": None, "tunnel_mode": "tailscale-funnel"}
    try:
        return json.loads(RELAY_CONFIG_PATH.read_text(encoding="utf-8-sig"))
    except Exception:
        return {"public_url": None, "tunnel_mode": "tailscale-funnel"}


def query_usage() -> dict[str, Any]:
    db = DATA_DIR / "gateway_usage.sqlite3"
    if not db.exists():
        return {"total_calls": 0, "month_calls": 0, "quota": "UNLIMITED",
                "success_rate": 100.0, "replays": 0, "recent": []}
    month_prefix = datetime.now(timezone.utc).strftime("%Y-%m")
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2.0)
    con.row_factory = sqlite3.Row
    try:
        total = con.execute("SELECT COUNT(*) FROM usage_ledger").fetchone()[0]
        month = con.execute(
            "SELECT COUNT(*) FROM usage_ledger WHERE timestamp LIKE ?",
            (month_prefix + "%",),
        ).fetchone()[0]
        ok = con.execute(
            "SELECT COUNT(*) FROM usage_ledger WHERE state IN ('SUCCEEDED','ONLINE','OK')"
        ).fetchone()[0]
        replays = con.execute(
            "SELECT COUNT(*) FROM usage_ledger WHERE is_replay = 1"
        ).fetchone()[0]
        rows = con.execute(
            "SELECT id, timestamp, operation_id, tool, capability, action, "
            "is_replay, state, latency_ms, error_detail "
            "FROM usage_ledger ORDER BY id DESC LIMIT 15"
        ).fetchall()
        return {
            "total_calls": total,
            "month_calls": month,
            "quota": "UNLIMITED",
            "success_rate": round((ok / total) * 100.0, 1) if total else 100.0,
            "replays": replays,
            "recent": [dict(r) for r in rows],
        }
    finally:
        con.close()


def query_receipts() -> list[dict[str, Any]]:
    db = DATA_DIR / "m0.sqlite3"
    if not db.exists():
        return []
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=2.0)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT operation_id, capability, action, state, policy_decision, "
            "effect_digest, claimed_at, finished_at "
            "FROM operations ORDER BY claimed_at DESC LIMIT 10"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        con.close()


async def probe_services(manifest: dict[str, Any]) -> dict[str, Any]:
    health_urls = manifest.get("health_urls") or {}
    out: dict[str, Any] = {}
    async with httpx.AsyncClient(trust_env=False, timeout=1.5) as client:
        for name, url in health_urls.items():
            try:
                r = await client.get(url)
                out[name] = r.json() if r.status_code == 200 else {"aggregate": f"HTTP_{r.status_code}"}
            except Exception as exc:
                out[name] = {"aggregate": "OFFLINE", "error": type(exc).__name__}
    return out


async def health_endpoint(request: Request) -> JSONResponse:
    m = read_manifest_safe()
    return JSONResponse({
        "ok": m.get("state") == "ONLINE",
        "service": "aspace-sovereign-dc-relay",
        "amf_state": m.get("state", "UNKNOWN"),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })


async def dashboard_endpoint(request: Request) -> JSONResponse:
    if not is_direct_loopback(request):
        return JSONResponse({"error": "LOOPBACK_ONLY"}, status_code=403)
    m = read_manifest_safe()
    cfg = read_relay_config()
    services = await probe_services(m)
    port = request.url.port or 54300
    public_url = cfg.get("public_url")
    return JSONResponse({
        "schema": "aspace.dc.dashboard.v1",
        "device": {
            "name": socket.gethostname(),
            "state": m.get("state", "STOPPED"),
            "supervisor_pid": m.get("supervisor_pid"),
            "gateway_url": m.get("gateway_url"),
            "browser_worker": m.get("browser_worker", "UNKNOWN"),
            "allowed_root": m.get("allowed_root"),
            "ports": m.get("ports") or {},
            "pids": m.get("pids") or {},
            "started_at": m.get("started_at"),
            "generation": m.get("generation"),
        },
        "services": services,
        "usage": query_usage(),
        "receipts": query_receipts(),
        "remote": {
            "relay_url": f"http://127.0.0.1:{port}/mcp",
            "public_url": public_url,
            "tunnel_mode": cfg.get("tunnel_mode", "tailscale-funnel"),
            "token": load_or_create_token(),
        },
    })


async def rotate_token_endpoint(request: Request) -> JSONResponse:
    if not is_direct_loopback(request):
        return JSONResponse({"error": "LOOPBACK_ONLY"}, status_code=403)
    new_tok = rotate_token()
    return JSONResponse({"ok": True, "token": new_tok})


async def proxy_mcp(request: Request) -> Response:
    if not check_bearer(request):
        return JSONResponse(
            {"error": "UNAUTHORIZED", "detail": "Valid Bearer token required"},
            status_code=401,
            headers={"WWW-Authenticate": 'Bearer realm="aspace-sovereign-dc"'},
        )
    try:
        upstream_base = gateway_url(MANIFEST_PATH)
    except Exception as exc:
        return JSONResponse({"error": "AMF_UNAVAILABLE", "detail": str(exc)}, status_code=503)

    rest = request.path_params.get("rest", "")
    target = upstream_base.rstrip("/") + ("/" + rest if rest else "")
    if request.url.query:
        target += "?" + request.url.query

    fwd_headers = {
        k: v for k, v in request.headers.items()
        if k.lower() not in HOP_BY_HOP and k.lower() not in ("authorization", "x-aspace-token")
    }
    body = await request.body()

    client = httpx.AsyncClient(
        trust_env=False,
        follow_redirects=False,
        timeout=httpx.Timeout(30.0, read=300.0),
    )
    try:
        req = client.build_request(request.method, target, headers=fwd_headers, content=body)
        resp = await client.send(req, stream=True)
    except Exception as exc:
        await client.aclose()
        return JSONResponse({"error": "UPSTREAM_ERROR", "detail": str(exc)}, status_code=502)

    resp_headers = {
        k: v for k, v in resp.headers.items()
        if k.lower() not in HOP_BY_HOP
    }

    async def stream_body():
        try:
            async for chunk in resp.aiter_bytes():
                yield chunk
        finally:
            await resp.aclose()
            await client.aclose()

    return StreamingResponse(
        stream_body(),
        status_code=resp.status_code,
        headers=resp_headers,
        media_type=resp.headers.get("content-type"),
    )


def create_app() -> Starlette:
    app = Starlette(routes=[
        Route("/health", health_endpoint, methods=["GET"]),
        Route("/api/dashboard", dashboard_endpoint, methods=["GET"]),
        Route("/api/dashboard/rotate-token", rotate_token_endpoint, methods=["POST"]),
        Route("/mcp", proxy_mcp, methods=["GET", "POST", "DELETE", "OPTIONS"]),
        Route("/mcp/{rest:path}", proxy_mcp, methods=["GET", "POST", "DELETE", "OPTIONS"]),
    ])
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[EXTENSION_ORIGIN, "http://127.0.0.1:54300"],
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Mcp-Session-Id", "X-Aspace-Token"],
    )
    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Sovereign DC authenticated relay + Dashboard API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=54300)
    args = parser.parse_args()
    if args.host not in ("127.0.0.1", "::1"):
        raise SystemExit("Refusing non-loopback bind; expose via Tailscale Funnel or Cloudflare Tunnel.")
    load_or_create_token()
    uvicorn.run(create_app(), host=args.host, port=args.port, log_config=None, access_log=False)


if __name__ == "__main__":
    main()
