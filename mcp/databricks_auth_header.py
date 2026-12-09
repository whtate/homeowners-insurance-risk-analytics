"""Claude Code `headersHelper` for the Databricks-managed Genie MCP endpoint.

Prints a JSON object {"Authorization": "Bearer <short-lived OAuth token>"} to stdout, obtained from
an existing Databricks CLI profile (DATABRICKS_CONFIG_PROFILE from the environment or the project's git-ignored
`.env`; default DEFAULT). Claude Code
runs this on each connection; the token is never written to disk or committed.
"""
from __future__ import annotations

import json
import logging
import os
import sys

logging.disable(logging.CRITICAL)  # stdout must contain only the JSON object

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root (absolute: cwd may differ)

try:
    from databricks.sdk.core import Config

    from src.settings import databricks_profile

    cfg = Config(profile=databricks_profile())
    headers = cfg.authenticate()
    print(json.dumps({"Authorization": headers["Authorization"]}))
except Exception as exc:  # report the error type only, never secrets
    print(f"auth helper failed: {type(exc).__name__}", file=sys.stderr)
    sys.exit(1)
