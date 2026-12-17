# Sovereign Desktop Commander: Machine Fabric bridge

- Canonical Machine Fabric implementation: Amdkn/Aspace_OS_V3, commit
  207c788513a09c20be2f6cf753777823acfb5072, `10_Tech_OS/machine_fabric`.
- Origin: V3 issues #194, #197, #219, #328. No new desktop daemon.
- V5 is a consumer of the existing Windows AMF gateway. AMF remains the
  authority for machine policy, operation IDs, process allowlists, receipts
  and browser leases. RigInfinity may consume the typed MCP surface; this
  change does not claim an integrated RigInfinity execution path.
- The bridge discovers the gateway via ~/.aspace/dc/run/runtime.json and
  validates its loopback URL and port. It does not retry mutations.
  On interrupted operations, query amf_get_receipt with the original ID
  before considering a replay.
- The root MCP configuration adds aspace-sovereign-dc, alongside existing
  desktop-commander for migration compatibility. Do not remove the currently
  working hosted remote channel before a real second-client cutover proof.
- Local prerequisites verified: Python 3.14.2, mcp 1.26.0, fastmcp 2.14.4.
  Run python -m unittest test_sovereign_dc_bridge.py in this directory
  for offline checks; run python smoke_live.py for the live Windows gate.
- Windows restoration on 2026-12-02: pinned sparse V3 clone, runtime installed,
  MCP HTTP handshake and health ONLINE, filesystem write/read/replay with
  unchanged modification time, actual process start/read, separate autostart
  entries for sovereign and hosted fallback.
- Initial start exceeded the launcher's 20-second wait before reaching ONLINE.
  Browser worker registration is not proof of normal Chrome Native Messaging.
  Remote independent client, normal Chrome, crash/restart replay, and
  RigInfinity integration still require their respective gates.

## 2026-12-02 ? restart and browser recovery evidence

- Controlled restart of the newly restored AMF supervisor: previous PID ended,
  new supervisor ONLINE, new loopback port. The installed launcher timeout
  was increased from 20 to 60 seconds; original launcher backed up.
- The previous filesystem receipt (operation 0e94b5f246d44e2fb92704d4289e9845-write)
  was fetched after restart through the V5 stdio bridge. Replay returned SUCCEEDED
  without recreating the removed canary file. This proves controlled restart,
  not every possible crash interleaving.
- Native Messaging manifest was missing despite the old registry entry. The
  canonical installer compiled the real .NET binary, restored the manifest and
  extension files, and a framed hello against the live worker passed.
  Chrome profile settings did not contain the extension at inspection time.
  Native host PASS is not normal Chrome end-to-end acceptance.
- Run restore_windows.ps1 from this folder to restore or validate the pinned
  runtime, preserving the existing hosted startup entry. Use -InstallChrome
  to also rebuild the native host and extension installation. Does not kill
  existing processes, and refuses a different source checkout.

## 2026-12-02 ET ? service environment regression
Interactive MCP smoke passed but the WSL systemd environment reproduced
HTTPX Invalid port on inherited malformed proxy settings. The validated
loopback endpoint now uses an explicit HTTPX client with trust_env=False
and redirects disabled, rather than changing global proxy settings.
Real Windows smoke with malformed proxy variables passed; real RigInfinity
systemd service health and prior receipt through RAP passed. This changes
only the local MCP transport, not host policy or remote authentication.

## WSL local service deployment ? 2026-12-02 ET

The actual UmbrelOS systemd service `aspace-riginfinity-dc.service` is
installed and enabled, with a dedicated executable under the WSL local bin
directory, and the existing RigInfinity state directory. It uses the merged
native daemon and this loopback-only bridge, no public listener. The unit
limits restart storms (3 attempts in 300 s), sets UMask 0077 and never
changes AMF host policy. A second invocation through the persistent service
returned ONLINE and the prior durable receipt SUCCEEDED. Cold Windows/WSL
reboot has not been tested, and WSL startup is not Windows startup.

Run the installer from WSL, with explicit paths to a tested binary and
Windows Python/bridge. `--check` validates the existing unit, binary digest,
active/enabled state, and discovery PID without modifying it. Existing units
and daemon sockets are never automatically replaced. Stop/disable with
`systemctl disable --now aspace-riginfinity-dc.service`; retain state.

Agent session automatic toolset selection, normal Chrome extension activation,
and an independent external remote client are still separate gates. No new SSH
credentials, firewall changes or public tunnel were created.

## 2026-12-17 GENESIS restoration

See GENESIS_RESTORATION.md: runtime ONLINE, independent second client 7/7, receipts durable across 2 restarts, PS 5.1 and browser-worker truthfulness patches via restore_windows.ps1. Normal Chrome, remote client and cold reboot remain open gates.

