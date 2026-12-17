"""Independent second MCP client against the live sovereign AMF gateway.

Talks Streamable HTTP directly (no V5 stdio bridge) to prove that a second,
independent local client can use the same durable runtime. Uses an isolated
test directory under the allowed root; never deletes ledgers or user data.

Gates:
  G1 handshake + tool list
  G2 fs write_text in isolated dir -> SUCCEEDED, receipt persisted
  G3 replay same operation_id -> same receipt, file mtime unchanged (no dup)
  G4 same operation_id with different payload -> refused (fingerprint guard)
  G5 amf_get_receipt survives a fresh MCP session
  G6 fs read_text returns written content
  G7 process start (allowlisted cmd.exe, no shell field) + replay no second PID
"""
from __future__ import annotations

import asyncio
import json
import os
import time
import uuid
from pathlib import Path

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from sovereign_dc_bridge import gateway_url

HOME = Path.home()
RUN = time.strftime("%Y%m%dT%H%M%S")
TEST_DIR = HOME / ".aspace" / "dc-genesis-tests" / RUN
EVIDENCE = Path(__file__).with_name("evidence")


async def call(name: str, args: dict) -> dict:
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False,
                                 timeout=httpx.Timeout(30.0, read=120.0)) as http:
        async with streamable_http_client(gateway_url(), http_client=http) as (r, w, _):
            async with ClientSession(r, w) as s:
                await s.initialize()
                res = await s.call_tool(name, args)
                assert not res.isError, res
                return json.loads(res.content[0].text)


async def main() -> None:
    results: dict[str, object] = {"run": RUN, "client": "second_client_live/streamable-http"}
    root = str(HOME)
    fs_scope, proc_scope = "fs:" + root, "process:root:" + root
    TEST_DIR.mkdir(parents=True, exist_ok=True)

    # G1
    async with httpx.AsyncClient(trust_env=False) as http:
        async with streamable_http_client(gateway_url(), http_client=http) as (r, w, _):
            async with ClientSession(r, w) as s:
                info = await s.initialize()
                tools = sorted(t.name for t in (await s.list_tools()).tools)
    results["G1_handshake"] = {"server": info.serverInfo.name, "tools": tools}
    assert {"amf_execute", "amf_get_receipt", "amf_health"} <= set(tools)

    # G2
    target = TEST_DIR / "canary.txt"
    op = "genesis-" + uuid.uuid4().hex + "-write"
    wargs = dict(capability="machine.fs.write", action="write_text", operation_id=op,
                 payload={"path": str(target), "text": "GENESIS " + RUN},
                 risk_class="reversible_write", scope=fs_scope)
    r1 = await call("amf_execute", wargs)
    assert r1["state"] == "SUCCEEDED", r1
    mtime1 = os.stat(target).st_mtime_ns
    results["G2_write"] = {"operation_id": op, "state": r1["state"], "digest": r1.get("effect_digest")}

    # G3
    await asyncio.sleep(1.2)
    r2 = await call("amf_execute", wargs)
    mtime2 = os.stat(target).st_mtime_ns
    assert r2["state"] == "SUCCEEDED" and r2["fingerprint"] == r1["fingerprint"], r2
    assert mtime1 == mtime2, "replay re-applied the mutation"
    results["G3_replay"] = {"state": r2["state"], "mtime_unchanged": True,
                            "replayed_flag": r2.get("replayed")}

    # G4
    bad = dict(wargs, payload=dict(wargs["payload"], text="TAMPERED"))
    r3 = await call("amf_execute", bad)
    # Invariant: a reused operation_id with a different payload must never mutate.
    assert target.read_text(encoding="utf-8") == "GENESIS " + RUN, r3
    assert os.stat(target).st_mtime_ns == mtime1, r3
    results["G4_conflict"] = {"refused": r3.get("state") != "SUCCEEDED", "response": r3}

    # G5 (fresh session per call() already)
    rec = await call("amf_get_receipt", {"operation_id": op})
    assert rec.get("state") == "SUCCEEDED", rec
    results["G5_receipt"] = {"state": rec["state"], "fingerprint_match": rec.get("fingerprint") == r1["fingerprint"]}

    # G6
    rd = await call("amf_execute", dict(capability="machine.fs.read", action="read_text",
                                        operation_id="genesis-" + uuid.uuid4().hex + "-read",
                                        payload={"path": str(target)}, risk_class="read", scope=fs_scope))
    assert rd["state"] == "SUCCEEDED" and "GENESIS " + RUN in json.dumps(rd), rd
    results["G6_read"] = {"state": rd["state"]}

    # G7
    pop = "genesis-" + uuid.uuid4().hex + "-proc"
    pargs = dict(capability="machine.process.start", action="start", operation_id=pop,
                 payload={"argv": [r"C:\WINDOWS\system32\cmd.exe", "/c", "echo", "GENESIS_PROC_" + RUN],
                          "cwd": str(TEST_DIR)},
                 risk_class="consequential", scope=proc_scope)
    p1 = await call("amf_execute", pargs)
    assert p1["state"] == "SUCCEEDED", p1
    p2 = await call("amf_execute", pargs)
    pid1 = (p1.get("result") or {}).get("pid")
    pid2 = (p2.get("result") or {}).get("pid")
    assert pid1 == pid2, (p1, p2)
    await asyncio.sleep(1.0)
    out = Path(p1["result"]["stdout_ref"]).read_text(errors="replace")
    assert "GENESIS_PROC_" + RUN in out, out
    results["G7_process"] = {"state": p1["state"], "pid": pid1, "replay_same_pid": True, "stdout_ok": True}

    results["verdict"] = "SECOND_CLIENT_LIVE_PASS"
    EVIDENCE.mkdir(exist_ok=True)
    (EVIDENCE / f"second_client_{RUN}.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
