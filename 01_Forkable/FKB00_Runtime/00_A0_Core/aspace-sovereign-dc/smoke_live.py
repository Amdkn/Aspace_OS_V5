"""Exercise the real V5 stdio adapter, not a mock gateway."""
import asyncio
import json
import pathlib
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    root = pathlib.Path(__file__).resolve().parents[4]
    config = json.loads((root / ".mcp.json").read_text())["mcpServers"]["aspace-sovereign-dc"]
    params = StdioServerParameters(command=config["command"], args=config["args"], cwd=str(root))
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as session:
            await session.initialize()
            names = {t.name for t in (await session.list_tools()).tools}
            assert names == {"amf_presence", "amf_health", "amf_capabilities",
                             "amf_execute", "amf_get_receipt", "amf_usage"}, names
            health = await session.call_tool("amf_health", {})
            assert not health.isError, health
            data = json.loads(health.content[0].text)
            assert data["aggregate"] == "ONLINE", data
            print("V5_STDIO_TO_SOVEREIGN_AMF_PASS", sorted(names), flush=True)


if __name__ == "__main__":
    asyncio.run(main())
