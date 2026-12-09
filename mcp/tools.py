"""Read-only analytical tools exposed by the local MCP server (mcp/server.py).

Security model (least privilege):
* The DuckDB database is opened with read_only=True for every call; DuckDB rejects writes.
* There is NO free-form SQL tool. Every query is built from fixed templates; the only variable
  identifiers come from allow-lists, and all values are bound parameters.
* Inputs are validated (month format and range, state codes, dimensions, numeric bounds).
* Only project tables/views are reachable; no file system, network or credential access.
* Results are returned as JSON-serializable dicts with the definition and period used.
"""
from __future__ import annotations

import math
import re
import sys
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

import duckdb  # noqa: E402
import pandas as pd  # noqa: E402

from src import calculate_metrics as M  # noqa: E402
from src import config as C  # noqa: E402
from src import pricing_scenarios as P  # noqa: E402

DB_PATH = C.DUCKDB_PATH
MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
FIRST_MONTH, LAST_MONTH = "2024-01", "2025-12"

PERFORMANCE_DIMENSIONS = {"state": "state", "risk_segment": "risk_segment", "month": "reporting_month",
                          "quarter": "quarter", "year": "year"}
CHARACTERISTIC_DIMENSIONS = {"construction_type", "roof_age_band", "property_age_band", "premium_band",
                             "geo_risk_band", "deductible"}
CONVERSION_DIMENSIONS = {"state", "risk_segment", "acquisition_channel", "construction_type", "quote_month"}
RETENTION_DIMENSIONS = {"state", "risk_segment", "payment_plan", "customer_age_band", "acquisition_channel",
                        "construction_type", "expiration_month"}
METRICS = ("loss_ratio", "claim_frequency", "claim_severity", "earned_premium", "incurred_loss", "claim_count",
           "earned_exposure", "quote_to_bind_rate", "retention_rate")

DEFINITIONS = {
    "earned_premium": "SUM(monthly_exposure.earned_premium) for reporting_month in period (USD).",
    "earned_exposure": "SUM(monthly_exposure.earned_exposure) in house-years.",
    "incurred_loss": "SUM(paid_loss + outstanding_reserves) for claims with claim_date in period, valued 2025-12-31.",
    "claim_count": "Claims with claim_date in period, excluding 'Closed Without Payment'.",
    "loss_ratio": "incurred_loss / earned_premium (same period and dimension).",
    "claim_frequency": "claim_count / earned_exposure (claims per house-year).",
    "claim_severity": "incurred_loss / claim_count.",
    "quote_to_bind_rate": "bound quotes / all quotes, by quote_date.",
    "retention_rate": "renewed terms / terms reaching a renewal decision, by term_expiration_date.",
    "written_premium": "SUM(policy_terms.written_premium) by term_effective_date.",
    "policies_in_force": "monthly_exposure rows with policy_status = 'Active' in the month.",
}


class ToolInputError(ValueError):
    """Raised for invalid tool input; surfaced to the MCP client as an error message."""


# --------------------------------------------------------------------------------------
# validation helpers
# --------------------------------------------------------------------------------------
def _month(value: str | None, default: str, name: str) -> str:
    v = default if value in (None, "") else str(value).strip()
    if not MONTH_RE.match(v):
        raise ToolInputError(f"{name} must be 'YYYY-MM', got {value!r}")
    if not FIRST_MONTH <= v <= LAST_MONTH:
        raise ToolInputError(f"{name} must be between {FIRST_MONTH} and {LAST_MONTH} (data window), got {v}")
    return v


def _period(start_month: str | None, end_month: str | None) -> tuple[date, date, str, str]:
    s = _month(start_month, FIRST_MONTH, "start_month")
    e = _month(end_month, LAST_MONTH, "end_month")
    if s > e:
        raise ToolInputError(f"start_month {s} is after end_month {e}")
    sd = date(int(s[:4]), int(s[5:]), 1)
    ed = (pd.Timestamp(e + "-01") + pd.offsets.MonthEnd(0)).date()
    return sd, ed, s, e


