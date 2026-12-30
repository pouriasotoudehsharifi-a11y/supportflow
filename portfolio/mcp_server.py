"""Read-only, tenant-bound MCP stdio server. Requires optional `mcp` package."""

import os
from mcp.server.fastmcp import FastMCP
from .support import search
from . import core, domain

core.init()

# Identity is fixed by server configuration, never selected by model arguments.
OWNER = os.environ.get("MCP_TENANT", "acme")
mcp = FastMCP("SupportFlow read-only tools")


@mcp.tool()
def search_runbooks(query: str) -> list[dict]:
    """Search this tenant's current runbooks."""
    return search(OWNER, query)


@mcp.tool()
def get_service_status(service: str) -> str:
    """Read this tenant's configured service status."""
    return domain.statuses(OWNER).get(service, "unknown")


@mcp.tool()
def get_ticket_history(query: str) -> list[dict]:
    """Search local ticket summaries for this tenant."""
    return [
        {"id": r["id"], "summary": r["summary"], "created_at": r["created_at"]}
        for r in domain.records(OWNER, "support")
        if query.casefold() in r["summary"].casefold()
    ]


if __name__ == "__main__":
    mcp.run(transport="stdio")
