"""Local, read-only MCP server exposing approved insurance analytics tools (stdio transport).

Start (normally launched by Claude Code via .mcp.json):
    .venv/Scripts/python.exe mcp/server.py

This is a LOCAL analytical MCP server backed by the project's DuckDB database and Pandas engine.
It is distinct from the Databricks-managed Genie MCP endpoint documented in mcp/setup.md.
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
# Make tools.py importable without putting the project root (which contains a folder named
# `mcp`) ahead of site-packages; tools.py appends the project root itself.
sys.path.insert(0, str(HERE))

from mcp.server import MCPServer  # noqa: E402  (the installed MCP SDK)
from mcp_types import ToolAnnotations  # noqa: E402

import tools  # noqa: E402

logging.basicConfig(level=logging.WARNING, stream=sys.stderr)  # stdout is reserved for the protocol

server = MCPServer(
    name="insurance-analytics",
    instructions=(
        "Read-only analytics over a SYNTHETIC homeowners insurance portfolio (10 states, 2024-01..2025-12, "
        "claims valued 2025-12-31). Use list_metric_definitions first if unsure. Months are 'YYYY-MM'. "
        "Use validate_analytical_result to independently check numbers produced elsewhere (e.g. by Genie)."
    ),
)

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)

for fn in tools.ALL_TOOLS:
    server.tool(annotations=READ_ONLY)(fn)

if __name__ == "__main__":
    server.run("stdio")
