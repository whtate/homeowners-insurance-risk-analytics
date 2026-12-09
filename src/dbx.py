"""Thin read-only helper for running SQL on the Databricks SQL warehouse (Statement Execution API).

Authentication comes from an existing Databricks CLI profile, chosen by `src.settings.databricks_profile()`
(environment variable or git-ignored `.env`, default DEFAULT); no credentials are handled here.
"""
from __future__ import annotations

import os
import re
import time
from functools import lru_cache

import pandas as pd
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import Disposition, Format, StatementState

from src.settings import databricks_profile  # noqa: E402

PROFILE = databricks_profile()
CATALOG = "workspace"
SCHEMA = "hoins_risk_analytics"
WAREHOUSE_NAME = "Serverless Starter Warehouse"

_READ_ONLY = re.compile(r"^\s*(SELECT|WITH|SHOW|DESCRIBE)\b", re.IGNORECASE)


@lru_cache(maxsize=1)
def client() -> WorkspaceClient:
    return WorkspaceClient(profile=PROFILE)


@lru_cache(maxsize=1)
def warehouse_id() -> str:
    for wh in client().warehouses.list():
        if wh.name == WAREHOUSE_NAME:
            return wh.id
    raise RuntimeError(f"SQL warehouse '{WAREHOUSE_NAME}' not found")


def query(sql: str, timeout_s: int = 300) -> pd.DataFrame:
    """Run a read-only statement and return a DataFrame (numeric columns converted)."""
    if not _READ_ONLY.match(sql):
        raise ValueError("only read-only SELECT/WITH/SHOW/DESCRIBE statements are allowed")
    w = client()
    resp = w.statement_execution.execute_statement(
        statement=sql, warehouse_id=warehouse_id(), catalog=CATALOG, schema=SCHEMA,
        wait_timeout="50s", disposition=Disposition.INLINE, format=Format.JSON_ARRAY)
    deadline = time.time() + timeout_s
    while resp.status.state in (StatementState.PENDING, StatementState.RUNNING):
        if time.time() > deadline:
            w.statement_execution.cancel_execution(resp.statement_id)
            raise TimeoutError("statement timed out")
        time.sleep(2)
        resp = w.statement_execution.get_statement(resp.statement_id)
    if resp.status.state != StatementState.SUCCEEDED:
        raise RuntimeError(f"statement failed: {resp.status.error.message if resp.status.error else resp.status.state}")
    cols = [c.name for c in resp.manifest.schema.columns]
    types = {c.name: c.type_name.value if c.type_name else "STRING" for c in resp.manifest.schema.columns}
    rows = list(resp.result.data_array or [])
    chunk = resp.result
    while chunk.next_chunk_index is not None:
        chunk = w.statement_execution.get_statement_result_chunk_n(resp.statement_id, chunk.next_chunk_index)
        rows += chunk.data_array or []
    df = pd.DataFrame(rows, columns=cols)
    for c, t in types.items():
        if t in ("INT", "LONG", "SHORT", "BYTE", "DOUBLE", "FLOAT", "DECIMAL"):
            df[c] = pd.to_numeric(df[c])
    return df
