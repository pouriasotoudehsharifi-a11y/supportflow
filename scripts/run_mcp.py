"""MCP launcher that works even when the client has a different working directory."""

import os
import sys
from pathlib import Path
from dotenv import load_dotenv

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
os.chdir(root)
load_dotenv(root / ".env", override=False)
os.environ.setdefault("PORTFOLIO_DB", str(root / "data" / "support.sqlite3"))
from portfolio.mcp_server import mcp

if __name__ == "__main__":
    mcp.run(transport="stdio")
