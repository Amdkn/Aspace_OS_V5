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
