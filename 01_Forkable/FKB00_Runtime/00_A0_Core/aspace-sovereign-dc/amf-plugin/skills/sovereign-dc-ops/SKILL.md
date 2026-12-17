---
name: sovereign-dc-ops
description: Restore, diagnose, and operate A'Space Sovereign Desktop Commander (AMF V3/V5 + OpenAI Secure MCP Tunnel + OAuth 2.1 + ADR 0012 receipts).
---

# A'Space Sovereign DC Operations

## Restoration (Idempotent)
1. Validate AMF core runtime:
   `pwsh -NoProfile -File restore_windows.ps1`
2. Validate or install OpenAI Secure MCP Tunnel (`v0.0.23`, SHA256-verified):
   `pwsh -NoProfile -File install_openai_tunnel.ps1 -CheckOnly`
3. Verify relay & OAuth 2.1 health:
   `Invoke-RestMethod http://127.0.0.1:54300/health`
   `Invoke-RestMethod http://127.0.0.1:54300/.well-known/oauth-protected-resource`

## Safety Invariants
- Never expose the raw dynamic AMF gateway port directly.
- Never embed API keys, OAuth signing keys, or bearer tokens in git or plugin ZIPs.
- Preserve `m0.sqlite3` as the single receipt ledger (project read-only via `adr0012_receipt_bridge.py`).
- Preserve client-side confirmation prompts for write/process mutations.
- Keep Desktop Commander Remote as fallback until ChatGPT/Codex cutover is verified end-to-end.
