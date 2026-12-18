"""Sovereign DC authenticated fixed-port relay + OAuth 2.1 PKCE + Dashboard API.

Architecture:
1. Loopback-only fixed port (default 127.0.0.1:54300) resolving the dynamic
   AMF gateway port from ~/.aspace/dc/run/runtime.json per request.
2. OAuth 2.1 Authorization Server & Resource Server (MCP Auth spec compliant):
   - /.well-known/oauth-protected-resource (RFC 9728)
   - /.well-known/oauth-authorization-server (RFC 8414)
   - /oauth/register (RFC 7591 Dynamic Client Registration)
   - /oauth/authorize (explicit consent form + mandatory PKCE S256)
   - /oauth/token (authorization_code + PKCE verify, refresh_token rotation,
     audience validation, signed JWT-like HMAC-SHA256 access tokens)
   - /oauth/revoke (RFC 7009 immediate revocation persisted in SQLite)
   - Per-capability scope enforcement on /mcp tools/call (amf:read, amf:fs.read,
     amf:fs.write, amf:process, amf:admin).
3. Local Dashboard API (/api/dashboard, strictly direct loopback only) serving
   live AMF health, OpenAI tunnel-client /readyz status, usage_ledger, and
   ADR 0012 projected receipts to the Chrome extension.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import hmac
import html
import json
import secrets
import socket
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx
import uvicorn
from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from starlette.routing import Route

from adr0012_receipt_bridge import project_m0_receipts
from sovereign_dc_bridge import gateway_url

DC_ROOT = Path.home() / ".aspace" / "dc"
RUN_DIR = DC_ROOT / "run"
DATA_DIR = DC_ROOT / "data"
SECRETS_DIR = DC_ROOT / "secrets"
MANIFEST_PATH = RUN_DIR / "runtime.json"
TOKEN_PATH = RUN_DIR / "relay_token.txt"
OAUTH_SECRET_PATH = SECRETS_DIR / "oauth_signing_key.txt"
OAUTH_DB_PATH = DATA_DIR / "relay_oauth.sqlite3"
RELAY_CONFIG_PATH = RUN_DIR / "relay_config.json"
EXTENSION_ORIGIN = "chrome-extension://occamkcdejbkfmobilobgcloapndicjk"
TUNNEL_HEALTH_URL = "http://127.0.0.1:54301/readyz"
TOOLS_FACADE_URL = "http://127.0.0.1:54302/mcp"

SCOPES_SUPPORTED = [
    "amf:read",
    "amf:fs.read",
    "amf:fs.write",
    "amf:process",
    "amf:admin",
]
ACCESS_TOKEN_TTL_SEC = 3600
REFRESH_TOKEN_TTL_SEC = 86400 * 14
AUTH_CODE_TTL_SEC = 300

HOP_BY_HOP = frozenset({
    "connection", "keep-alive", "proxy-authenticate", "proxy-authorization",
    "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length",
})


def _b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64u_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def load_or_create_token(path: Path = TOKEN_PATH) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        tok = path.read_text(encoding="utf-8").strip()
        if len(tok) >= 24:
            return tok
    tok = "amf_" + secrets.token_urlsafe(32)
    path.write_text(tok + "\n", encoding="utf-8")
    return tok


def rotate_token(path: Path = TOKEN_PATH) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    tok = "amf_" + secrets.token_urlsafe(32)
    path.write_text(tok + "\n", encoding="utf-8")
    return tok


def load_or_create_signing_key(path: Path = OAUTH_SECRET_PATH) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raw = path.read_text(encoding="utf-8").strip()
        if len(raw) >= 32:
            return raw.encode("utf-8")
    key = secrets.token_urlsafe(48)
    path.write_text(key + "\n", encoding="utf-8")
    return key.encode("utf-8")


class OAuthStore:
    """SQLite-backed OAuth 2.1 store (DCR clients, PKCE codes, refresh/revoked tokens)."""

    def __init__(self, db_path: Path = OAUTH_DB_PATH, signing_key_path: Path = OAUTH_SECRET_PATH):
        self.db_path = db_path
        self.signing_key_path = signing_key_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _con(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.db_path, timeout=5.0)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        return con

    def _init_db(self) -> None:
        with contextlib.closing(self._con()) as con:
            with con:
                con.executescript("""
                CREATE TABLE IF NOT EXISTS oauth_owner_approval (
                    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
                    digest TEXT NOT NULL,
                    expires_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS oauth_clients (
                    client_id TEXT PRIMARY KEY,
                    client_name TEXT NOT NULL,
                    redirect_uris TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS oauth_codes (
                    code TEXT PRIMARY KEY,
                    client_id TEXT NOT NULL,
                    redirect_uri TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    resource TEXT NOT NULL,
                    code_challenge TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    used INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS oauth_refresh_tokens (
                    token_hash TEXT PRIMARY KEY,
                    family_id TEXT NOT NULL,
                    client_id TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    resource TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    revoked INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS oauth_revoked_jti (
                    jti TEXT PRIMARY KEY,
                    revoked_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL
                );
            """)

    def issue_owner_code(self, now: int | None = None) -> str:
        """Local interactive CLI only. Never issued over HTTP or on service startup."""
        value = secrets.token_urlsafe(18)
        digest = hashlib.sha256(value.encode()).hexdigest()
        expiry = (int(time.time()) if now is None else now) + 300
        with contextlib.closing(self._con()) as con, con:
            con.execute("INSERT OR REPLACE INTO oauth_owner_approval VALUES(1,?,?)",
                        (digest, expiry))
        return value

    def consume_owner_code(self, value: str) -> bool:
        if not value or len(value) > 64:
            return False
        digest = hashlib.sha256(value.encode()).hexdigest()
        with contextlib.closing(self._con()) as con, con:
            return con.execute("DELETE FROM oauth_owner_approval WHERE singleton = 1 "
                               "AND digest = ? AND expires_at > ?",
                               (digest, int(time.time()))).rowcount == 1

    def register_client(self, client_name: str, redirect_uris: list[str], scope: str) -> dict[str, Any]:
        cid = "amf_client_" + secrets.token_urlsafe(16)
        now = int(time.time())
        with contextlib.closing(self._con()) as con:
            with con:
                con.execute(
                    "INSERT INTO oauth_clients(client_id, client_name, redirect_uris, scope, created_at) VALUES(?,?,?,?,?)",
                    (cid, client_name, json.dumps(redirect_uris), scope, now),
                )
        return {
            "client_id": cid,
            "client_name": client_name,
            "redirect_uris": redirect_uris,
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "scope": scope,
            "client_id_issued_at": now,
        }

    def get_client(self, client_id: str) -> dict[str, Any] | None:
        with contextlib.closing(self._con()) as con:
            row = con.execute("SELECT * FROM oauth_clients WHERE client_id=?", (client_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["redirect_uris"] = json.loads(d["redirect_uris"])
        return d

    def create_code(self, client_id: str, redirect_uri: str, scope: str, resource: str, code_challenge: str) -> str:
        code = "ac_" + secrets.token_urlsafe(32)
        exp = int(time.time()) + AUTH_CODE_TTL_SEC
        with contextlib.closing(self._con()) as con:
            with con:
                con.execute(
                    "INSERT INTO oauth_codes(code, client_id, redirect_uri, scope, resource, code_challenge, expires_at) VALUES(?,?,?,?,?,?,?)",
                    (code, client_id, redirect_uri, scope, resource, code_challenge, exp),
                )
        return code

    def consume_code(self, code: str, client_id: str, redirect_uri: str, code_verifier: str) -> dict[str, Any] | None:
        now = int(time.time())
        with contextlib.closing(self._con()) as con:
            with con:
                row = con.execute("SELECT * FROM oauth_codes WHERE code=?", (code,)).fetchone()
                if not row or row["used"] or row["expires_at"] < now:
                    return None
                if row["client_id"] != client_id or row["redirect_uri"] != redirect_uri:
                    return None
                computed = _b64u(hashlib.sha256(code_verifier.encode("ascii")).digest())
                if not hmac.compare_digest(computed, row["code_challenge"]):
                    return None
                con.execute("UPDATE oauth_codes SET used=1 WHERE code=?", (code,))
                return dict(row)

    def sign_access_token(self, client_id: str, scope: str, audience: str, ttl: int = ACCESS_TOKEN_TTL_SEC) -> tuple[str, str, int]:
        now = int(time.time())
        jti = "jti_" + secrets.token_urlsafe(16)
        header = _b64u(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
        payload = _b64u(json.dumps({
            "iss": audience.rsplit("/mcp", 1)[0],
            "sub": client_id,
            "aud": audience,
            "scope": scope,
            "iat": now,
            "exp": now + ttl,
            "jti": jti,
        }, separators=(",", ":")).encode())
        signing_input = f"{header}.{payload}".encode("ascii")
        sig = _b64u(hmac.new(load_or_create_signing_key(self.signing_key_path), signing_input, hashlib.sha256).digest())
        return f"{header}.{payload}.{sig}", jti, ttl

    def verify_access_token(self, token: str, expected_audiences: set[str]) -> dict[str, Any] | None:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        header_b64, payload_b64, sig_b64 = parts
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = _b64u(hmac.new(load_or_create_signing_key(self.signing_key_path), signing_input, hashlib.sha256).digest())
        if not hmac.compare_digest(sig_b64, expected_sig):
            return None
        try:
            claims = json.loads(_b64u_decode(payload_b64).decode("utf-8"))
        except Exception:
            return None
        now = int(time.time())
        if int(claims.get("exp", 0)) <= now:
            return None
        if claims.get("aud") not in expected_audiences:
            return None
        jti = claims.get("jti")
        if not jti:
            return None
        with contextlib.closing(self._con()) as con:
            revoked = con.execute("SELECT 1 FROM oauth_revoked_jti WHERE jti=?", (jti,)).fetchone()
        if revoked:
            return None
        return claims

    def issue_refresh_token(self, client_id: str, scope: str, resource: str, family_id: str | None = None) -> str:
        raw = "rt_" + secrets.token_urlsafe(36)
        th = hashlib.sha256(raw.encode("ascii")).hexdigest()
        fam = family_id or ("fam_" + secrets.token_urlsafe(12))
        exp = int(time.time()) + REFRESH_TOKEN_TTL_SEC
        with contextlib.closing(self._con()) as con:
            with con:
                con.execute(
                    "INSERT INTO oauth_refresh_tokens(token_hash, family_id, client_id, scope, resource, expires_at) VALUES(?,?,?,?,?,?)",
                    (th, fam, client_id, scope, resource, exp),
                )
        return raw

    def rotate_refresh_token(self, raw_token: str, client_id: str) -> tuple[dict[str, Any], str] | None:
        th = hashlib.sha256(raw_token.encode("ascii")).hexdigest()
        now = int(time.time())
        with contextlib.closing(self._con()) as con:
            with con:
                row = con.execute("SELECT * FROM oauth_refresh_tokens WHERE token_hash=?", (th,)).fetchone()
                if not row or row["client_id"] != client_id:
                    return None
                if row["revoked"]:
                    # Reuse detection: revoke entire token family.
                    con.execute("UPDATE oauth_refresh_tokens SET revoked=1 WHERE family_id=?", (row["family_id"],))
                    return None
                if row["expires_at"] <= now:
                    return None
                con.execute("UPDATE oauth_refresh_tokens SET revoked=1 WHERE token_hash=?", (th,))
        new_rt = self.issue_refresh_token(row["client_id"], row["scope"], row["resource"], family_id=row["family_id"])
        return dict(row), new_rt

    def revoke_token(self, raw_token: str, expected_audiences: set[str]) -> bool:
        now = int(time.time())
        if raw_token.startswith("rt_"):
            th = hashlib.sha256(raw_token.encode("ascii")).hexdigest()
            with contextlib.closing(self._con()) as con:
                with con:
                    row = con.execute("SELECT family_id FROM oauth_refresh_tokens WHERE token_hash=?", (th,)).fetchone()
                    if row:
                        con.execute("UPDATE oauth_refresh_tokens SET revoked=1 WHERE family_id=?", (row["family_id"],))
                        return True
            return False
        claims = self.verify_access_token(raw_token, expected_audiences)
        if claims and claims.get("jti"):
            with contextlib.closing(self._con()) as con:
                with con:
                    con.execute(
                        "INSERT OR REPLACE INTO oauth_revoked_jti(jti, revoked_at, expires_at) VALUES(?,?,?)",
                        (claims["jti"], now, int(claims.get("exp", now + 3600))),
                    )
            return True
        return False


def is_direct_loopback(request: Request) -> bool:
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1"):
        return False
    for h in ("x-forwarded-for", "x-forwarded-host", "cf-connecting-ip",
              "tailscale-user-login", "forwarded"):
        if h in request.headers:
            return False
    return True


def read_manifest_safe() -> dict[str, Any]:
    if not MANIFEST_PATH.exists():
        return {"state": "STOPPED"}
    try:
        return json.loads(MANIFEST_PATH.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        return {"state": "ERROR", "error": str(exc)}


def read_relay_config() -> dict[str, Any]:
    if not RELAY_CONFIG_PATH.exists():
        return {"public_url": None, "tunnel_mode": "openai-secure-mcp-tunnel"}
    try:
        return json.loads(RELAY_CONFIG_PATH.read_text(encoding="utf-8-sig"))
    except Exception:
        return {"public_url": None, "tunnel_mode": "openai-secure-mcp-tunnel"}


def public_origin_for(request: Request) -> str:
    cfg = read_relay_config()
    if cfg.get("public_url") and not is_direct_loopback(request):
        return cfg["public_url"].rsplit("/mcp", 1)[0]
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or f"127.0.0.1:{request.url.port or 54300}"
    return f"{proto}://{host}".rstrip("/")


def allowed_audiences_for(request: Request) -> set[str]:
    port = request.url.port or 54300
    auds = {f"http://127.0.0.1:{port}/mcp", f"{public_origin_for(request)}/mcp"}
    cfg = read_relay_config()
    if cfg.get("public_url"):
        auds.add(cfg["public_url"].rstrip("/"))
    return auds


def required_scope_for_mcp_body(body: bytes) -> str | None:
    """Return required OAuth scope for an MCP JSON-RPC payload, or None if discovery."""
    if not body:
        return None
    try:
        msg = json.loads(body.decode("utf-8"))
    except Exception:
        return None
    if not isinstance(msg, dict) or msg.get("method") != "tools/call":
        return "amf:read"
    params = msg.get("params") or {}
    tool = params.get("name")
    if tool in ("amf_presence", "amf_health", "amf_capabilities", "amf_get_receipt", "amf_usage",
                "amf_receipts_adr0012", "browser_status", "browser_pending_tasks",
                "proc_list_sessions", "proc_list_running", "proc_read_output"):
        return "amf:read"
    if tool in ("fs_read_file", "fs_read_multiple_files", "fs_list_directory",
                "fs_get_file_info", "fs_search_files", "fs_search_content"):
        return "amf:fs.read"
    if tool in ("fs_write_file", "fs_edit_block", "fs_create_directory", "fs_move_file", "fs_rollback"):
        return "amf:fs.write"
    if tool in ("proc_run_command", "proc_send_input", "proc_stop"):
        return "amf:process"
    if tool == "amf_execute":
        cap = (params.get("arguments") or {}).get("capability", "")
        if cap == "machine.fs.read":
            return "amf:fs.read"
        if cap == "machine.fs.write":
            return "amf:fs.write"
        if cap.startswith("machine.process."):
            return "amf:process"
        return "amf:admin"
    return "amf:read"


def scope_allows(granted: set[str], required: str | None) -> bool:
    if not required:
        return True
    if "amf:admin" in granted:
        return True
    if required == "amf:read" and any(s.startswith("amf:") for s in granted):
        return True
    return required in granted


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
        try:
            tr = await client.get(TUNNEL_HEALTH_URL)
            out["openai_tunnel"] = {"aggregate": "ONLINE" if tr.status_code == 200 else f"HTTP_{tr.status_code}"}
        except Exception:
            out["openai_tunnel"] = {"aggregate": "NOT_RUNNING"}
    return out


def create_app(
    oauth_store: OAuthStore | None = None,
    token_path: Path = TOKEN_PATH,
    manifest_path: Path = MANIFEST_PATH,
) -> Starlette:
    store = oauth_store or OAuthStore()

    async def health_endpoint(request: Request) -> JSONResponse:
        m = read_manifest_safe()
        return JSONResponse({
            "ok": m.get("state") == "ONLINE",
            "service": "aspace-sovereign-dc-relay",
            "amf_state": m.get("state", "UNKNOWN"),
            "oauth_enabled": True,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

    async def prmd_endpoint(request: Request) -> JSONResponse:
        origin = public_origin_for(request)
        return JSONResponse({
            "resource": f"{origin}/mcp",
            "authorization_servers": [origin],
            "scopes_supported": SCOPES_SUPPORTED,
            "bearer_methods_supported": ["header"],
        })

    async def as_metadata_endpoint(request: Request) -> JSONResponse:
        origin = public_origin_for(request)
        return JSONResponse({
            "issuer": origin,
            "authorization_endpoint": f"{origin}/oauth/authorize",
            "token_endpoint": f"{origin}/oauth/token",
            "registration_endpoint": f"{origin}/oauth/register",
            "revocation_endpoint": f"{origin}/oauth/revoke",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "token_endpoint_auth_methods_supported": ["none"],
            "code_challenge_methods_supported": ["S256"],
            "scopes_supported": SCOPES_SUPPORTED,
        })

    async def register_endpoint(request: Request) -> JSONResponse:
        try:
            body = await request.json()
        except Exception:
            return JSONResponse({"error": "invalid_client_metadata"}, status_code=400)
        uris = body.get("redirect_uris")
        if not isinstance(uris, list) or not uris or not all(isinstance(u, str) and u.startswith(("https://", "http://127.0.0.1", "http://localhost")) for u in uris):
            return JSONResponse({"error": "invalid_redirect_uri"}, status_code=400)
        name = str(body.get("client_name") or "MCP Client")[:80]
        req_scopes = [s for s in str(body.get("scope") or "amf:read amf:fs.read").split() if s in SCOPES_SUPPORTED]
        scope_str = " ".join(req_scopes) if req_scopes else "amf:read amf:fs.read"
        client = store.register_client(name, uris, scope_str)
        return JSONResponse(client, status_code=201)

    async def authorize_get(request: Request) -> Response:
        q = request.query_params
        client_id = q.get("client_id", "")
        redirect_uri = q.get("redirect_uri", "")
        state = q.get("state", "")
        code_challenge = q.get("code_challenge", "")
        method = q.get("code_challenge_method", "")
        resource = q.get("resource") or f"{public_origin_for(request)}/mcp"
        req_scope = q.get("scope") or "amf:read amf:fs.read"

        client = store.get_client(client_id)
        if not client or redirect_uri not in client["redirect_uris"]:
            return JSONResponse({"error": "invalid_client"}, status_code=400)
        if method != "S256" or len(code_challenge) < 32:
            return JSONResponse({"error": "invalid_request", "error_description": "PKCE S256 required"}, status_code=400)

        scopes = [s for s in req_scope.split() if s in SCOPES_SUPPORTED] or ["amf:read"]
        boxes = "".join(
            f'<label style="display:block;margin:6px 0;"><input type="checkbox" name="scope" value="{html.escape(s)}" checked /> <code>{html.escape(s)}</code></label>'
            for s in scopes
        )
        page = f"""<!doctype html><html><body style="font-family:sans-serif;background:#0b0d12;color:#e8edf7;padding:24px;max-width:520px;margin:auto;">
        <h2>A'Space Sovereign DC — Autorisation OAuth 2.1</h2>
        <p>Client : <strong>{html.escape(client['client_name'])}</strong></p>
        <p>Audience : <code>{html.escape(resource)}</code></p>
        <p>Destination <code>{html.escape(redirect_uri)}</code></p>
        <form method="post" action="/oauth/authorize">
          <label>Code local AMF (valable 5 minutes)
          <input type="password" name="owner_code" autocomplete="off" maxlength="64" /></label>
          <input type="hidden" name="client_id" value="{html.escape(client_id)}" />
          <input type="hidden" name="redirect_uri" value="{html.escape(redirect_uri)}" />
          <input type="hidden" name="state" value="{html.escape(state)}" />
          <input type="hidden" name="code_challenge" value="{html.escape(code_challenge)}" />
          <input type="hidden" name="resource" value="{html.escape(resource)}" />
          <fieldset style="border:1px solid #252c3d;padding:12px;margin:12px 0;"><legend>Scopes autorisés</legend>{boxes}</fieldset>
          <button type="submit" name="decision" value="approve" style="padding:8px 16px;background:#22c55e;border:none;color:#000;font-weight:700;cursor:pointer;">Autoriser</button>
          <button type="submit" name="decision" value="deny" style="padding:8px 16px;background:#ef4444;border:none;color:#fff;margin-left:8px;cursor:pointer;">Refuser</button>
        </form></body></html>"""
        return HTMLResponse(page, headers={"Cache-Control": "no-store",
                            "Content-Security-Policy": "frame-ancestors 'none'; base-uri 'none'",
                            "Referrer-Policy": "no-referrer"})

    async def authorize_post(request: Request) -> Response:
        form = await request.form()
        client_id = str(form.get("client_id", ""))
        redirect_uri = str(form.get("redirect_uri", ""))
        state = str(form.get("state", ""))
        code_challenge = str(form.get("code_challenge", ""))
        resource = str(form.get("resource") or f"{public_origin_for(request)}/mcp")
        decision = str(form.get("decision", "deny"))

        client = store.get_client(client_id)
        if not client or redirect_uri not in client["redirect_uris"]:
            return JSONResponse({"error": "invalid_client"}, status_code=400)
        if decision != "approve":
            qs = urlencode({"error": "access_denied", "state": state})
            return RedirectResponse(f"{redirect_uri}?{qs}", status_code=302)

        if not store.consume_owner_code(str(form.get("owner_code", "")).strip()):
            return JSONResponse({"error": "local_approval_required"}, status_code=403)
        chosen = [str(s) for s in form.getlist("scope") if str(s) in SCOPES_SUPPORTED]
        scope_str = " ".join(chosen) if chosen else "amf:read"
        code = store.create_code(client_id, redirect_uri, scope_str, resource, code_challenge)
        qs = urlencode({"code": code, "state": state})
        return RedirectResponse(f"{redirect_uri}?{qs}", status_code=302)

    async def token_endpoint(request: Request) -> JSONResponse:
        ctype = request.headers.get("content-type", "")
        if "application/json" in ctype:
            data = await request.json()
        else:
            form = await request.form()
            data = {k: str(v) for k, v in form.items()}
        grant = data.get("grant_type")
        client_id = data.get("client_id", "")

        if grant == "authorization_code":
            code = data.get("code", "")
            redirect_uri = data.get("redirect_uri", "")
            verifier = data.get("code_verifier", "")
            rec = store.consume_code(code, client_id, redirect_uri, verifier)
            if not rec:
                return JSONResponse({"error": "invalid_grant"}, status_code=400)
            access_token, _, ttl = store.sign_access_token(client_id, rec["scope"], rec["resource"])
            refresh_token = store.issue_refresh_token(client_id, rec["scope"], rec["resource"])
            return JSONResponse({
                "access_token": access_token,
                "token_type": "Bearer",
                "expires_in": ttl,
                "refresh_token": refresh_token,
                "scope": rec["scope"],
            })

        if grant == "refresh_token":
            rt = data.get("refresh_token", "")
            rotated = store.rotate_refresh_token(rt, client_id)
            if not rotated:
                return JSONResponse({"error": "invalid_grant"}, status_code=400)
            rec, new_rt = rotated
            access_token, _, ttl = store.sign_access_token(client_id, rec["scope"], rec["resource"])
            return JSONResponse({
                "access_token": access_token,
                "token_type": "Bearer",
                "expires_in": ttl,
                "refresh_token": new_rt,
                "scope": rec["scope"],
            })

        return JSONResponse({"error": "unsupported_grant_type"}, status_code=400)

    async def revoke_endpoint(request: Request) -> JSONResponse:
        ctype = request.headers.get("content-type", "")
        data = (await request.json()) if "application/json" in ctype else {k: str(v) for k, v in (await request.form()).items()}
        tok = data.get("token", "")
        if tok:
            store.revoke_token(tok, allowed_audiences_for(request))
        return JSONResponse({"revoked": True})

    def authenticate_mcp(request: Request) -> tuple[bool, set[str]]:
        auth = request.headers.get("authorization", "")
        candidate = ""
        if auth.lower().startswith("bearer "):
            candidate = auth[7:].strip()
        elif "x-aspace-token" in request.headers:
            candidate = request.headers.get("x-aspace-token", "").strip()
        if not candidate:
            return False, set()
        # 1. Static sovereign bearer token (local / Tailscale fallback)
        if hmac.compare_digest(candidate, load_or_create_token(token_path)):
            return True, {"amf:admin"}
        # 2. OAuth 2.1 signed access token with audience + expiry + revocation check
        claims = store.verify_access_token(candidate, allowed_audiences_for(request))
        if claims:
            return True, set(str(claims.get("scope", "")).split())
        return False, set()

    async def dashboard_endpoint(request: Request) -> JSONResponse:
        if not is_direct_loopback(request):
            return JSONResponse({"error": "LOOPBACK_ONLY"}, status_code=403)
        m = read_manifest_safe()
        cfg = read_relay_config()
        services = await probe_services(m)
        port = request.url.port or 54300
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
            "receipts": project_m0_receipts(limit=10),
            "remote": {
                "relay_url": f"http://127.0.0.1:{port}/mcp",
                "public_url": cfg.get("public_url"),
                "tunnel_mode": cfg.get("tunnel_mode", "openai-secure-mcp-tunnel"),
                "oauth_prmd": f"{public_origin_for(request)}/.well-known/oauth-protected-resource",
                "token": load_or_create_token(token_path),
            },
        })

    async def rotate_token_endpoint(request: Request) -> JSONResponse:
        if not is_direct_loopback(request):
            return JSONResponse({"error": "LOOPBACK_ONLY"}, status_code=403)
        return JSONResponse({"ok": True, "token": rotate_token(token_path)})

    async def proxy_mcp(request: Request) -> Response:
        origin = public_origin_for(request)
        www_auth = f'Bearer realm="aspace-sovereign-dc", resource_metadata="{origin}/.well-known/oauth-protected-resource"'
        ok, granted_scopes = authenticate_mcp(request)
        if not ok:
            return JSONResponse(
                {"error": "UNAUTHORIZED", "detail": "Valid OAuth 2.1 or Sovereign Bearer token required"},
                status_code=401,
                headers={"WWW-Authenticate": www_auth},
            )

        body = await request.body()
        req_scope = required_scope_for_mcp_body(body)
        if not scope_allows(granted_scopes, req_scope):
            return JSONResponse(
                {"error": "insufficient_scope", "required_scope": req_scope},
                status_code=403,
                headers={"WWW-Authenticate": f'{www_auth}, error="insufficient_scope", scope="{req_scope}"'},
            )

        try:
            # Prefer the typed Packs 1-4 MCP facade when running; fallback to raw V3 gateway.
            upstream_base = TOOLS_FACADE_URL
            try:
                with socket.create_connection(("127.0.0.1", 54302), timeout=0.25):
                    pass
            except OSError:
                upstream_base = gateway_url(manifest_path)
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

        resp_headers = {k: v for k, v in resp.headers.items() if k.lower() not in HOP_BY_HOP}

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

    app = Starlette(routes=[
        Route("/health", health_endpoint, methods=["GET"]),
        Route("/.well-known/oauth-protected-resource", prmd_endpoint, methods=["GET"]),
        Route("/.well-known/oauth-protected-resource/mcp", prmd_endpoint, methods=["GET"]),
        Route("/.well-known/oauth-authorization-server", as_metadata_endpoint, methods=["GET"]),
        Route("/oauth/register", register_endpoint, methods=["POST"]),
        Route("/oauth/authorize", authorize_get, methods=["GET"]),
        Route("/oauth/authorize", authorize_post, methods=["POST"]),
        Route("/oauth/token", token_endpoint, methods=["POST"]),
        Route("/oauth/revoke", revoke_endpoint, methods=["POST"]),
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
    parser = argparse.ArgumentParser(description="Sovereign DC authenticated relay + OAuth 2.1 + Dashboard API")
    parser.add_argument("--owner-code", action="store_true", help="New OAuth consent only")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=54300)
    args = parser.parse_args()
    if args.owner_code:
        import sys
        if not sys.stdout or not sys.stdout.isatty():
            raise SystemExit("Open an interactive terminal on this computer.")
        print(OAuthStore().issue_owner_code())
        return
    if args.host not in ("127.0.0.1", "::1"):
        raise SystemExit("Refusing non-loopback bind; expose via OpenAI Secure MCP Tunnel or Tailscale Funnel.")
    load_or_create_token()
    load_or_create_signing_key()
    uvicorn.run(create_app(), host=args.host, port=args.port, log_config=None, access_log=False)


if __name__ == "__main__":
    main()