def _state(value: str | None) -> str | None:
    if value in (None, ""):
        return None
    v = str(value).strip().upper()
    if v not in C.STATE_CODES:
        raise ToolInputError(f"state must be one of {list(C.STATE_CODES)}, got {value!r}")
    return v


def _choice(value: str, allowed: set[str] | dict, name: str) -> str:
    if value not in allowed:
        raise ToolInputError(f"{name} must be one of {sorted(allowed)}, got {value!r}")
    return value


def _clean(v: Any) -> Any:
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if isinstance(v, (pd.Timestamp, date)):
        return v.isoformat()[:10]
    if hasattr(v, "item"):
        return _clean(v.item())
    return v


def _records(df: pd.DataFrame) -> list[dict]:
    return [{k: _clean(v) for k, v in row.items()} for row in df.to_dict(orient="records")]


def _query(sql: str, params: list | None = None) -> pd.DataFrame:
    if not DB_PATH.exists():
        raise ToolInputError("database not built; run `python -m src.build_database`")
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        return con.execute(sql, params or []).df()
    finally:
        con.close()


# --------------------------------------------------------------------------------------
# tools
# --------------------------------------------------------------------------------------
def list_metric_definitions() -> dict:
    """Metric definitions, reporting window and valuation date used by every tool."""
    return {"definitions": DEFINITIONS, "reporting_window": [FIRST_MONTH, LAST_MONTH],
            "valuation_date": str(C.EVALUATION_DATE), "data": "synthetic"}


def _performance(group_expr: str | None, start_month, end_month, state=None, risk_segment=None) -> tuple[pd.DataFrame, str, str]:
    sd, ed, s, e = _period(start_month, end_month)
    where, params = ["reporting_month BETWEEN ? AND ?"], [sd, ed]
    if state:
        where.append("state = ?")
        params.append(state)
    if risk_segment:
        where.append("risk_segment = ?")
        params.append(_choice(risk_segment, set(C.RISK_SEGMENTS), "risk_segment"))
    sel = f"{group_expr} AS group_value," if group_expr else ""
    grp = "GROUP BY 1 ORDER BY 1" if group_expr else ""
    sql = f"""
        SELECT {sel}
               SUM(earned_premium) AS earned_premium, SUM(earned_exposure) AS earned_exposure,
               SUM(claim_count) AS claim_count, SUM(incurred_loss) AS incurred_loss,
               SUM(paid_loss) AS paid_loss, SUM(outstanding_reserves) AS outstanding_reserves,
               SUM(cat_incurred_loss) AS cat_incurred_loss,
               SUM(incurred_loss) / NULLIF(SUM(earned_premium), 0) AS loss_ratio,
               SUM(claim_count) / NULLIF(SUM(earned_exposure), 0) AS claim_frequency,
               SUM(incurred_loss) / NULLIF(SUM(claim_count), 0) AS claim_severity
        FROM v_monthly_performance WHERE {' AND '.join(where)} {grp}"""
    return _query(sql, params), s, e


_GROUP_EXPR = {"state": "state", "risk_segment": "risk_segment", "month": "strftime(reporting_month, '%Y-%m')",
               "quarter": "strftime(reporting_month, '%Y') || '-Q' || CAST(quarter(reporting_month) AS VARCHAR)",
               "year": "CAST(year(reporting_month) AS VARCHAR)"}


def get_portfolio_summary(start_month: str | None = None, end_month: str | None = None) -> dict:
    """Portfolio KPIs for a period: premiums, losses, loss ratio, frequency, severity, conversion, retention, PIF."""
    sd, ed, s, e = _period(start_month, end_month)
    perf, _, _ = _performance(None, s, e)
    extra = _query("""
        SELECT
          (SELECT SUM(written_premium) FROM v_written_premium WHERE term_effective_date BETWEEN ? AND ?) AS written_premium,
          (SELECT COUNT(*) FROM v_quote_conversion WHERE quote_date BETWEEN ? AND ?) AS quotes,
          (SELECT SUM(is_bound) FROM v_quote_conversion WHERE quote_date BETWEEN ? AND ?) AS bound_quotes,
          (SELECT COUNT(*) FROM v_renewal_outcomes WHERE term_expiration_date BETWEEN ? AND ?) AS terms_up_for_renewal,
          (SELECT SUM(is_renewed) FROM v_renewal_outcomes WHERE term_expiration_date BETWEEN ? AND ?) AS renewed_terms,
          (SELECT COUNT(*) FROM monthly_exposure WHERE policy_status = 'Active' AND reporting_month = ?) AS policies_in_force_end
    """, [sd, ed] * 5 + [date(int(e[:4]), int(e[5:]), 1)])
    row = {**_records(perf)[0], **_records(extra)[0]}
    row["quote_to_bind_rate"] = _clean(M.safe_divide(row["bound_quotes"], row["quotes"]))
    row["retention_rate"] = _clean(M.safe_divide(row["renewed_terms"], row["terms_up_for_renewal"]))
    return {"period": [s, e], "metrics": row, "definitions": DEFINITIONS, "source": "duckdb:v_monthly_performance + views"}


