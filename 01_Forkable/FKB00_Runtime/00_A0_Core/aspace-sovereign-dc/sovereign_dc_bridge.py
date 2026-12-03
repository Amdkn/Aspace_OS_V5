"""V5 stdio adapter to the sovereign Windows Machine Fabric gateway.

The existing AMF daemon owns policy, operations and receipts. This adapter
never starts a second daemon or retries a consequential operation.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import urlsplit

SOURCE_COMMIT = "207c788513a09c20be2f6cf753777823acfb5072"
TOOLS = frozenset({"amf_presence", "amf_health", "amf_capabilities",
                   "amf_execute", "amf_get_receipt", "amf_usage"})


def gateway_url(manifest: Path | None = None) -> str:
    path = manifest or Path.home() / ".aspace" / "dc" / "run" / "runtime.json"
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if data.get("schema") != "aspace.dc.runtime.v1" or data.get("state") != "ONLINE":
        raise RuntimeError("Sovereign DC manifest is not ONLINE")
    u = urlsplit(data["gateway_url"])
    if (u.scheme != "http" or u.hostname != "127.0.0.1" or
            u.username or u.password or u.path != "/mcp" or u.query or
            u.fragment or not u.port or u.port != data.get("ports", {}).get("gateway")):
        raise RuntimeError("Refusing noncanonical AMF loopback endpoint")
    return data["gateway_url"]


async def forward(name: str, arguments: dict) -> dict:
    if name not in TOOLS:
        raise ValueError("Unknown AMF tool")
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    # Validate the manifest before constructing the local-only HTTP client.
    # HTTPX otherwise parses even malformed inherited proxies at startup.
    url = gateway_url()
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False,
                                 timeout=httpx.Timeout(30.0, read=300.0)) as http:
        async with streamable_http_client(url, http_client=http) as (reader, writer, _):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                result = await session.call_tool(name, arguments)
                if result.isError:
                    raise RuntimeError("AMF returned an MCP error; inspect receipt before retry")
                if len(result.content) != 1 or result.content[0].type != "text":
                    raise RuntimeError("Unexpected AMF response")
                return json.loads(result.content[0].text)


def serve() -> None:
    os.environ["FASTMCP_CHECK_FOR_UPDATES"] = "off"
    from fastmcp import FastMCP
    app = FastMCP("aspace-sovereign-dc")

    @app.tool
    async def amf_presence() -> dict:
        return await forward("amf_presence", {})

    @app.tool
    async def amf_health() -> dict:
        return await forward("amf_health", {})

    @app.tool
    async def amf_capabilities() -> dict:
        return await forward("amf_capabilities", {})

    @app.tool
    async def amf_execute(capability: str, action: str, operation_id: str,
                          payload: dict, risk_class: str = "consequential",
                          scope: str = "default", precondition: dict | None = None) -> dict:
        """Execute through AMF policy; preserve the operation ID on reconnect."""
        if not operation_id.strip():
            raise ValueError("operation_id required")
        return await forward("amf_execute", {
            "capability": capability, "action": action, "operation_id": operation_id,
            "payload": payload, "risk_class": risk_class, "scope": scope,
            "precondition": precondition})

    @app.tool
    async def amf_get_receipt(operation_id: str) -> dict:
        return await forward("amf_get_receipt", {"operation_id": operation_id})

    @app.tool
    async def amf_usage(limit: int = 100) -> dict:
        return await forward("amf_usage", {"limit": limit})

    app.run(transport="stdio", show_banner=False)


if __name__ == "__main__":
    serve()
