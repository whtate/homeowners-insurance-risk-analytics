"""Build the four analysis notebooks from cell definitions (keeps notebook sources reviewable in Git).

Usage:  python notebooks/build_notebooks.py && jupyter nbconvert --to notebook --execute --inplace notebooks/0*.ipynb
"""
from __future__ import annotations

from pathlib import Path

import nbformat as nbf

HERE = Path(__file__).resolve().parent
SETUP = """import sys, pathlib
ROOT = pathlib.Path.cwd().resolve().parent if pathlib.Path.cwd().name == "notebooks" else pathlib.Path.cwd()
sys.path.insert(0, str(ROOT))
import numpy as np, pandas as pd
import matplotlib.pyplot as plt
%matplotlib inline
from src import calculate_metrics as M, charts, config as CFG
pd.set_option("display.float_format", lambda v: f"{v:,.4f}")
pd.set_option("display.width", 140)
t = M.load_clean()
t["customers"] = pd.read_parquet(CFG.CLEAN_DIR / "customers.parquet")
print({k: len(v) for k, v in t.items()})"""

NB = {
"01_exploratory_analysis.ipynb": [
("md", """# 01 - Exploratory analysis and data quality

**Synthetic data.** Goal: understand the tables, confirm grain and integrity, and look at distributions before computing any business metric.

Pipeline that produced the inputs: `src.generate_data` (raw CSV with injected defects) -> `src.clean_data` (profile, clean, validate) -> Parquet."""),
("code", SETUP),
("md", "## 1. Grain and keys\nEach table's intended grain is checked by testing primary-key uniqueness. `monthly_exposure` has a composite key."),
("code", """from src.clean_data import PRIMARY_KEYS, run_checks
pd.DataFrame([{"table": k, "grain_key": "+".join(v), "rows": len(t[k]) if k in t else None,
               "duplicate_keys": int(t[k].duplicated(subset=v).sum()) if k in t else None}
              for k, v in PRIMARY_KEYS.items() if k in t])"""),
("md", "## 2. Data-quality report\nRaw-layer issues found by profiling, and the post-cleaning validation results (48 checks)."),
("code", """dq = pd.read_csv(ROOT / "reports" / "data_quality_report.csv")
display(dq[dq.failed_rows > 0][["stage", "table", "check", "failed_rows", "status", "detail"]])
dq.groupby(["stage", "status"]).size().rename("checks").to_frame()"""),
("md", "## 3. Missing values\n`property_age` is deliberately left NULL where missing (not imputed): imputing would invent information."),
("code", """missing = {k: v.isna().sum()[lambda s: s > 0] for k, v in t.items()}
pd.concat(missing).rename("null_count").to_frame()"""),
("md", "Expected NULLs: `cancel_date` (not cancelled), `closed_date` (open claims), `cat_event_id` (non-catastrophe claims), `bound_policy_id` (unbound quotes), `rate_change_pct`/`prior_term_id` (first terms)."),
("md", "## 4. Descriptive statistics"),
("code", """t["policies"][["property_age", "roof_age", "property_value", "coverage_amount", "deductible", "annual_premium", "geographic_risk_score"]].describe().T"""),
("code", """c = t["claims"]
c.groupby("claim_status").agg(claims=("claim_id", "count"), incurred=("incurred_loss", "sum"), avg_incurred=("incurred_loss", "mean"))"""),
("md", "## 5. Distributions\nPremiums are right-skewed; claim severity is heavy-tailed (log scale)."),
("code", """fig, ax = plt.subplots(1, 2, figsize=(11, 3.6))
ax[0].hist(t["policies"].annual_premium, bins=60, color=charts.BLUE); ax[0].set_title("Annual premium (latest term)")
pos = c.loc[c.incurred_loss > 0, "incurred_loss"]
ax[1].hist(np.log10(pos), bins=60, color=charts.BLUE); ax[1].set_title("log10(incurred loss), claims with incurred > 0")
plt.tight_layout()"""),
("md", "## 6. Outliers\nIQR rule on log severity, plus the largest claims. Large losses are legitimate in property insurance (fire, hurricane): they are flagged for review, not removed."),
("code", """lg = np.log(pos)
q1, q3 = lg.quantile([0.25, 0.75]); hi = q3 + 1.5 * (q3 - q1)
print(f"claims above log-IQR fence: {(lg > hi).sum()} (fence = ${np.exp(hi):,.0f})")
c.nlargest(8, "incurred_loss")[["claim_id", "claim_type", "claim_date", "claim_status", "incurred_loss", "cat_event_id"]]"""),
("md", "## 7. Correlation (policy level)\nSpearman correlation between property characteristics and the policy's 24-month loss cost per house-year. Correlation is descriptive only; the Poisson GLM in notebook 03 controls for several factors at once."),
("code", """pp = t["policies"].set_index("policy_id")
ee = t["monthly_exposure"].groupby("policy_id").earned_exposure.sum()
il = t["claims"].groupby("policy_id").incurred_loss.sum()
df = pp.join(ee).join(il).fillna({"incurred_loss": 0})
df = df[df.earned_exposure > 0.25]
df["loss_cost"] = df.incurred_loss / df.earned_exposure
cols = ["property_age", "roof_age", "property_value", "coverage_amount", "deductible", "geographic_risk_score", "annual_premium", "loss_cost"]
df[cols].corr(method="spearman").round(3)"""),
("md", "## 8. Referential integrity (spot check)\nEvery claim belongs to a policy and to the term in force on the claim date (full check in `src/clean_data.py`, 48 checks)."),
("code", """ct = t["claims"].merge(t["policy_terms"], on="term_id", suffixes=("", "_t"))
end = ct.cancel_date.fillna(ct.term_expiration_date)
print("claims outside their term:", int(((ct.claim_date < ct.term_effective_date) | (ct.claim_date >= end)).sum()))
print("orphan claims:", int((~t["claims"].policy_id.isin(t["policies"].policy_id)).sum()))"""),
],
"02_portfolio_performance.ipynb": [
("md", """# 02 - Portfolio performance

Definitions (all ratios are ratios of sums):
- **Loss ratio** = incurred losses / earned premium (accident period, valued 2025-12-31)
- **Claim frequency** = claims (excl. Closed Without Payment) / earned exposure (house-years)
- **Claim severity** = incurred losses / claim count
- **Quote-to-bind** = bound quotes / quotes; **Retention** = renewed terms / terms reaching a renewal decision"""),
("code", SETUP),
("md", "## 1. Portfolio KPIs: 24 months, 2024, 2025"),
("code", """from datetime import date
kpi = pd.DataFrame({"24 months": M.portfolio_summary(t), "2024": M.portfolio_summary(t, date(2024,1,1), date(2024,12,31)),
                    "2025": M.portfolio_summary(t, date(2025,1,1), date(2025,12,31))})
kpi"""),
("md", "## 2. State performance"),
("code", """st = M.performance_by(t, ["state"]).sort_values("loss_ratio", ascending=False)
st["non_cat_loss_ratio"] = (st.incurred_loss - st.cat_incurred_loss) / st.earned_premium
st[["state", "earned_premium", "incurred_loss", "loss_ratio", "non_cat_loss_ratio", "claim_frequency", "claim_severity"]]"""),
("code", """charts.loss_ratio_by_state(st, M.portfolio_summary(t)["loss_ratio"]);"""),
("md", "**Observation:** the three highest-loss-ratio states (LA, MS, AL) have non-catastrophe loss ratios *at or below* the portfolio's; their excess is catastrophe-driven. Two years of catastrophe experience is not credible on its own, so this is a hypothesis to test with catastrophe modeling, not a conclusion about base rates."),
("md", "## 3. Trends: monthly, quarterly, year-over-year"),
("code", """mt = M.monthly_trend(t)
charts.monthly_frequency_severity(mt);
mt[["month", "earned_premium", "loss_ratio", "claim_frequency", "claim_severity", "policies_in_force", "earned_premium_mom_change", "policies_in_force_mom_change"]].tail(8)"""),
("code", """M.quarterly_trend(t)[["quarter", "earned_premium", "loss_ratio", "claim_frequency", "claim_severity", "earned_premium_qoq_change", "loss_ratio_qoq_change_pts"]]"""),
("code", """yoy = M.yoy_by_state(t)
yoy[["state", "loss_ratio_2024", "loss_ratio_2025", "frequency_change_yoy", "severity_change_yoy", "written_premium_growth_yoy", "policy_growth_yoy"]].sort_values("loss_ratio_2025", ascending=False)"""),
("md", "**Caution on the latest months:** claims are reported with a lag and open claims carry case reserves only, so Nov-Dec 2025 frequency is understated (IBNR is not modeled). Trend conclusions should exclude or flag them."),
("md", "## 4. Growth: conversion, retention, policy growth"),
("code", """conv = M.conversion_by(t, ["state"]); ret = M.retention_by(t, ["state"])
growth = conv.merge(ret, on="state").merge(yoy[["state", "written_premium_growth_yoy", "policy_growth_yoy"]], on="state")
growth.sort_values("quote_to_bind_rate", ascending=False)"""),
("code", """display(M.retention_by(t, ["payment_plan"])); display(M.retention_by(t, ["customer_age_band"])); display(M.conversion_by(t, ["acquisition_channel"]))"""),
("md", "**Observation:** the states with the highest conversion (LA 23.6%, MS 22.9%) also have the worst loss ratios. One hypothesis consistent with this is adverse selection: prices that are attractive relative to the market convert more often and may be inadequate. The synthetic generator does contain such a mechanism, so this is a pattern the analysis should be able to detect, not proof that it exists in a real book."),
("code", """sc = growth.merge(st[["state", "loss_ratio"]], on="state")
print("Spearman correlation, conversion vs loss ratio across states:", round(sc[["quote_to_bind_rate", "loss_ratio"]].corr(method="spearman").iloc[0, 1], 3), "(n = 10 states: weak evidence)")"""),
],
"03_risk_segmentation.ipynb": [
("md", """# 03 - Risk segmentation

1. Segment and characteristic one-way views (loss ratio, frequency, severity, with claim counts for credibility).
2. A **Poisson GLM** for claim frequency with a log(exposure) offset - the standard model for claim counts - to see which characteristics matter *after controlling for the others*.
3. Why Genie's Q6 answer (five-way cells) is not a valid basis for conclusions."""),
("code", SETUP),
("md", "## 1. Underwriting segments"),
("code", """M.performance_by(t, ["risk_segment"]).set_index("risk_segment").loc[["Preferred", "Standard", "Elevated", "High Risk"]][["earned_premium", "claim_count", "loss_ratio", "claim_frequency", "claim_severity", "average_earned_premium"]]"""),
("md", "Higher tiers pay more premium per house-year, but not enough to offset their higher frequency: loss ratio rises with tier, meaning the tier relativities look inadequate in this data."),
("md", "## 2. One-way characteristic views"),
("code", """for col, bins in [("roof_age", M.ROOF_BANDS), ("property_age", M.AGE_BANDS), ("geographic_risk_score", M.GEO_BANDS), ("annual_premium", M.PREMIUM_BANDS)]:
    display(M.characteristic_performance(t, col, *bins)[[col, "policies", "claim_count", "loss_ratio", "claim_frequency", "claim_severity"]])
display(M.characteristic_performance(t, "construction_type")); display(M.characteristic_performance(t, "deductible"))"""),
("code", """charts.characteristic_bars(M.characteristic_performance(t, "roof_age", *M.ROOF_BANDS), "roof_age", "Loss ratio by roof age (24 months)");"""),
("md", "## 3. Poisson GLM for claim frequency\nModel: `claims ~ roof age + property age + construction + deductible + geographic risk + state`, with `offset = log(earned exposure)`. Coefficients are exponentiated into frequency **relativities** (1.10 = 10% higher frequency than the base level). One row per policy (counted claims, earned house-years)."),
("code", """import statsmodels.api as sm, statsmodels.formula.api as smf
pol = t["policies"].set_index("policy_id")
d = pol.join(t["monthly_exposure"].groupby("policy_id").earned_exposure.sum())
cl = t["claims"][t["claims"].claim_status != "Closed Without Payment"].groupby("policy_id").size().rename("claims")
d = d.join(cl).fillna({"claims": 0})
d = d[(d.earned_exposure > 0) & d.property_age.notna()].copy()
d["property_age"] = d.property_age.astype(float)
d["roof_age_10y"] = d.roof_age / 10; d["property_age_10y"] = d.property_age / 10; d["geo_score_10"] = d.geographic_risk_score / 10
d["deductible"] = d.deductible.astype(int).astype(str)
glm = smf.glm("claims ~ roof_age_10y + property_age_10y + C(construction_type, Treatment('Frame')) + C(deductible, Treatment('1000')) + geo_score_10 + C(state, Treatment('TX'))",
              data=d, family=sm.families.Poisson(), offset=np.log(d.earned_exposure)).fit()
print(f"n = {int(glm.nobs):,} policies, deviance/df = {glm.deviance / glm.df_resid:.3f}")
print(f"Pearson chi2/df = {glm.pearson_chi2 / glm.df_resid:.3f}")
rel = pd.DataFrame({"relativity": np.exp(glm.params), "ci_low": np.exp(glm.conf_int()[0]), "ci_high": np.exp(glm.conf_int()[1]), "p_value": glm.pvalues})
rel"""),
("md", "**Sensitivity: cluster-robust standard errors.** Policies in the same rating zone share catastrophe events, so their claims are not independent. Refitting with standard errors clustered by `geo_zone_id` (120 zones) gives a more honest interval for the roof-age relativity."),
("code", """glm_cl = smf.glm(glm.model.formula, data=d, family=sm.families.Poisson(), offset=np.log(d.earned_exposure)).fit(
    cov_type="cluster", cov_kwds={"groups": pd.factorize(d.geo_zone_id)[0]})
ci = np.exp(glm_cl.conf_int().loc["roof_age_10y"])
print(f"roof_age_10y relativity {np.exp(glm_cl.params['roof_age_10y']):.3f}; 95% CI model-based "
      f"{np.exp(glm.conf_int().loc['roof_age_10y'][0]):.3f}-{np.exp(glm.conf_int().loc['roof_age_10y'][1]):.3f}, zone-clustered {ci[0]:.3f}-{ci[1]:.3f}")"""),
("md", """**Reading the GLM**
- `roof_age_10y`: relativity per 10 years of roof age, holding the other factors in the model constant.
- Deductible relativities below 1 for higher deductibles are expected: small losses fall below the deductible.
- **Dispersion:** Pearson chi2/df is about 0.99, consistent with the Poisson variance assumption, so there is no evidence of overdispersion. Deviance/df is much lower (about 0.59) because most policies have small expected counts, where the deviance ratio is a poor diagnostic; it should not be read as underdispersion or as evidence of a good fit.
- **Dependence:** claims are not independent. Catastrophe events hit many policies in the same state and zone at once, and each policy contributes up to 24 months of exposure (aggregated here to one row per policy). Conventional (model-based) standard errors assume independence and are likely too narrow, Clustering standard errors by rating zone (below) widens the roof-age interval only slightly in this data; zone clusters do not capture dependence across a whole state's catastrophe event, so intervals may still be too narrow.
- **Scope:** this is a descriptive frequency model on two years of synthetic data. It is not a rating plan: a rating plan would need a severity model, separate catastrophe loading, credibility, trend and actuarial review."""),
("md", "## 4. Why five-way cells mislead (Genie Q6)\nGenie grouped by five characteristics at once, producing over 1,000 cells, then cited the highest-severity cells. Most of those cells contain one or two claims."),
("code", """import duckdb
con = duckdb.connect(str(CFG.DUCKDB_PATH), read_only=True)
cells = con.execute(\"\"\"SELECT construction_type, property_age_band, roof_age_band, premium_band, geo_risk_band,
    SUM(claim_count) n_claims, SUM(incurred_loss)/NULLIF(SUM(claim_count),0) severity
    FROM v_policy_performance GROUP BY ALL ORDER BY severity DESC NULLS LAST\"\"\").df()
con.close()
print("cells:", len(cells), "| cells with 1-4 claims:", int(cells.n_claims.between(1, 4).sum()))
cells.head(5)"""),
("md", "A simple credibility rule (for example, at least 100 claims per cell) would exclude every cell Genie cited. The one-way roof-age view plus the GLM is the defensible evidence."),
],
"04_pricing_scenarios.ipynb": [
("md", """# 04 - Pricing scenario simulation (simplified, not actuarial)

Base: calendar/accident year 2025. A premium change of *r* with losses held constant gives modeled LR = LR / (1 + r).
Optional assumptions: frequency/severity shocks, retention/conversion changes, and illustrative price elasticities.

**Excluded or simplified:** operating expenses, LAE, reinsurance, catastrophe modeling, IBNR/development, loss trend, regulatory approval, adverse selection and mix shift. *Loss margin before expenses is not underwriting profit.*"""),
("code", SETUP),
("code", """from src import pricing_scenarios as P
base = P.baseline(t)
print(base, f"\\nbase loss ratio = {base.loss_ratio:.4f}")
static = P.standard_scenarios(base); elastic = P.standard_scenarios(base, with_elasticity=True)
static[["name", "modeled_loss_ratio", "loss_ratio_change_pts", "modeled_earned_premium", "loss_margin_before_expenses"]]"""),
("code", """charts.pricing_scenarios(static, elastic);
elastic[["name", "modeled_retention_rate", "modeled_conversion_rate", "volume_factor", "modeled_policies_in_force", "premium_change_vs_base", "modeled_loss_ratio"]]"""),
("md", "With the illustrative elasticities, a 10-15% increase raises premium per policy but loses volume, so total premium barely moves. The loss ratio still improves in this model only because adverse selection (better risks leaving first) is **not** modeled; in practice it would erode part of the improvement."),
("md", "## By state (static)"),
("code", """by_state = pd.concat([P.standard_scenarios(P.baseline(t, s)).assign(state=s) for s in sorted(t["policies"].state.unique())])
by_state.pivot(index="state", columns="name", values="modeled_loss_ratio")[["Current", "5% increase", "10% increase", "15% increase"]].sort_values("Current", ascending=False)"""),
("md", "## Sensitivity: rate change vs. severity trend\nModeled 2025-basis loss ratio for combinations of premium change and a severity shock (for example, continued loss-cost inflation)."),
("code", """grid = pd.DataFrame({f"sev {s:+.0%}": {f"rate {r:+.0%}": P.run_scenario(base, P.Scenario("g", premium_rate_change=r, severity_change=s))["modeled_loss_ratio"]
                     for r in (-0.05, 0, 0.05, 0.10, 0.15)} for s in (0, 0.05, 0.07, 0.10)})
grid.style.format("{:.1%}").background_gradient(cmap="Blues", axis=None)"""),
("md", "Read: with a 7% severity increase (the trend assumed in the generator), a 5% rate increase is not enough - the modeled loss ratio rises to about 69.3% vs 68.0% today; roughly 7% is needed just to hold it flat. Rate need depends on trend, not only the current loss ratio."),
],
}


def main() -> None:
    for name, cells in NB.items():
        nb = nbf.v4.new_notebook()
        nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
        nb.cells = [nbf.v4.new_markdown_cell(s) if k == "md" else nbf.v4.new_code_cell(s) for k, s in cells]
        nbf.write(nb, HERE / name)
        print("wrote", name)


if __name__ == "__main__":
    main()