def get_state_performance(start_month: str | None = None, end_month: str | None = None, state: str | None = None) -> dict:
    """Loss ratio, frequency, severity and premium by state (optionally one state)."""
    df, s, e = _performance("state", start_month, end_month, state=_state(state))
    return {"period": [s, e], "grain": "state", "rows": _records(df.rename(columns={"group_value": "state"}))}


def get_risk_segment_performance(start_month: str | None = None, end_month: str | None = None, state: str | None = None) -> dict:
    """Loss ratio, frequency, severity and premium by underwriting risk segment."""
    df, s, e = _performance("risk_segment", start_month, end_month, state=_state(state))
    return {"period": [s, e], "grain": "risk_segment", "rows": _records(df.rename(columns={"group_value": "risk_segment"}))}


def _metric_by(metric: str, dimension: str, start_month, end_month, state) -> dict:
    _choice(dimension, PERFORMANCE_DIMENSIONS, "dimension")
    df, s, e = _performance(_GROUP_EXPR[dimension], start_month, end_month, state=_state(state))
    num_den = {"loss_ratio": ["incurred_loss", "earned_premium"], "claim_frequency": ["claim_count", "earned_exposure"],
               "claim_severity": ["incurred_loss", "claim_count"]}[metric]
    df = df.rename(columns={"group_value": dimension})[[dimension, metric, *num_den]]
    return {"metric": metric, "definition": DEFINITIONS[metric], "period": [s, e], "dimension": dimension,
            "state_filter": _state(state), "rows": _records(df)}


def get_loss_ratio(dimension: str = "state", start_month: str | None = None, end_month: str | None = None,
                   state: str | None = None) -> dict:
    """Loss ratio (incurred / earned premium) by state, risk_segment, month, quarter or year."""
    return _metric_by("loss_ratio", dimension, start_month, end_month, state)


def get_claim_frequency(dimension: str = "state", start_month: str | None = None, end_month: str | None = None,
                        state: str | None = None) -> dict:
    """Claim frequency (claims per earned house-year) by state, risk_segment, month, quarter or year."""
    return _metric_by("claim_frequency", dimension, start_month, end_month, state)


def get_claim_severity(dimension: str = "state", start_month: str | None = None, end_month: str | None = None,
                       state: str | None = None) -> dict:
    """Claim severity (incurred loss per counted claim) by state, risk_segment, month, quarter or year."""
    return _metric_by("claim_severity", dimension, start_month, end_month, state)


def get_characteristic_performance(characteristic: str = "roof_age_band") -> dict:
    """Loss ratio, frequency, severity and loss cost by a property characteristic (full window, policy grain)."""
    _choice(characteristic, CHARACTERISTIC_DIMENSIONS, "characteristic")
    df = _query(f"""
        SELECT {characteristic} AS value, COUNT(*) AS policies, SUM(earned_premium) AS earned_premium,
               SUM(earned_exposure) AS earned_exposure, SUM(claim_count) AS claim_count, SUM(incurred_loss) AS incurred_loss,
               SUM(incurred_loss) / NULLIF(SUM(earned_premium), 0) AS loss_ratio,
               SUM(claim_count) / NULLIF(SUM(earned_exposure), 0) AS claim_frequency,
               SUM(incurred_loss) / NULLIF(SUM(claim_count), 0) AS claim_severity,
               SUM(incurred_loss) / NULLIF(SUM(earned_exposure), 0) AS loss_cost_per_house_year
        FROM v_policy_performance GROUP BY 1 ORDER BY 1""")
    return {"characteristic": characteristic, "period": [FIRST_MONTH, LAST_MONTH], "rows": _records(df)}


