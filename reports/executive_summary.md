# Executive Summary: Homeowners Portfolio Risk Review (Synthetic Data)

> **All data is synthetic**, generated for this portfolio project. Figures describe the simulation, not any real
> market or company. Losses are case-incurred, valued 2025-12-31, with no IBNR. Expenses are not modeled, so nothing
> here is a profitability measure.

## Portfolio at a glance (Jan 2024 - Dec 2025)

| Metric | 24 months | 2024 | 2025 |
|---|---|---|---|
| Earned premium | $110.9M | $38.3M | $72.7M |
| Incurred losses | $76.8M | $27.4M | $49.4M |
| **Loss ratio** | **69.3%** | 71.6% | 68.0% |
| Non-catastrophe loss ratio | 35.3% | | |
| Claim frequency (per 100 house-years) | 17.2 | 15.8 | 17.9 |
| Claim severity | $17,041 | $18,476 | $16,337 |
| Quote-to-bind | 18.7% | | |
| Retention | 87.5% | 89.8% | 86.4% |
| Written premium growth 2025 vs 2024 | +74.4% | | |

Catastrophe losses (hurricane, wind/hail, freeze) are **49% of incurred losses**. The book grew quickly: policies in
force reached 21,385 at December 2025.

## Key findings

1. **Three states drive the adverse result.** LA (141%), MS (112%) and AL (86%) have loss ratios well above the 69%
   portfolio. In all three the non-catastrophe loss ratio (30-35%) is **at or below** the portfolio's 35%, so the excess is
   catastrophe-driven. Two years of catastrophe experience is not credible on its own; state results swing heavily year to
   year (TX: 110% in 2024, 43% in 2025).
2. **High conversion coincides with high loss ratios.** LA and MS have the highest quote-to-bind rates (23.6%, 22.9% vs 18.7%).
   LA also has the lowest retention (76.9%) and the most company non-renewals. This pattern is consistent with prices that
   are attractive relative to the market but inadequate for the risk (adverse selection). It is a hypothesis to test, not a finding.
3. **Underwriting tiers are not fully reflected in price.** Loss ratio rises with tier: Preferred 61.6%, Standard 65.3%,
   Elevated 79.1%, High Risk 79.9% (24 months). If the rating plan were adequate across tiers, loss ratios would be similar.
4. **Roof age is the clearest property driver.** Loss ratio rises from 62% for roofs of 0-5 years to 89% for roofs over 20 years.
   A Poisson frequency model that controls for state, construction, deductible and geography gives **+18% claim frequency per
   10 years of roof age** (95% CI 14% to 23%). Frame construction runs at 74% vs masonry at 61%.
5. **Retention depends on payment plan.** Escrow 90.3%, annual pay 86.3%, monthly installments 82.9%.
6. **Rate need depends on trend.** Holding everything else constant, a 5% premium increase moves the 2025 modeled loss
   ratio from 68.0% to 64.8%. With a 7% severity trend the same increase gives 69.3% (worse than today); about 7% is needed to hold 68.0%.

## Recommended next steps (for investigation, not decisions)

| Priority | Recommendation | Why |
|---|---|---|
| 1 | Review LA and MS catastrophe exposure and rate adequacy using catastrophe-model output, not two years of experience | Excess is catastrophe-driven; adverse-selection signals present |
| 2 | Review roof-age and tier relativities with actuarial staff | Loss ratio rises consistently with roof age and tier; the GLM confirms the roof effect |
| 3 | Study NC and FL as candidates for controlled growth | Both have loss ratio and non-catastrophe loss ratio below the portfolio, with 73% and 70% premium growth |
| 4 | Investigate retention in monthly-pay and LA policies | Lowest retention segments |
| 5 | Add IBNR and development to monitoring | Recent months understate losses |

## How the numbers were checked

Every figure was reproduced by independent methods: Pandas, SQL on base tables in DuckDB and Databricks, and MCP tools.
Databricks Genie was evaluated on 10 business questions. Its arithmetic was correct in all 152 computed values checked. It made one
narrative error (Q5) and three interpretation problems: a silent change of period, a missing immaturity caveat, and
conclusions from cells with a single claim. Details: [`validation_report.csv`](validation_report.csv), [`../genie/configuration.md`](../genie/configuration.md).

Full report: [`portfolio_performance_report.md`](portfolio_performance_report.md).
