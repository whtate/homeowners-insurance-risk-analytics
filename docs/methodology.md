# Methodology

## 1. Assumptions vs. findings

This project uses **synthetic data**. To avoid circular reasoning, generator *assumptions* are kept separate from analytical
*findings*.

| | Where | Nature |
|---|---|---|
| Assumptions (inputs) | `src/config.py`, constants at the top of `src/generate_data.py` | Chosen by design; documented below |
| Findings (outputs) | `reports/`, notebooks, validation report | Computed from the generated data; never typed in |

The generator does **not** set loss ratios, conversion rates or retention rates. It sets the *mechanisms* (risk drivers,
an imperfect rating plan, customer behavior, random catastrophes); the metrics emerge from simulation with a fixed seed
(`RANDOM_SEED = 20240101`). Where a finding recovers a mechanism the generator contains (for example, under-rated roof
age), that is stated explicitly. It shows the analysis can detect the effect; it is not evidence about real markets.

## 2. Synthetic data generation (`src/generate_data.py`)

**Scope:** 10 states (FL, LA, TX, SC, GA, NC, AL, MS, AZ, TN), reporting window 2024-01-01 to 2025-12-31, valuation
date 2025-12-31. The states are chosen for analytical illustration only and are not presented as any company's footprint.

| Component | Assumption |
|---|---|
| Geography | 12 synthetic rating zones per state with a 1-99 geographic risk score; coastal zones score higher in hurricane-exposed states. Zones replace ZIP codes. |
| Property | Age (gamma), roof age (<= property age), construction mix by state, value lognormal around a state median, coverage = value x U(0.85, 1.15), deductibles $500-$5,000. |
| Customer | Age band, payment plan (Escrow / Annual / Monthly), channel (Direct Online / Agent / Partner), prior insurance. |
| Non-catastrophe frequency | Peril-specific annual rates driven by property age (water), construction (fire), value (theft), roof age and hail exposure (wind/hail); monthly seasonality. |
| Catastrophe events | Random Poisson events per state and year: hurricanes (Jun-Nov, incl. tropical storms), severe convective storms (Mar-Jun), freezes (Jan-Feb). Each event's intensity is random; a property's claim probability = intensity x susceptibility (geography, construction, roof). 46 events were generated. |
| Severity | Lognormal by peril, scaled by coverage, capped at coverage (liability at $300k), net of deductible (hurricane: max(deductible, 2% of coverage)). **True loss-cost trend 7% per year.** |
| Rating plan (deliberately imperfect) | Premium = priced expected loss / 0.60 + $75 fee, x state rate-level index, x lognormal noise (sigma 0.07), floor $650, **cap 3% of coverage**. The plan under-rates roof age (factor^0.4), **caps the territorial factor** at 1.5, and applies a state **pricing-adequacy** factor (0.90-1.08). |
| Underwriting tier | Preferred / Standard / Elevated / High Risk from the rating plan's loss cost per $1,000 of coverage vs. the state median. |
| Quotes and conversion | 100,000 quotes with monthly seasonality and random state marketing trends. Bind probability falls with price relative to a simulated market price (so under-priced quotes convert more), varies by channel, and the intercept is calibrated to about 19% overall. Some High-Risk/old-roof quotes are declined by underwriting. |
| Renewals | Logistic renewal propensity: falls with rate change and claims; rises with tenure, escrow payment and older age bands. Company non-renewal is more likely after two or more claims. Renewal rate change = state filed rate change + noise + 8% claim surcharge. Mid-term cancellation hazard 4% per year. |
| Claim development | Report lag (exponential, peril-specific). Claims not reported by 2025-12-31 are **absent (IBNR)**. Closure time is lognormal; open claims carry case reserves of (ultimate - paid) x noise; about 3% of claims are denied. Transactions record reserve sets, payments and reserve changes, and reconcile to claim totals. |
| Calibration | Global frequency scale, initial book size and conversion target were tuned so volumes land near the targets (25k policies, 100k quotes, ~5k claims, ~300k exposure rows). The resulting frequency (~17 claims per 100 house-years) is **higher than typical real-world homeowners frequency**; this is a consequence of the requested claim volume. |
| Data-quality defects (raw layer only) | 480 duplicate quote rows, 950 missing construction types, 400 lowercase state codes, 600 duplicate exposure rows, 60 nonstandard claim-type labels, 90 missing property ages. Logged in `data/raw/_dq_injection_manifest.json`, which the cleaning code never reads. |

Realized volumes: 24,914 policies, 41,197 terms, 100,000 quotes, 5,119 claims (4,508 excluding Closed Without Payment),
325,625 exposure rows, 16,577 claim transactions.