def get_conversion_rates(dimension: str = "state", start_month: str | None = None, end_month: str | None = None) -> dict:
    """Quote-to-bind conversion (bound quotes / all quotes) by an allowed dimension."""
    _choice(dimension, CONVERSION_DIMENSIONS, "dimension")
    sd, ed, s, e = _period(start_month, end_month)
    expr = "strftime(quote_month, '%Y-%m')" if dimension == "quote_month" else dimension
    df = _query(f"""
        SELECT {expr} AS {dimension}, COUNT(*) AS quotes, SUM(is_bound) AS bound_quotes,
               SUM(is_bound) / COUNT(*) AS quote_to_bind_rate, AVG(quoted_premium) AS avg_quoted_premium,
               SUM(CASE WHEN conversion_status = 'Declined - Underwriting' THEN 1 ELSE 0 END) AS underwriting_declines
        FROM v_quote_conversion WHERE quote_date BETWEEN ? AND ? GROUP BY 1 ORDER BY 1""", [sd, ed])
    return {"metric": "quote_to_bind_rate", "definition": DEFINITIONS["quote_to_bind_rate"], "period": [s, e],
            "rows": _records(df)}


def get_retention_rates(dimension: str = "state", start_month: str | None = None, end_month: str | None = None) -> dict:
    """Retention (renewed terms / terms reaching a renewal decision) by an allowed dimension."""
    _choice(dimension, RETENTION_DIMENSIONS, "dimension")
    sd, ed, s, e = _period(start_month, end_month)
    expr = "strftime(expiration_month, '%Y-%m')" if dimension == "expiration_month" else dimension
    df = _query(f"""
        SELECT {expr} AS {dimension}, COUNT(*) AS terms_up_for_renewal, SUM(is_renewed) AS renewed_terms,
               SUM(is_renewed) / COUNT(*) AS retention_rate,
               SUM(CASE WHEN renewal_outcome = 'Company Non-Renewed' THEN 1 ELSE 0 END) AS company_non_renewed
        FROM v_renewal_outcomes WHERE term_expiration_date BETWEEN ? AND ? GROUP BY 1 ORDER BY 1""", [sd, ed])
    return {"metric": "retention_rate", "definition": DEFINITIONS["retention_rate"], "period": [s, e],
            "rows": _records(df)}


_TABLES_CACHE: dict[str, pd.DataFrame] | None = None


def _tables() -> dict[str, pd.DataFrame]:
    global _TABLES_CACHE
    if _TABLES_CACHE is None:
        t = M.load_clean()
        _TABLES_CACHE = t
    return _TABLES_CACHE


def compare_pricing_scenarios(rate_changes: list[float] | None = None, frequency_change: float = 0.0,
                              severity_change: float = 0.0, retention_change_pts: float = 0.0,
                              conversion_change_pts: float = 0.0, state: str | None = None,
                              use_illustrative_elasticity: bool = False) -> dict:
    """Simplified premium-change scenarios on 2025 experience. Not an actuarial indication."""
    rates = rate_changes if rate_changes else list(P.STANDARD_RATE_CHANGES.values())
    if not isinstance(rates, list) or not 1 <= len(rates) <= 10:
        raise ToolInputError("rate_changes must be a list of 1-10 decimals, e.g. [-0.05, 0, 0.05]")
    base = P.baseline(_tables(), _state(state))
    rows = []
    for r in rates:
        sc = P.Scenario(name=f"{float(r):+.1%} premium", premium_rate_change=float(r), frequency_change=frequency_change,
                        severity_change=severity_change, retention_change_pts=retention_change_pts,
                        conversion_change_pts=conversion_change_pts,
                        retention_elasticity=P.ILLUSTRATIVE_RETENTION_ELASTICITY if use_illustrative_elasticity else 0.0,
                        conversion_elasticity=P.ILLUSTRATIVE_CONVERSION_ELASTICITY if use_illustrative_elasticity else 0.0)
        try:
            rows.append(P.run_scenario(base, sc))
        except ValueError as exc:
            raise ToolInputError(str(exc)) from exc
    return {"base_period": "2025", "state_filter": _state(state), "rows": [{k: _clean(v) for k, v in r.items()} for r in rows],
            "caveats": ["Static calculation holding exposure, frequency and severity constant unless changed.",
                        "Excludes expenses, LAE, reinsurance, catastrophe modeling, regulation and adverse selection.",
                        "loss_margin_before_expenses is not underwriting profit.",
                        "Synthetic data; not an actuarial rate recommendation."]}


