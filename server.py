#!/usr/bin/env python3
"""BlackBox FastMCP server entrypoint (stdio transport for Zed and other MCP clients)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from blackbox import mcp  # noqa: E402


if __name__ == "__main__":
    mcp.run()
