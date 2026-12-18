"""Automated unit & integration tests for Sovereign DC OAuth 2.1 PKCE, scopes,
revocation, refresh rotation, and ADR 0012 receipt projection.
"""
from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from starlette.testclient import TestClient

from adr0012_receipt_bridge import ADR0012_SCHEMA, project_m0_receipts
from sovereign_dc_relay import OAuthStore, create_app


def _pkce_pair() -> tuple[str, str]:
    verifier = "verifier_" + ("a" * 48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


class RelayOAuthTests(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        root = Path(self.td.name)
        self.store = OAuthStore(root / "oauth.sqlite3", root / "signing.txt")
        self.token_path = root / "relay_token.txt"
        self.manifest_path = root / "runtime.json"
        self.manifest_path.write_text(json.dumps({
            "schema": "aspace.dc.runtime.v1",
            "state": "ONLINE",
            "gateway_url": "http://127.0.0.1:59999/mcp",
            "ports": {"gateway": 59999},
        }))
        self.app = create_app(self.store, self.token_path, self.manifest_path)
        self.client = TestClient(self.app, base_url="http://127.0.0.1:54300")

    def tearDown(self):
        self.td.cleanup()

    def test_discovery_metadata(self):
        prmd = self.client.get("/.well-known/oauth-protected-resource")
        self.assertEqual(prmd.status_code, 200)
        self.assertTrue(prmd.json()["resource"].endswith("/mcp"))
        self.assertIn("amf:fs.read", prmd.json()["scopes_supported"])

        as_meta = self.client.get("/.well-known/oauth-authorization-server")
        self.assertEqual(as_meta.status_code, 200)
        self.assertEqual(as_meta.json()["code_challenge_methods_supported"], ["S256"])

    def test_new_consent_requires_local_approval(self):
        redir = "https://client.example/callback"
        cid = self.store.register_client("test", [redir], "amf:read")["client_id"]
        form = dict(client_id=cid, redirect_uri=redir, state="state", scope="amf:read",
                    decision="approve", code_challenge=_pkce_pair()[1])
        def submit(code):
            return self.client.post("/oauth/authorize", data=dict(form, owner_code=code),
                                    follow_redirects=False).status_code
        self.assertEqual(submit(""), 403)
        self.assertEqual(submit("wrong"), 403)
        expired = self.store.issue_owner_code(now=1)
        self.assertEqual(submit(expired), 403)
        good = self.store.issue_owner_code()
        self.assertEqual(submit(good), 302)
        self.assertEqual(submit(good), 403)

    def test_reopen_preserves_session(self):
        scope, audience = "amf:read", "http://127.0.0.1:54300/mcp"
        uid = self.store.register_client("test", ["https://example.org/"], scope)["client_id"]
        rt = self.store.issue_refresh_token(uid, scope, audience)
        token, _, _ = self.store.sign_access_token(uid, scope, audience)
        reopened = OAuthStore(self.store.db_path, self.store.signing_key_path)
        self.assertTrue(reopened.verify_access_token(token, {audience}))
        self.assertTrue(reopened.rotate_refresh_token(rt, uid))

    def test_unauthenticated_request_and_remote_dashboard(self):
        self.assertEqual(self.client.post("/mcp", json={}).status_code, 401)
        self.assertEqual(self.client.get("/api/dashboard",
                        headers={"X-Forwarded-For": "192.0.2.1"}).status_code, 403)

    def test_pkce_dcr_scopes_refresh_rotation_and_revocation(self):
        # 1. Dynamic Client Registration
        reg = self.client.post("/oauth/register", json={
            "client_name": "ChatGPT Test",
            "redirect_uris": ["https://chatgpt.com/connector_platform_oauth_redirect"],
            "scope": "amf:read amf:fs.read",
        })
        self.assertEqual(reg.status_code, 201)
        cid = reg.json()["client_id"]
        redir = "https://chatgpt.com/connector_platform_oauth_redirect"
        verifier, challenge = _pkce_pair()

        # 2. Authorize GET requires PKCE S256
        bad_auth = self.client.get("/oauth/authorize", params={
            "client_id": cid, "redirect_uri": redir, "code_challenge": "short", "code_challenge_method": "plain",
        })
        self.assertEqual(bad_auth.status_code, 400)

        # 3. Authorize POST (explicit user approval with read-only scopes)
        resp = self.client.post("/oauth/authorize", data={
            "client_id": cid,
            "redirect_uri": redir,
            "state": "st123",
            "code_challenge": challenge,
            "resource": "http://127.0.0.1:54300/mcp",
            "scope": ["amf:read", "amf:fs.read"],
            "decision": "approve",
            "owner_code": self.store.issue_owner_code(),
        }, follow_redirects=False)
        self.assertEqual(resp.status_code, 302)
        code = parse_qs(urlparse(resp.headers["location"]).query)["code"][0]

        # 4. Wrong PKCE verifier must fail
        bad_tok = self.client.post("/oauth/token", data={
            "grant_type": "authorization_code",
            "client_id": cid,
            "redirect_uri": redir,
            "code": code,
            "code_verifier": "wrong_verifier_" + ("x" * 40),
        })
        self.assertEqual(bad_tok.status_code, 400)

        # 5. Valid PKCE verifier issues access + refresh tokens
        tok = self.client.post("/oauth/token", data={
            "grant_type": "authorization_code",
            "client_id": cid,
            "redirect_uri": redir,
            "code": code,
            "code_verifier": verifier,
        })
        self.assertEqual(tok.status_code, 200)
        at = tok.json()["access_token"]
        rt1 = tok.json()["refresh_token"]

        # 6. Scope enforcement: fs.write must be rejected with 403 insufficient_scope
        write_call = {
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "amf_execute", "arguments": {"capability": "machine.fs.write", "action": "write_text"}},
        }
        r_forbid = self.client.post("/mcp", json=write_call, headers={"Authorization": f"Bearer {at}"})
        self.assertEqual(r_forbid.status_code, 403)
        self.assertEqual(r_forbid.json()["error"], "insufficient_scope")

        # 7. Audience mismatch must be rejected with 401
        wrong_aud_tok, _, _ = self.store.sign_access_token(cid, "amf:admin", "https://evil.example/mcp")
        r_aud = self.client.post("/mcp", json=write_call, headers={"Authorization": f"Bearer {wrong_aud_tok}"})
        self.assertEqual(r_aud.status_code, 401)

        # 8. Expired token must be rejected with 401
        exp_tok, _, _ = self.store.sign_access_token(cid, "amf:admin", "http://127.0.0.1:54300/mcp", ttl=-10)
        r_exp = self.client.post("/mcp", json=write_call, headers={"Authorization": f"Bearer {exp_tok}"})
        self.assertEqual(r_exp.status_code, 401)

        # 9. Refresh token rotation + reuse detection
        rot = self.client.post("/oauth/token", data={
            "grant_type": "refresh_token", "client_id": cid, "refresh_token": rt1,
        })
        self.assertEqual(rot.status_code, 200)
        rt2 = rot.json()["refresh_token"]
        self.assertNotEqual(rt1, rt2)

        # Reusing old rt1 fails AND revokes family (rt2 also invalidated)
        reuse = self.client.post("/oauth/token", data={
            "grant_type": "refresh_token", "client_id": cid, "refresh_token": rt1,
        })
        self.assertEqual(reuse.status_code, 400)
        after_reuse = self.client.post("/oauth/token", data={
            "grant_type": "refresh_token", "client_id": cid, "refresh_token": rt2,
        })
        self.assertEqual(after_reuse.status_code, 400)

        # 10. Revocation of access token -> 401
        rev = self.client.post("/oauth/revoke", data={"token": at})
        self.assertEqual(rev.status_code, 200)
        r_rev = self.client.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                                 headers={"Authorization": f"Bearer {at}"})
        self.assertEqual(r_rev.status_code, 401)

    def test_adr0012_projection(self):
        db = Path(self.td.name) / "m0.sqlite3"
        con = sqlite3.connect(db)
        con.execute("""CREATE TABLE operations (
            operation_id TEXT PRIMARY KEY, fingerprint TEXT, capability TEXT,
            capability_version TEXT, action TEXT, state TEXT, policy_decision TEXT,
            policy_version TEXT, effect_digest TEXT, compensation_ref TEXT,
            claimed_at TEXT, started_at TEXT, finished_at TEXT)""")
        con.execute(
            "INSERT INTO operations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ("op-1", "fp-1", "machine.fs.write", "0.1.0", "write_text", "SUCCEEDED",
             "ALLOW", "amf-m0-policy-v1", "dig-1", None, "2026-12-17T10:00:00Z",
             "2026-12-17T10:00:01Z", "2026-12-17T10:00:02Z"),
        )
        con.commit()
        con.close()
        recs = project_m0_receipts(limit=5, db_path=db)
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["schema"], ADR0012_SCHEMA)
        self.assertFalse(recs[0]["provenance"]["competing_ledger"])
        self.assertEqual(recs[0]["receipt_id"], "amf:m0:op-1")


if __name__ == "__main__":
    unittest.main()
