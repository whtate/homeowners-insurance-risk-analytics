"""Write the project-scoped Claude Code MCP config (.mcp.json, git-ignored).

Usage:  python mcp/configure_claude.py

Registers two clearly separate MCP servers:
  insurance-analytics  LOCAL stdio server (mcp/server.py) over DuckDB/Pandas, read-only.
  databricks-genie     DATABRICKS-MANAGED MCP endpoint for this project's Genie space
                       (https://<workspace>/api/2.0/mcp/genie/<space_id>), authenticated per
                       connection by mcp/databricks_auth_header.py (OAuth via CLI profile).
The Databricks-managed SQL MCP endpoint (/api/2.0/mcp/sql) is intentionally NOT registered:
its execute_sql tool allows writes/DDL, which violates the project's least-privilege rule.
The generated file contains the workspace URL, so it is git-ignored; see
mcp/configuration.example.json for the committed template.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    from databricks.sdk.core import Config

    sys.path.append(str(Path(__file__).resolve().parents[1]))
    from src.settings import databricks_profile

    host = Config(profile=databricks_profile()).host.rstrip("/")
    space_id = (ROOT / "genie" / "space_id.txt").read_text().strip()
    # Absolute paths: the headersHelper shell does not necessarily start in the project directory.
    py = (ROOT / (".venv/Scripts/python.exe" if sys.platform == "win32" else ".venv/bin/python")).as_posix()
    helper = (ROOT / "mcp" / "databricks_auth_header.py").as_posix()
    server = (ROOT / "mcp" / "server.py").as_posix()
    cfg = {
        "mcpServers": {
            "insurance-analytics": {"type": "stdio", "command": py, "args": [server]},
            "databricks-genie": {
                "type": "http",
                "url": f"{host}/api/2.0/mcp/genie/{space_id}",
                "headersHelper": f'"{py}" "{helper}"',
            },
        }
    }
    (ROOT / ".mcp.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    print("wrote .mcp.json (git-ignored)")


if __name__ == "__main__":
    main()
