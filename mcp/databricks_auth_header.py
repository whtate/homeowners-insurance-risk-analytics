"""Claude Code `headersHelper` for the Databricks-managed Genie MCP endpoint.

Prints a JSON object {"Authorization": "Bearer <short-lived OAuth token>"} to stdout, obtained from
the existing Databricks CLI profile (DATABRICKS_CONFIG_PROFILE, default `kin-portfolio`). Claude Code
runs this on each connection; the token is never written to disk or committed.
"""
from __future__ import annotations

import json
import logging
import os
import sys

logging.disable(logging.CRITICAL)  # stdout must contain only the JSON object

try:
    from databricks.sdk.core import Config

    cfg = Config(profile=os.environ.get("DATABRICKS_CONFIG_PROFILE", "kin-portfolio"))
    headers = cfg.authenticate()
    print(json.dumps({"Authorization": headers["Authorization"]}))
except Exception as exc:  # report the error type only, never secrets
    print(f"auth helper failed: {type(exc).__name__}", file=sys.stderr)
    sys.exit(1)
