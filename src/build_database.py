"""Build the local DuckDB relational database from cleaned Parquet files.

Run:  python -m src.build_database

Creates data/insurance.duckdb using sql/create_tables.sql (enforced PK/FK/CHECK
constraints), loads tables in foreign-key order, then creates the analytical views in
sql/analytical_views.sql. A constraint violation aborts the load.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

import duckdb

from src import config as C

log = logging.getLogger(__name__)

LOAD_ORDER = ("states", "geo_zones", "customers", "policies", "policy_terms", "quotes",
              "monthly_exposure", "cat_events", "claims", "claim_transactions")


def split_sql(text: str) -> list[str]:
    """Split a SQL script into statements (strips -- comments; no semicolons inside strings)."""
    no_comments = re.sub(r"--[^\n]*", "", text)
    return [s.strip() for s in no_comments.split(";") if s.strip()]


def build(db_path: Path = C.DUCKDB_PATH, clean_dir: Path = C.CLEAN_DIR) -> None:
    if db_path.exists():
        db_path.unlink()
    con = duckdb.connect(str(db_path))
    try:
        for stmt in split_sql((C.SQL_DIR / "create_tables.sql").read_text()):
            con.execute(stmt)
        for t in LOAD_ORDER:
            cols = [r[0] for r in con.execute(f"DESCRIBE {t}").fetchall()]
            path = (clean_dir / f"{t}.parquet").as_posix()
            con.execute(f"INSERT INTO {t} ({', '.join(cols)}) SELECT {', '.join(cols)} FROM read_parquet('{path}')")
            n = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            log.info("loaded %-20s %9s rows", t, f"{n:,}")
        for stmt in split_sql((C.SQL_DIR / "analytical_views.sql").read_text()):
            con.execute(stmt)
        views = [r[0] for r in con.execute(
            "SELECT view_name FROM duckdb_views() WHERE NOT internal ORDER BY 1").fetchall()]
        log.info("created views: %s", ", ".join(views))
    finally:
        con.close()


def connect(read_only: bool = True) -> duckdb.DuckDBPyConnection:
    """Open the project database (read-only by default)."""
    if not C.DUCKDB_PATH.exists():
        raise FileNotFoundError(f"{C.DUCKDB_PATH} not found; run `python -m src.build_database` first")
    return duckdb.connect(str(C.DUCKDB_PATH), read_only=read_only)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    build()
