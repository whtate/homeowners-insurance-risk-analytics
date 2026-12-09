"""Insurance metric calculations in Pandas, implemented directly from the metric definitions.

This module is deliberately independent of the SQL views (it reads the cleaned Parquet
tables, not the database) so it can serve as a second implementation when validating SQL,
Genie and MCP results.

Definitions (also in genie/business_definitions.md):
  earned_premium   = SUM(monthly_exposure.earned_premium) for reporting_month in period
  earned_exposure  = SUM(monthly_exposure.earned_exposure) (house-years) for reporting_month in period
  claim_count      = COUNT(claims) with claim_date in period, excluding 'Closed Without Payment'
  incurred_loss    = SUM(paid_loss + outstanding_reserves) for claims with claim_date in period,
                     valued at 2025-12-31 (accident-period basis; no IBNR)
  loss_ratio       = incurred_loss / earned_premium
  claim_frequency  = claim_count / earned_exposure          (claims per house-year)
  claim_severity   = incurred_loss / claim_count
  quote_to_bind    = bound quotes / all quotes, quote_date in period
  retention_rate   = renewed terms / terms that reached a renewal decision, term_expiration_date in period
  written_premium  = SUM(policy_terms.written_premium) for term_effective_date in period
  policies_in_force = policies with policy_status 'Active' at month end (monthly_exposure)
Run:  python -m src.calculate_metrics   (writes reports/analytical_results/*.csv)
"""
from __future__ import annotations

import logging
from datetime import date

import numpy as np
import pandas as pd

from src import config as C

log = logging.getLogger(__name__)

DECISION_OUTCOMES = ("Renewed", "Customer Non-Renewed", "Company Non-Renewed")


def safe_divide(num: float | pd.Series, den: float | pd.Series) -> float | pd.Series:
    """Division returning NaN (never inf / ZeroDivisionError) when the denominator is 0 or missing."""
    if isinstance(num, pd.Series) or isinstance(den, pd.Series):
        den_s = pd.Series(den, dtype="float64") if not isinstance(den, pd.Series) else den.astype("float64")
        return num / den_s.where(den_s != 0)
    if den is None or pd.isna(den) or den == 0:
        return float("nan")
    return float(num) / float(den)


def load_clean() -> dict[str, pd.DataFrame]:
    names = ("policies", "policy_terms", "quotes", "monthly_exposure", "claims", "customers")
    return {n: pd.read_parquet(C.CLEAN_DIR / f"{n}.parquet") for n in names}


def _in_period(s: pd.Series, start: date | None, end: date | None) -> pd.Series:
    m = pd.Series(True, index=s.index)
    if start is not None:
        m &= s >= pd.Timestamp(start)
    if end is not None:
        m &= s <= pd.Timestamp(end)
    return m


def _premium_frame(t: dict[str, pd.DataFrame], start=None, end=None) -> pd.DataFrame:
    e = t["monthly_exposure"]
    e = e[_in_period(e["reporting_month"], start, end)]
    return e.merge(t["policies"][["policy_id", "state", "risk_segment"]], on="policy_id", how="left", validate="m:1")


def _claims_frame(t: dict[str, pd.DataFrame], start=None, end=None) -> pd.DataFrame:
    c = t["claims"]
    c = c[_in_period(c["claim_date"], start, end)].copy()
    c["counted"] = (c["claim_status"] != "Closed Without Payment").astype(int)
    c["accident_month"] = c["claim_date"].dt.to_period("M").dt.to_timestamp()
    return c.merge(t["policies"][["policy_id", "state", "risk_segment"]], on="policy_id", how="left", validate="m:1")


