"""Local settings shared by the Databricks, Genie, dashboard and MCP scripts (standard library only).

The Databricks CLI profile name is resolved in this order:
  1. the DATABRICKS_CONFIG_PROFILE environment variable
  2. DATABRICKS_CONFIG_PROFILE in the git-ignored project file `.env` (see `.env.example`)
  3. "DEFAULT" (the Databricks CLI's default profile)
Only the profile *name* is read here; credentials stay in the Databricks CLI's own configuration.
"""
from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = PROJECT_ROOT / ".env"
DEFAULT_PROFILE = "DEFAULT"


def _read_env_file(key: str) -> str | None:
    if not ENV_FILE.exists():
        return None
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            if k.strip() == key:
                return v.strip().strip('"').strip("'") or None
    return None


def databricks_profile() -> str:
    return os.environ.get("DATABRICKS_CONFIG_PROFILE") or _read_env_file("DATABRICKS_CONFIG_PROFILE") or DEFAULT_PROFILE
