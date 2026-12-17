# GENESIS — Sovereign Machine Fabric Restoration (2026-12-17)

Source of truth: Amdkn/Aspace_OS_V3 @ `207c788513a09c20be2f6cf753777823acfb5072`,
`10_Tech_OS/machine_fabric` (unchanged). V5 remains a consumer + restorer.
Executed locally on Amd-PC by Antigravity. Hosted Desktop Commander Remote was
kept as fallback (Run key `ASpace Hosted DC Fallback`, untouched).

## Verdict

| Gate | Result 2026-12-17 | Evidence |
|---|---|---|
| Runtime found installed (`~/.aspace/dc`, pinned V3 checkout) | PASS | `dc.ps1 status` ONLINE, 5 services alive, live `/health` per daemon |
| `restore_windows.ps1` (x2, idempotent) | PASS | `{"state":"ONLINE",...,"autostart":true}` both runs, no process killed |
| Offline bridge tests | PASS | `python -m unittest test_sovereign_dc_bridge.py` → OK |
| `smoke_live.py` (V5 stdio → AMF) | PASS (before and after restart) | `V5_STDIO_TO_SOVEREIGN_AMF_PASS` |
| Independent 2nd local MCP client (Streamable HTTP direct) | PASS 7/7 | `evidence/second_client_*.json` |
| fs write in isolated dir + replay without duplication | PASS | same fingerprint, `replayed=true`, mtime unchanged |
| Same operation_id, different payload | REFUSED | `OPERATION_ID_FINGERPRINT_CONFLICT` (HTTP 409), file untouched |
| Process start + replay | PASS | allowlisted `cmd.exe`, replay returns same PID, stdout verified |
| Controlled restart → new dynamic port → clients rediscover | PASS | gateway 54320 → 61947 → 50662, bridge re-reads `runtime.json` |
| Receipt durability across 2 supervisor restarts | PASS | `amf_get_receipt(genesis-7d4d6e0c…-write)` → SUCCEEDED |
| WSL `aspace-riginfinity-dc.service` (UmbrelOS) | PASS | active + enabled, daemon `ready`, bridge child running |
| Native Messaging host (.NET) + manifest + registry | PRESENT | `com.aspace.machine_fabric.m1` → `ASpaceNativeHost.exe` exists |
| Normal Chrome end-to-end | NOT VALIDATED | see Limitations L1 |
| Remote independent client | NOT VALIDATED (prepared only) | see Remote plan |
| Cold Windows/WSL reboot | NOT VALIDATED | Run key present; needs a real reboot |

## Corrections applied (installed copies only, never V3; backups kept)

All applied by `restore_windows.ps1`, idempotent (marker-guarded), anchor-checked,
refuse to patch blindly.

1. **PS 5.1 `$IsWindows`** — the autostart launcher runs `powershell.exe` 5.1 where
   `$IsWindows` is `$null`, so upstream Run-key branches were silently skipped.
   Shim `# genesis-ps51-shim` inserted after `$ErrorActionPreference`.
   Backup: `dc.ps1.pre-genesis-ps51.bak`.
2. **Supervisor ONLINE without browser worker** — the 12 s wait loop fell through
   without failing. Core `state: ONLINE` kept (bridge contract), plus truthful
   `browser_worker: UP | NOT_CONFIRMED` in `runtime.json`. Verified `UP` after restart.
   Backup: `supervisor.py.pre-genesis-worker.bak`.
3. **Dynamic port** — no change needed: discovery via `~/.aspace/dc/run/runtime.json`
   is validated per call (loopback, `/mcp`, port matches manifest). Proven across 2 restarts.
4. **Filesystem authority** — `allowed_root` is still `C:\Users\amado` (the approved
   historical value). Not widened, not narrowed: narrowing needs a human decision.
   Process broker: explicit allowlist (cmd, powershell 5.1, pythonw, git, node, npm, npx).

## Limitations

- **L1 Chrome**: Chrome on Windows ignores registry-declared external extensions that
  are not from the Web Store, so `HKCU\...\Chrome\Extensions\occamkcd…` never loads it.
  The unpacked extension at `%LOCALAPPDATA%\Aspace\Extension` has a manifest `key`
  deriving exactly `occamkcdejbkfmobilobgcloapndicjk` (matches the NM allowed origin).
  Activation requires a human: `chrome://extensions` → Developer mode → Load unpacked.
  Even then, V3 gateway refuses `browser.*` invocation by design until "P3 production
  bridge"; only presence/health is reported.
- **L2 Restart from an agent shell**: an agent tool sandbox may kill child processes
  when its shell ends (observed). Always start detached:
  `Invoke-CimMethod Win32_Process -MethodName Create -Arguments @{CommandLine='cmd.exe /c "%USERPROFILE%\.aspace\dc\launch.cmd"'}`.
- **L3** `amf_get_receipt` covers filesystem receipts only (V3 design); process receipts
  are returned by replay of the same operation.

## Remote private authenticated access (prepared, NOT enabled)

No port opened, no tunnel, no firewall change, no new credential. Proposed design:
gateway stays bound to `127.0.0.1`; a separate authenticating relay listens only on a
private overlay interface (e.g. Tailscale/WireGuard tailnet IP), enforces a bearer token
stored in Windows Credential Manager + device ACL, forwards to the loopback `/mcp`, and
logs to `gateway_usage.sqlite3`. Requires explicit human approval of: overlay network,
token issuance, and which clients/capabilities are granted.

## Restore commands

```powershell
cd $HOME\.aspace\sources\V5-dc-recovery\01_Forkable\FKB00_Runtime\00_A0_Core\aspace-sovereign-dc
pwsh -NoProfile -File .\restore_windows.ps1            # validate/restore, idempotent
powershell -NoProfile -File $HOME\.aspace\dc\dc.ps1 status
python -m unittest test_sovereign_dc_bridge.py
python second_client_live.py                            # live 7-gate proof
# from repo root:
python 01_Forkable\FKB00_Runtime\00_A0_Core\aspace-sovereign-dc\smoke_live.py
wsl -d UmbrelOS -e systemctl is-active aspace-riginfinity-dc.service
```