def validate_analytical_result(metric: str, claimed_value: float, state: str | None = None,
                               risk_segment: str | None = None, start_month: str | None = None,
                               end_month: str | None = None, relative_tolerance: float = 0.001) -> dict:
    """Independently recompute a metric in Pandas (from the definitions) and compare to a claimed value.

    Use to check numbers produced by Genie, SQL or another AI tool.
    """
    _choice(metric, set(METRICS), "metric")
    if not 0 <= relative_tolerance <= 0.1:
        raise ToolInputError("relative_tolerance must be between 0 and 0.1")
    sd, ed, s, e = _period(start_month, end_month)
    st = _state(state)
    seg = _choice(risk_segment, set(C.RISK_SEGMENTS), "risk_segment") if risk_segment else None
    t = _tables()
    if st or seg:
        pol = t["policies"]
        mask = pd.Series(True, index=pol.index)
        if st:
            mask &= pol["state"] == st
        if seg:
            mask &= pol["risk_segment"] == seg
        ids = set(pol.loc[mask, "policy_id"])
        q = t["quotes"]
        qmask = pd.Series(True, index=q.index)
        if st:
            qmask &= q["state"] == st
        if seg:
            qmask &= q["risk_segment"] == seg
        t = {**t, "policies": pol[mask], "monthly_exposure": t["monthly_exposure"][t["monthly_exposure"]["policy_id"].isin(ids)],
             "claims": t["claims"][t["claims"]["policy_id"].isin(ids)],
             "policy_terms": t["policy_terms"][t["policy_terms"]["policy_id"].isin(ids)], "quotes": q[qmask]}
    summary = M.portfolio_summary(t, sd, ed)
    expected = summary[metric]
    diff = None if expected is None or pd.isna(expected) else float(claimed_value) - float(expected)
    rel = None if diff is None or expected == 0 else abs(diff) / abs(expected)
    status = "PASS" if rel is not None and rel <= relative_tolerance else ("PASS" if diff == 0 else "FAIL")
    return {"metric": metric, "definition": DEFINITIONS.get(metric), "period": [s, e], "state": st, "risk_segment": seg,
            "claimed_value": claimed_value, "independent_value": _clean(expected), "absolute_difference": _clean(diff),
            "relative_difference": _clean(rel), "relative_tolerance": relative_tolerance, "status": status,
            "method": "pandas recomputation from cleaned parquet (src/calculate_metrics.py), independent of SQL views"}


def get_data_quality_report(only_findings: bool = True) -> dict:
    """Latest data-quality profile (raw) and validation (clean) results."""
    path = C.REPORTS_DIR / "data_quality_report.csv"
    if not path.exists():
        raise ToolInputError("data quality report not found; run `python -m src.clean_data`")
    df = pd.read_csv(path).fillna("")
    if only_findings:
        df = df[df["failed_rows"] > 0]
    counts = pd.read_csv(path).groupby(["stage", "status"]).size().reset_index(name="checks")
    return {"summary": _records(counts), "rows": _records(df)}


ALL_TOOLS = [list_metric_definitions, get_portfolio_summary, get_state_performance, get_risk_segment_performance,
             get_loss_ratio, get_claim_frequency, get_claim_severity, get_characteristic_performance,
             get_conversion_rates, get_retention_rates, compare_pricing_scenarios, validate_analytical_result,
             get_data_quality_report]