def _add_ratios(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["loss_ratio"] = safe_divide(df["incurred_loss"], df["earned_premium"])
    df["claim_frequency"] = safe_divide(df["claim_count"], df["earned_exposure"])
    df["claim_severity"] = safe_divide(df["incurred_loss"], df["claim_count"])
    df["average_earned_premium"] = safe_divide(df["earned_premium"], df["earned_exposure"])
    return df


def performance_by(t: dict[str, pd.DataFrame], dims: list[str], start=None, end=None) -> pd.DataFrame:
    """Earned premium, exposure, claims, incurred and ratios at the requested grain.

    Premium and claims are aggregated separately and then outer-joined on `dims`
    (prevents fan-out double counting).
    """
    e = _premium_frame(t, start, end).rename(columns={"reporting_month": "month"})
    c = _claims_frame(t, start, end).rename(columns={"accident_month": "month"})
    prem = e.groupby(dims, dropna=False).agg(earned_premium=("earned_premium", "sum"),
                                             earned_exposure=("earned_exposure", "sum"))
    loss = c.groupby(dims, dropna=False).agg(claim_count=("counted", "sum"),
                                             incurred_loss=("incurred_loss", "sum"),
                                             paid_loss=("paid_loss", "sum"),
                                             outstanding_reserves=("outstanding_reserves", "sum"),
                                             cat_incurred_loss=("incurred_loss", lambda s: s[c.loc[s.index, "cat_event_id"].notna()].sum()))
    out = prem.join(loss, how="outer").fillna(0).reset_index()
    return _add_ratios(out)


def portfolio_summary(t: dict[str, pd.DataFrame], start: date = C.WINDOW_START, end: date = C.WINDOW_END) -> dict[str, float]:
    e = _premium_frame(t, start, end)
    c = _claims_frame(t, start, end)
    last_month = e["reporting_month"].max()
    pt = t["policy_terms"]
    wp = pt.loc[_in_period(pt["term_effective_date"], start, end), "written_premium"].sum()
    q = t["quotes"][_in_period(t["quotes"]["quote_date"], start, end)]
    r = pt[_in_period(pt["term_expiration_date"], start, end) & pt["renewal_outcome"].isin(DECISION_OUTCOMES)]
    pol = t["policies"]
    ep, ee = e["earned_premium"].sum(), e["earned_exposure"].sum()
    n_claims, inc = int(c["counted"].sum()), c["incurred_loss"].sum()
    return {
        "active_policies_at_period_end": int(((e["reporting_month"] == last_month) & (e["policy_status"] == "Active")).sum()),
        "written_premium": round(float(wp), 2),
        "earned_premium": round(float(ep), 2),
        "earned_exposure": round(float(ee), 4),
        "paid_loss": round(float(c["paid_loss"].sum()), 2),
        "outstanding_reserves": round(float(c["outstanding_reserves"].sum()), 2),
        "incurred_loss": round(float(inc), 2),
        "claim_count": n_claims,
        "loss_ratio": safe_divide(inc, ep),
        "claim_frequency": safe_divide(n_claims, ee),
        "claim_severity": safe_divide(inc, n_claims),
        "quotes": int(len(q)),
        "bound_quotes": int((q["conversion_status"] == "Bound").sum()),
        "quote_to_bind_rate": safe_divide((q["conversion_status"] == "Bound").sum(), len(q)),
        "terms_up_for_renewal": int(len(r)),
        "renewed_terms": int((r["renewal_outcome"] == "Renewed").sum()),
        "retention_rate": safe_divide((r["renewal_outcome"] == "Renewed").sum(), len(r)),
        # voluntary retention excludes company-initiated non-renewals from the denominator (customer choice only)
        "company_non_renewed_terms": int((r["renewal_outcome"] == "Company Non-Renewed").sum()),
        "voluntary_retention_rate": safe_divide((r["renewal_outcome"] == "Renewed").sum(),
                                                r["renewal_outcome"].isin(["Renewed", "Customer Non-Renewed"]).sum()),
        "new_policies": int(_in_period(pol["original_inception_date"], start, end).sum()),
    }


def monthly_trend(t: dict[str, pd.DataFrame]) -> pd.DataFrame:
    m = performance_by(t, ["month"])
    e = t["monthly_exposure"]
    pif = e[e["policy_status"] == "Active"].groupby("reporting_month").size().rename("policies_in_force")
    m = m.merge(pif, left_on="month", right_index=True, how="left")
    for col in ("earned_premium", "claim_frequency", "claim_severity", "loss_ratio", "policies_in_force"):
        m[f"{col}_mom_change"] = m[col].pct_change()
    return m


def quarterly_trend(t: dict[str, pd.DataFrame]) -> pd.DataFrame:
    e = _premium_frame(t).assign(quarter=lambda d: d["reporting_month"].dt.to_period("Q").astype(str))
    c = _claims_frame(t).assign(quarter=lambda d: d["claim_date"].dt.to_period("Q").astype(str))
    q = (e.groupby("quarter").agg(earned_premium=("earned_premium", "sum"), earned_exposure=("earned_exposure", "sum"))
         .join(c.groupby("quarter").agg(claim_count=("counted", "sum"), incurred_loss=("incurred_loss", "sum")), how="outer")
         .fillna(0).reset_index())
    q = _add_ratios(q)
    q["earned_premium_qoq_change"] = q["earned_premium"].pct_change()
    q["loss_ratio_qoq_change_pts"] = q["loss_ratio"].diff()
    return q


def yoy_by_state(t: dict[str, pd.DataFrame]) -> pd.DataFrame:
    rows = []
    for y in (2024, 2025):
        p = performance_by(t, ["state"], date(y, 1, 1), date(y, 12, 31)).assign(year=y)
        rows.append(p)
    df = pd.concat(rows).pivot(index="state", columns="year",
                               values=["earned_premium", "loss_ratio", "claim_frequency", "claim_severity"])
    df.columns = [f"{a}_{b}" for a, b in df.columns]
    pt = t["policy_terms"].merge(t["policies"][["policy_id", "state"]], on="policy_id")
    pt["year"] = pt["term_effective_date"].dt.year
    wp = pt[pt["year"].isin([2024, 2025])].pivot_table(index="state", columns="year", values="written_premium", aggfunc="sum")
    df["written_premium_2024"], df["written_premium_2025"] = wp[2024], wp[2025]
    df["written_premium_growth_yoy"] = safe_divide(df["written_premium_2025"], df["written_premium_2024"]) - 1
    df["earned_premium_growth_yoy"] = safe_divide(df["earned_premium_2025"], df["earned_premium_2024"]) - 1
    df["severity_change_yoy"] = safe_divide(df["claim_severity_2025"], df["claim_severity_2024"]) - 1
    df["frequency_change_yoy"] = safe_divide(df["claim_frequency_2025"], df["claim_frequency_2024"]) - 1
    e = t["monthly_exposure"].merge(t["policies"][["policy_id", "state"]], on="policy_id")
    pif = e[e["policy_status"] == "Active"].groupby(["state", "reporting_month"]).size()
    df["pif_2024_12"] = pif.xs(pd.Timestamp("2024-12-01"), level=1)
    df["pif_2025_12"] = pif.xs(pd.Timestamp("2025-12-01"), level=1)
    df["policy_growth_yoy"] = safe_divide(df["pif_2025_12"], df["pif_2024_12"]) - 1
    return df.reset_index()


def conversion_by(t: dict[str, pd.DataFrame], dims: list[str]) -> pd.DataFrame:
    q = t["quotes"].assign(bound=lambda d: (d["conversion_status"] == "Bound").astype(int))
    g = q.groupby(dims).agg(quotes=("quote_id", "count"), bound_quotes=("bound", "sum"),
                            avg_quoted_premium=("quoted_premium", "mean")).reset_index()
    g["quote_to_bind_rate"] = safe_divide(g["bound_quotes"], g["quotes"])
    return g


def retention_by(t: dict[str, pd.DataFrame], dims: list[str]) -> pd.DataFrame:
    pt = t["policy_terms"]
    r = pt[pt["renewal_outcome"].isin(DECISION_OUTCOMES)]
    r = r.merge(t["policies"][["policy_id", "customer_id", "state", "risk_segment"]], on="policy_id")
    r = r.merge(t["customers"][["customer_id", "payment_plan", "customer_age_band", "acquisition_channel"]], on="customer_id")
    r["renewed"] = (r["renewal_outcome"] == "Renewed").astype(int)
    g = r.groupby(dims).agg(terms_up_for_renewal=("term_id", "count"), renewed_terms=("renewed", "sum"),
                            company_non_renewed=("renewal_outcome", lambda s: (s == "Company Non-Renewed").sum())).reset_index()
    g["retention_rate"] = safe_divide(g["renewed_terms"], g["terms_up_for_renewal"])
    g["voluntary_retention_rate"] = safe_divide(g["renewed_terms"], g["terms_up_for_renewal"] - g["company_non_renewed"])
    return g


def characteristic_performance(t: dict[str, pd.DataFrame], column: str, bins=None, labels=None) -> pd.DataFrame:
    """Loss metrics by a policy characteristic (policy grain, so no fan-out)."""
    p = t["policies"][["policy_id", column]].copy()
    if bins is not None:
        p[column] = pd.cut(p[column], bins=bins, labels=labels, right=False).astype("string").fillna("Unknown")
    e = t["monthly_exposure"].groupby("policy_id").agg(earned_premium=("earned_premium", "sum"),
                                                      earned_exposure=("earned_exposure", "sum"))
    c = _claims_frame(t).groupby("policy_id").agg(claim_count=("counted", "sum"), incurred_loss=("incurred_loss", "sum"))
    df = p.set_index("policy_id").join(e).join(c).fillna({"claim_count": 0, "incurred_loss": 0, "earned_premium": 0, "earned_exposure": 0})
    g = df.groupby(column).agg(policies=(column, "size"), earned_premium=("earned_premium", "sum"),
                               earned_exposure=("earned_exposure", "sum"), claim_count=("claim_count", "sum"),
                               incurred_loss=("incurred_loss", "sum")).reset_index()
    return _add_ratios(g)


PREMIUM_BANDS = ([0, 2000, 4000, 6000, 8000, np.inf], ["1: <$2k", "2: $2k-4k", "3: $4k-6k", "4: $6k-8k", "5: $8k+"])
ROOF_BANDS = ([0, 6, 11, 16, 21, np.inf], ["00-05 yrs", "06-10 yrs", "11-15 yrs", "16-20 yrs", "21+ yrs"])
AGE_BANDS = ([0, 10, 25, 40, np.inf], ["00-09 yrs", "10-24 yrs", "25-39 yrs", "40+ yrs"])
GEO_BANDS = ([0, 30, 50, 70, np.inf], ["1: Low (<30)", "2: Moderate (30-49)", "3: High (50-69)", "4: Very High (70+)"])


def run_all(t: dict[str, pd.DataFrame] | None = None) -> dict[str, pd.DataFrame]:
    t = t or load_clean()
    out = {
        "portfolio_summary": pd.DataFrame([portfolio_summary(t)]),
        "portfolio_summary_2024": pd.DataFrame([portfolio_summary(t, date(2024, 1, 1), date(2024, 12, 31))]),
        "portfolio_summary_2025": pd.DataFrame([portfolio_summary(t, date(2025, 1, 1), date(2025, 12, 31))]),
        "state_performance": performance_by(t, ["state"]),
        "risk_segment_performance": performance_by(t, ["risk_segment"]),
        "state_segment_performance": performance_by(t, ["state", "risk_segment"]),
        "monthly_trend": monthly_trend(t),
        "quarterly_trend": quarterly_trend(t),
        "state_yoy": yoy_by_state(t),
        "conversion_by_state": conversion_by(t, ["state"]),
        "conversion_by_segment": conversion_by(t, ["risk_segment"]),
        "conversion_by_channel": conversion_by(t, ["acquisition_channel"]),
        "retention_by_state": retention_by(t, ["state"]),
        "retention_by_segment": retention_by(t, ["risk_segment"]),
        "retention_by_payment_plan": retention_by(t, ["payment_plan"]),
        "retention_by_age_band": retention_by(t, ["customer_age_band"]),
        "perf_by_construction": characteristic_performance(t, "construction_type"),
        "perf_by_roof_age": characteristic_performance(t, "roof_age", *ROOF_BANDS),
        "perf_by_property_age": characteristic_performance(t, "property_age", *AGE_BANDS),
        "perf_by_deductible": characteristic_performance(t, "deductible"),
        "perf_by_premium_band": characteristic_performance(t, "annual_premium", *PREMIUM_BANDS),
        "perf_by_geo_risk": characteristic_performance(t, "geographic_risk_score", *GEO_BANDS),
    }
    claims = _claims_frame(t)
    out["claim_type_distribution"] = (claims.groupby("claim_type")
                                      .agg(claim_count=("counted", "sum"), incurred_loss=("incurred_loss", "sum"))
                                      .assign(severity=lambda d: safe_divide(d["incurred_loss"], d["claim_count"]),
                                              share_of_incurred=lambda d: d["incurred_loss"] / d["incurred_loss"].sum())
                                      .reset_index().sort_values("incurred_loss", ascending=False))
    return out


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    C.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    for name, df in run_all().items():
        df.to_csv(C.RESULTS_DIR / f"{name}.csv", index=False, float_format="%.6f")
        log.info("wrote %s (%d rows)", name, len(df))


if __name__ == "__main__":
    main()