## 3. Pipeline

1. `src.generate_data` writes raw CSV (with defects).
2. `src.clean_data` profiles the raw data, then dedupes, standardizes codes and labels, keeps missing `property_age` as NULL (no imputation), labels missing construction as `Unknown`, runs 48 validation checks (PK, FK, non-negativity, reconciliation, date logic, grain), and writes Parquet. Any FAIL stops the pipeline.
3. `src.build_database` creates DuckDB tables with **enforced** PK/FK/CHECK constraints, loads them in FK order, and creates the analytical views.
4. `databricks/setup.py` uploads the Parquet to a Unity Catalog volume and runs a 3-task serverless Job: PySpark ingestion into Delta with UC comments, informational PK/FK and enforced CHECK constraints; the reporting layer (same view SQL plus PySpark gold tables); and validation against control totals computed locally.
5. `src.calculate_metrics`, `src.pricing_scenarios` and `src.generate_report` produce the Pandas metrics, scenarios, charts and Markdown report.
6. `genie/` builds the Genie space, asks the questions and captures the answers. `src.validate_results` cross-checks all sources.

## 4. Metric definitions

See [`genie/business_definitions.md`](../genie/business_definitions.md). Key conventions: ratio of sums; accident-period
losses valued at 2025-12-31 (case incurred, no IBNR); exposure-based frequency (house-years); claim count excludes
Closed Without Payment; retention measured on renewal decisions in `policy_terms`.

## 5. Statistical methods

| Method | Where | Notes |
|---|---|---|
| Descriptive statistics, distributions, IQR outlier screen (log severity) | Notebook 01 | Large losses are flagged, not removed. |
| Spearman correlation (policy-level loss cost vs characteristics) | Notebook 01 | Descriptive only. |
| Trends: MoM, QoQ, YoY | Notebooks 02; `calculate_metrics.monthly_trend/quarterly_trend/yoy_by_state` | Latest two months flagged immature. |
| One-way characteristic analysis with claim counts | Notebook 03 | Claim counts shown for credibility. |
| **Poisson GLM**, log link, offset log(earned exposure) | Notebook 03 | Frequency relativities with 95% CIs. Pearson chi2/df = 0.99 (no overdispersion); deviance/df = 0.59 is low because most policies have small expected counts. Sensitivity: standard errors clustered by rating zone (shared catastrophe events) give a roof-age CI of 1.14-1.22 vs 1.14-1.23 model-based; zone clusters do not capture state-wide event dependence, so intervals may still be narrow. Not a rating plan: severity and catastrophe would need separate models. |
| Scenario / sensitivity analysis | Notebook 04; `src/pricing_scenarios.py` | Static and illustrative-elasticity variants. |

Not done (deliberately): causal claims, significance tests on two catastrophe years by state, or any rate indication.

## 6. Pricing scenario model

The model, its assumptions and its exclusions are documented in [`src/pricing_scenarios.py`](../src/pricing_scenarios.py).
Base year 2025. Static scenarios hold exposure and losses constant (modeled LR = LR / (1 + r)). The illustrative
elasticity variant assumes, without estimating them, retention -1.5 points and conversion -15% (relative) per +10% rate.
Excluded: expenses, LAE, reinsurance, catastrophe load, IBNR, trend, regulation, adverse selection and mix shift.
"Loss margin before expenses" is not profit.

## 7. Validation framework

See [`ai_usage_log.md`](ai_usage_log.md) and [`reports/validation_report.csv`](../reports/validation_report.csv).

Independent sources compared: Genie; validation SQL on DuckDB, written against **base tables** rather than the views Genie used; the same SQL on Databricks; Pandas computed from the definitions; the MCP tools; and Excel (Power Query + worksheet formulas over raw-grain CSVs; 47 checks).

Tolerances are 1e-6 for ratios (Genie rounds to 6 decimals) and $0.01 for amounts.

Status values:
- **PASS**, **FAIL**.
- **FLAG**: the numbers are right but the interpretation is problematic.
- **EXPECTED_MISMATCH**: deliberate demonstrations of wrong methods (average of ratios, fan-out join, counting Closed Without Payment claims), which must differ.

## 8. Limitations

- Synthetic data: findings describe the simulation, not any real market or company.
- Two years of catastrophe experience per state is not credible; state loss ratios swing heavily year to year (for example, TX 110% in 2024 vs 43% in 2025).
- No IBNR or loss development; recent months understate losses.
- Claim frequency is higher than typical real homeowners experience because of the volume targets.
- Expenses, reinsurance and investment income are not modeled; no profitability conclusions are drawn.
