"""Profile, clean and validate the raw synthetic tables.

Run:  python -m src.clean_data

Reads data/raw/*.csv, writes data/clean/*.parquet and reports/data_quality_report.csv.
The cleaning logic does NOT read the injection manifest; it detects issues from the data.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd

from src import config as C

log = logging.getLogger(__name__)

TABLES = ("states", "geo_zones", "customers", "policies", "policy_terms", "quotes",
          "monthly_exposure", "cat_events", "claims", "claim_transactions")
PRIMARY_KEYS: dict[str, list[str]] = {
    "states": ["state_code"], "geo_zones": ["geo_zone_id"], "customers": ["customer_id"],
    "policies": ["policy_id"], "policy_terms": ["term_id"], "quotes": ["quote_id"],
    "monthly_exposure": ["policy_id", "reporting_month"], "cat_events": ["cat_event_id"],
    "claims": ["claim_id"], "claim_transactions": ["transaction_id"],
}
# (child table, child column, parent table, parent column)
FOREIGN_KEYS: list[tuple[str, str, str, str]] = [
    ("geo_zones", "state_code", "states", "state_code"),
    ("policies", "customer_id", "customers", "customer_id"),
    ("policies", "state", "states", "state_code"),
    ("policies", "geo_zone_id", "geo_zones", "geo_zone_id"),
    ("policy_terms", "policy_id", "policies", "policy_id"),
    ("quotes", "state", "states", "state_code"),
    ("quotes", "bound_policy_id", "policies", "policy_id"),
    ("monthly_exposure", "policy_id", "policies", "policy_id"),
    ("monthly_exposure", "term_id", "policy_terms", "term_id"),
    ("claims", "policy_id", "policies", "policy_id"),
    ("claims", "term_id", "policy_terms", "term_id"),
    ("claims", "cat_event_id", "cat_events", "cat_event_id"),
    ("claim_transactions", "claim_id", "claims", "claim_id"),
]
DATE_COLUMNS = {
    "policies": ["original_inception_date", "policy_effective_date", "policy_expiration_date", "cancel_date"],
    "policy_terms": ["term_effective_date", "term_expiration_date", "cancel_date"],
    "quotes": ["quote_date"], "monthly_exposure": ["reporting_month"], "cat_events": ["event_date"],
    "claims": ["claim_date", "report_date", "closed_date"], "claim_transactions": ["transaction_date"],
    "customers": ["customer_since"],
}


@dataclass
class CheckResult:
    check: str
    table: str
    failed_rows: int
    total_rows: int
    severity: str          # "error" blocks downstream use; "warning" is documented
    detail: str = ""

    @property
    def status(self) -> str:
        return "PASS" if self.failed_rows == 0 else ("FAIL" if self.severity == "error" else "WARN")


def load_raw() -> dict[str, pd.DataFrame]:
    out = {}
    for t in TABLES:
        df = pd.read_csv(C.RAW_DIR / f"{t}.csv", low_memory=False)
        for col in DATE_COLUMNS.get(t, []):
            df[col] = pd.to_datetime(df[col], errors="coerce")
        out[t] = df
    return out


# --------------------------------------------------------------------------------------
# Profiling (issue detection on raw data)
# --------------------------------------------------------------------------------------
def profile(raw: dict[str, pd.DataFrame]) -> list[CheckResult]:
    res: list[CheckResult] = []
    for t, df in raw.items():
        res.append(CheckResult("exact_duplicate_rows", t, int(df.duplicated().sum()), len(df), "warning",
                               "raw layer; removed by cleaning"))
        nulls = df.isna().sum()
        expected_nullable = {"cancel_date", "closed_date", "cat_event_id", "bound_policy_id", "rate_change_pct",
                             "prior_term_id"}
        for col, n in nulls.items():
            if n and col not in expected_nullable:
                res.append(CheckResult(f"null_values:{col}", t, int(n), len(df), "warning"))
    q = raw["quotes"]
    bad_state = ~q["state"].isin(C.STATE_CODES)
    res.append(CheckResult("nonstandard_state_code", "quotes", int(bad_state.sum()), len(q), "warning",
                           f"examples: {sorted(q.loc[bad_state, 'state'].unique())[:5]}"))
    c = raw["claims"]
    bad_type = ~c["claim_type"].isin(C.CLAIM_TYPES)
    res.append(CheckResult("nonstandard_claim_type", "claims", int(bad_type.sum()), len(c), "warning",
                           f"examples: {sorted(c.loc[bad_type, 'claim_type'].unique())[:4]}"))
    return res


# --------------------------------------------------------------------------------------
# Cleaning
# --------------------------------------------------------------------------------------
def standardize_claim_type(s: pd.Series) -> pd.Series:
    lookup = {ct.lower(): ct for ct in C.CLAIM_TYPES}
    return s.astype("string").str.strip().str.lower().map(lookup)


def clean(raw: dict[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    out = {k: v.drop_duplicates().reset_index(drop=True) for k, v in raw.items()}
    q = out["quotes"]
    q["state"] = q["state"].astype("string").str.strip().str.upper()
    q["construction_type"] = q["construction_type"].fillna("Unknown")
    out["quotes"] = q.drop_duplicates().reset_index(drop=True)   # re-dedupe after standardizing
    c = out["claims"]
    std = standardize_claim_type(c["claim_type"])
    unmapped = std.isna().sum()
    if unmapped:
        raise ValueError(f"{unmapped} claim_type values could not be mapped to the canonical list")
    c["claim_type"] = std.astype(str)
    # property_age left NULL where missing (not imputed); analysis buckets it as 'Unknown'
    for t in ("policies",):
        out[t]["property_age"] = out[t]["property_age"].astype("Int64")
        out[t]["year_built"] = out[t]["year_built"].astype("Int64")
    return out


# --------------------------------------------------------------------------------------
# Validation checks on the cleaned model (also used by tests)
# --------------------------------------------------------------------------------------
def run_checks(t: dict[str, pd.DataFrame]) -> list[CheckResult]:
    res: list[CheckResult] = []
    for table, pk in PRIMARY_KEYS.items():
        df = t[table]
        n = int(df.duplicated(subset=pk).sum() + df[pk].isna().any(axis=1).sum())
        res.append(CheckResult(f"primary_key_unique:{'+'.join(pk)}", table, n, len(df), "error"))
    for child, ccol, parent, pcol in FOREIGN_KEYS:
        vals = t[child][ccol].dropna()
        orphan = int((~vals.isin(t[parent][pcol])).sum())
        res.append(CheckResult(f"foreign_key:{ccol}->{parent}.{pcol}", child, orphan, len(t[child]), "error"))

    p, pt, e, c, tx, q = (t[k] for k in ("policies", "policy_terms", "monthly_exposure", "claims",
                                         "claim_transactions", "quotes"))
    money = [("policies", "annual_premium"), ("policy_terms", "written_premium"), ("quotes", "quoted_premium"),
             ("monthly_exposure", "earned_premium"), ("claims", "paid_loss"), ("claims", "outstanding_reserves"),
             ("claims", "incurred_loss"), ("policies", "coverage_amount")]
    for table, col in money:
        res.append(CheckResult(f"non_negative:{col}", table, int((t[table][col] < 0).sum()), len(t[table]), "error"))
    res.append(CheckResult("incurred_equals_paid_plus_reserve", "claims",
                           int((abs(c.incurred_loss - c.paid_loss - c.outstanding_reserves) > 0.01).sum()), len(c), "error"))
    agg = tx.groupby("claim_id").agg(paid=("paid_amount", "sum"), res=("reserve_change", "sum"))
    m = c.set_index("claim_id").join(agg)
    res.append(CheckResult("claim_paid_reconciles_to_transactions", "claims",
                           int((abs(m.paid_loss - m.paid) > 0.01).sum()), len(c), "error"))
    res.append(CheckResult("claim_reserve_reconciles_to_transactions", "claims",
                           int((abs(m.outstanding_reserves - m.res) > 0.01).sum()), len(c), "error"))
    res.append(CheckResult("closed_claims_have_zero_reserve", "claims",
                           int(((c.claim_status != "Open") & (c.outstanding_reserves != 0)).sum()), len(c), "error"))
    # claim must occur during the term it is attached to, inside the reporting window
    ct = c.merge(pt[["term_id", "term_effective_date", "term_expiration_date", "cancel_date"]], on="term_id")
    end = ct.cancel_date.fillna(ct.term_expiration_date)
    bad = (ct.claim_date < ct.term_effective_date) | (ct.claim_date >= end)
    res.append(CheckResult("claim_date_within_term_coverage", "claims", int(bad.sum()), len(c), "error"))
    win = (c.claim_date < pd.Timestamp(C.WINDOW_START)) | (c.claim_date > pd.Timestamp(C.WINDOW_END))
    res.append(CheckResult("claim_date_in_reporting_window", "claims", int(win.sum()), len(c), "error"))
    res.append(CheckResult("report_date_not_before_claim_date", "claims", int((c.report_date < c.claim_date).sum()), len(c), "error"))
    # exposure grain and bounds
    res.append(CheckResult("exposure_month_is_first_of_month", "monthly_exposure",
                           int((e.reporting_month.dt.day != 1).sum()), len(e), "error"))
    res.append(CheckResult("earned_exposure_between_0_and_1", "monthly_exposure",
                           int(((e.earned_exposure <= 0) | (e.earned_exposure > 1.0001)).sum()), len(e), "error"))
    outside = (e.reporting_month < pd.Timestamp(C.WINDOW_START)) | (e.reporting_month > pd.Timestamp(C.WINDOW_END))
    res.append(CheckResult("exposure_month_in_reporting_window", "monthly_exposure", int(outside.sum()), len(e), "error"))
    # earned premium attributed to a term must not exceed its written premium (tolerance: rounding)
    # Note: monthly rows carry the term in force at month end; a renewal month mixes two terms, so check at policy level.
    ep_pol = e.groupby("policy_id").earned_premium.sum()
    wp_pol = pt.groupby("policy_id").written_premium.sum()
    over = (ep_pol - wp_pol.reindex(ep_pol.index)) > 1.0
    res.append(CheckResult("earned_premium_not_above_written", "policies", int(over.sum()), len(ep_pol), "error"))
    # quote integrity
    bound = q.conversion_status == "Bound"
    res.append(CheckResult("bound_quote_has_policy", "quotes", int((bound & q.bound_policy_id.isna()).sum()), len(q), "error"))
    res.append(CheckResult("unbound_quote_has_no_policy", "quotes", int((~bound & q.bound_policy_id.notna()).sum()), len(q), "error"))
    res.append(CheckResult("bound_policy_id_unique", "quotes", int(q.bound_policy_id.dropna().duplicated().sum()), len(q), "error"))
    # date logic on policies / terms
    res.append(CheckResult("term_expiration_after_effective", "policy_terms",
                           int((pt.term_expiration_date <= pt.term_effective_date).sum()), len(pt), "error"))
    res.append(CheckResult("null_property_age", "policies", int(p.property_age.isna().sum()), len(p), "warning",
                           "kept NULL; bucketed as 'Unknown' in analysis"))
    res.append(CheckResult("unknown_construction_type", "quotes", int((q.construction_type == "Unknown").sum()), len(q),
                           "warning", "missing in source; labelled 'Unknown'"))
    return res


def results_frame(results: list[CheckResult], stage: str) -> pd.DataFrame:
    return pd.DataFrame([{"stage": stage, "table": r.table, "check": r.check, "failed_rows": r.failed_rows,
                          "total_rows": r.total_rows, "severity": r.severity, "status": r.status,
                          "detail": r.detail} for r in results])


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    raw = load_raw()
    prof = results_frame(profile(raw), "raw_profile")
    cleaned = clean(raw)
    checks = results_frame(run_checks(cleaned), "clean_validation")
    report = pd.concat([prof, checks], ignore_index=True)
    C.REPORTS_DIR.mkdir(exist_ok=True)
    report.to_csv(C.REPORTS_DIR / "data_quality_report.csv", index=False)
    C.CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    for name, df in cleaned.items():
        df.to_parquet(C.CLEAN_DIR / f"{name}.parquet", index=False)
        log.info("clean/%s.parquet rows=%s (raw %s)", name, f"{len(df):,}", f"{len(raw[name]):,}")
    failures = checks[checks.status == "FAIL"]
    log.info("raw issues found: %d checks with findings", int((prof.failed_rows > 0).sum()))
    log.info("clean validation: %d checks, %d FAIL, %d WARN", len(checks), len(failures), int((checks.status == "WARN").sum()))
    if len(failures):
        log.error("Validation failures:\n%s", failures.to_string())
        raise SystemExit(1)


if __name__ == "__main__":
    main()
