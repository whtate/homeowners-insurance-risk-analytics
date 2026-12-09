"""Provision and run the Databricks side of the project using the Databricks SDK.

Usage (from the project root, after the local pipeline has run):
    python databricks/setup.py                # upload, import notebooks, create/update job, run it
    python databricks/setup.py --no-run       # provision only

Run as a script (not `-m`): a local package named `databricks` would shadow the SDK namespace.

Authentication: uses an existing Databricks CLI profile (DATABRICKS_CONFIG_PROFILE from the environment or the
git-ignored `.env`; default DEFAULT). No tokens are read or stored by this script.

Resources (all prefixed / scoped for easy removal, see docs/architecture.md#cleanup):
    schema  workspace.hoins_risk_analytics
    volume  workspace.hoins_risk_analytics.landing
    folder  /Workspace/Users/<you>/hoins_risk_analytics
    job     hoins_risk_analytics_pipeline  (serverless; schedule created PAUSED)
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import logging
import os
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))  # project root AFTER site-packages

import pandas as pd
from databricks.sdk import WorkspaceClient
from databricks.sdk.service import catalog, jobs, workspace

from src import config as C
from src.clean_data import FOREIGN_KEYS, PRIMARY_KEYS
from src.build_database import LOAD_ORDER
from src.data_dictionary import TABLES, VIEWS

log = logging.getLogger(__name__)

from src.settings import databricks_profile  # noqa: E402

PROFILE = databricks_profile()
CATALOG = "workspace"
SCHEMA = "hoins_risk_analytics"
VOLUME = "landing"
JOB_NAME = "hoins_risk_analytics_pipeline"
NOTEBOOKS = ("01_ingest_delta_tables", "02_build_reporting_layer", "03_validate_pipeline")
NB_DIR = C.PROJECT_ROOT / "databricks" / "notebooks"

CHECK_CONSTRAINTS = [
    ("policies", "chk_policies_premium_positive", "annual_premium > 0"),
    ("policies", "chk_policies_coverage_positive", "coverage_amount > 0"),
    ("policy_terms", "chk_terms_dates", "term_expiration_date > term_effective_date"),
    ("quotes", "chk_quotes_premium_positive", "quoted_premium > 0"),
    ("quotes", "chk_quotes_bound_link", "(conversion_status = 'Bound') = (bound_policy_id IS NOT NULL)"),
    ("monthly_exposure", "chk_exposure_bounds", "earned_exposure > 0 AND earned_exposure <= 1.0001"),
    ("monthly_exposure", "chk_exposure_first_of_month", "day(reporting_month) = 1"),
    ("claims", "chk_claims_nonnegative", "paid_loss >= 0 AND outstanding_reserves >= 0"),
    ("claims", "chk_claims_incurred", "abs(incurred_loss - paid_loss - outstanding_reserves) < 0.01"),
    ("claims", "chk_claims_report_after_loss", "report_date >= claim_date"),
]


def schema_metadata() -> dict:
    return {
        "load_order": list(LOAD_ORDER),
        "tables": TABLES,
        "views": VIEWS,
        "primary_keys": PRIMARY_KEYS,
        "foreign_keys": FOREIGN_KEYS,
        "check_constraints": CHECK_CONSTRAINTS,
    }


def expected_controls() -> dict:
    """Control totals computed locally from the cleaned Parquet files (independent of Databricks)."""
    counts, totals, sqls = {}, {}, {}
    for t in LOAD_ORDER:
        counts[t] = int(len(pd.read_parquet(C.CLEAN_DIR / f"{t}.parquet", columns=None)))
    e = pd.read_parquet(C.CLEAN_DIR / "monthly_exposure.parquet")
    c = pd.read_parquet(C.CLEAN_DIR / "claims.parquet")
    pt = pd.read_parquet(C.CLEAN_DIR / "policy_terms.parquet")
    totals["earned_premium"] = round(float(e.earned_premium.sum()), 2)
    sqls["earned_premium"] = "SELECT SUM(earned_premium) FROM monthly_exposure"
    totals["incurred_loss"] = round(float(c.incurred_loss.sum()), 2)
    sqls["incurred_loss"] = "SELECT SUM(incurred_loss) FROM claims"
    totals["written_premium"] = round(float(pt.written_premium.sum()), 2)
    sqls["written_premium"] = "SELECT SUM(written_premium) FROM policy_terms"
    totals["view_incurred_equals_table"] = totals["incurred_loss"]
    sqls["view_incurred_equals_table"] = "SELECT SUM(incurred_loss) FROM v_monthly_performance"
    totals["view_earned_premium_equals_table"] = totals["earned_premium"]
    sqls["view_earned_premium_equals_table"] = "SELECT SUM(earned_premium) FROM v_monthly_performance"
    return {"row_counts": counts, "control_totals": totals, "control_totals_sql": sqls}


def ensure_uc(w: WorkspaceClient) -> None:
    if SCHEMA not in [s.name for s in w.schemas.list(catalog_name=CATALOG)]:
        w.schemas.create(name=SCHEMA, catalog_name=CATALOG, comment="Synthetic homeowners insurance portfolio project. Safe to drop.")
        log.info("created schema %s.%s", CATALOG, SCHEMA)
    if VOLUME not in [v.name for v in w.volumes.list(catalog_name=CATALOG, schema_name=SCHEMA)]:
        w.volumes.create(catalog_name=CATALOG, schema_name=SCHEMA, name=VOLUME, volume_type=catalog.VolumeType.MANAGED)
        log.info("created volume %s", VOLUME)


def upload(w: WorkspaceClient) -> None:
    base = f"/Volumes/{CATALOG}/{SCHEMA}/{VOLUME}"
    for t in LOAD_ORDER:
        with open(C.CLEAN_DIR / f"{t}.parquet", "rb") as fh:
            w.files.upload(f"{base}/{t}.parquet", fh, overwrite=True)
        log.info("uploaded %s.parquet", t)
    cfg = {
        "schema_metadata.json": json.dumps(schema_metadata(), indent=1).encode(),
        "expected_controls.json": json.dumps(expected_controls(), indent=1).encode(),
        "analytical_views.sql": (C.SQL_DIR / "analytical_views.sql").read_bytes(),
    }
    for name, data in cfg.items():
        w.files.upload(f"{base}/config/{name}", io.BytesIO(data), overwrite=True)
    log.info("uploaded config files")


def import_notebooks(w: WorkspaceClient) -> str:
    folder = f"/Workspace/Users/{w.current_user.me().user_name}/{SCHEMA}"
    w.workspace.mkdirs(folder)
    for nb in NOTEBOOKS:
        src = (NB_DIR / f"{nb}.py").read_bytes()
        w.workspace.import_(path=f"{folder}/{nb}", content=base64.b64encode(src).decode(),
                            format=workspace.ImportFormat.SOURCE, language=workspace.Language.PYTHON, overwrite=True)
    log.info("imported notebooks to %s", folder)
    return folder


def upsert_job(w: WorkspaceClient, folder: str) -> int:
    params = {"catalog": CATALOG, "schema": SCHEMA}
    tasks, prev = [], None
    for nb in NOTEBOOKS:
        tasks.append(jobs.Task(
            task_key=nb,
            notebook_task=jobs.NotebookTask(notebook_path=f"{folder}/{nb}", base_parameters=params),
            depends_on=[jobs.TaskDependency(task_key=prev)] if prev else None,
            timeout_seconds=1800,
        ))
        prev = nb
    settings = dict(
        name=JOB_NAME, tasks=tasks, max_concurrent_runs=1,
        schedule=jobs.CronSchedule(quartz_cron_expression="0 0 6 ? * MON", timezone_id="America/New_York",
                                   pause_status=jobs.PauseStatus.PAUSED),
        tags={"project": "hoins_risk_analytics"},
    )
    existing = [j for j in w.jobs.list(name=JOB_NAME)]
    if existing:
        job_id = existing[0].job_id
        w.jobs.reset(job_id=job_id, new_settings=jobs.JobSettings(**settings))
        log.info("updated job %s (%s)", JOB_NAME, job_id)
    else:
        job_id = w.jobs.create(**settings).job_id
        log.info("created job %s (%s)", JOB_NAME, job_id)
    return job_id


def run_job(w: WorkspaceClient, job_id: int) -> jobs.Run:
    log.info("running job %s (serverless) ...", job_id)
    run = w.jobs.run_now_and_wait(job_id=job_id)
    for t in run.tasks or []:
        log.info("task %-28s %s %s", t.task_key, t.state.result_state, t.state.state_message or "")
    log.info("run url: %s", run.run_page_url)
    return run


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-run", action="store_true")
    args = ap.parse_args()
    w = WorkspaceClient(profile=PROFILE)
    ensure_uc(w)
    upload(w)
    folder = import_notebooks(w)
    job_id = upsert_job(w, folder)
    if not args.no_run:
        run = run_job(w, job_id)
        if run.state.result_state != jobs.RunResultState.SUCCESS:
            raise SystemExit(f"job failed: {run.state.state_message}")


if __name__ == "__main__":
    main()
