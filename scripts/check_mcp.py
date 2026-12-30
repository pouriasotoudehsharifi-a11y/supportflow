"""Verify the actual MCP transport, discovery and a tenant-scoped tool call."""

import asyncio
import os
import sys
import tempfile
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


async def main():
    with tempfile.TemporaryDirectory() as temp:
        env = {
            **os.environ,
            "PORTFOLIO_DB": str(Path(temp) / "mcp.sqlite3"),
            "MCP_TENANT": "north",
        }
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "portfolio.mcp_server"],
            cwd=str(ROOT),
            env=env,
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                names = {t.name for t in (await session.list_tools()).tools}
                assert names == {
                    "search_runbooks",
                    "get_service_status",
                    "get_ticket_history",
                }
                result = await session.call_tool("search_runbooks", {"query": "VPN"})
                text = " ".join(getattr(c, "text", "") for c in result.content)
                assert "north-vpn" in text and "acme-vpn" not in text
                print("PASS: MCP initialize, tools/list and customer-scoped tools/call")


if __name__ == "__main__":
    asyncio.run(main())
