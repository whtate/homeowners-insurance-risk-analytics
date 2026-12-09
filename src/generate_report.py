"""Generate the recurring portfolio performance report (charts + Markdown + key figures).

Run:  python -m src.generate_report
Outputs: reports/portfolio_performance_report.md, reports/key_figures.json,
         reports/analytical_results/*.csv, docs/screenshots/*.png
Every number in the report is computed at run time; nothing is typed in by hand.
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, timezone

import pandas as pd

from src import calculate_metrics as M
from src import charts
from src import config as C
from src import pricing_scenarios as P

log = logging.getLogger(__name__)
FIG = C.PROJECT_ROOT / "docs" / "screenshots"


def pct(x: float, d: int = 1) -> str:
    return f"{x:.{d}%}"


def usd(x: float) -> str:
    return f"${x:,.0f}"


def build() -> dict:
    t = M.load_clean()
    t["customers"] = pd.read_parquet(C.CLEAN_DIR / "customers.parquet")
    res = M.run_all(t)
    C.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    for name, df in res.items():
        df.to_csv(C.RESULTS_DIR / f"{name}.csv", index=False, float_format="%.6f")

    s = res["portfolio_summary"].iloc[0]
    s24, s25 = res["portfolio_summary_2024"].iloc[0], res["portfolio_summary_2025"].iloc[0]
    state = res["state_performance"]
    yoy = res["state_yoy"]
    score = state.merge(yoy[["state", "written_premium_growth_yoy", "policy_growth_yoy"]], on="state") \
                 .merge(res["conversion_by_state"][["state", "quote_to_bind_rate"]], on="state") \
                 .merge(res["retention_by_state"][["state", "retention_rate"]], on="state")
    score["non_cat_loss_ratio"] = (score.incurred_loss - score.cat_incurred_loss) / score.earned_premium
    wp = t["policy_terms"]
    port_growth = wp.loc[wp.term_effective_date.dt.year == 2025, "written_premium"].sum() / \
        wp.loc[wp.term_effective_date.dt.year == 2024, "written_premium"].sum() - 1
    port_noncat = (state.incurred_loss.sum() - state.cat_incurred_loss.sum()) / state.earned_premium.sum()
    candidates = score[(score.loss_ratio < s.loss_ratio) & (score.non_cat_loss_ratio < port_noncat)].sort_values("written_premium_growth_yoy", ascending=False)
    watch = score[score.loss_ratio > 1.0].sort_values("loss_ratio", ascending=False)

    base = P.baseline(t)
    static = P.standard_scenarios(base)
    elastic = P.standard_scenarios(base, with_elasticity=True)
    static.to_csv(C.RESULTS_DIR / "pricing_scenarios_portfolio_2025.csv", index=False, float_format="%.6f")
    by_state = pd.concat([P.standard_scenarios(P.baseline(t, st)).assign(state=st) for st in sorted(state.state)])
    by_state.to_csv(C.RESULTS_DIR / "pricing_scenarios_by_state_2025.csv", index=False, float_format="%.6f")

    charts.loss_ratio_by_state(state, s.loss_ratio, FIG / "loss_ratio_by_state.png")
    charts.monthly_frequency_severity(res["monthly_trend"], FIG / "monthly_frequency_severity.png")
    roof = res["perf_by_roof_age"]
    charts.characteristic_bars(roof, "roof_age", "Loss ratio by roof age (24 months)", FIG / "loss_ratio_by_roof_age.png")
    charts.growth_vs_loss_ratio(score, s.loss_ratio, port_growth, FIG / "growth_vs_loss_ratio.png")
    charts.pricing_scenarios(static, elastic, FIG / "pricing_scenarios.png")

    seg = res["risk_segment_performance"].set_index("risk_segment")
    seg25 = M.performance_by(t, ["risk_segment"], date(2025, 1, 1), date(2025, 12, 31)).set_index("risk_segment")
    ct = res["claim_type_distribution"].set_index("claim_type")
    kf = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "window": [str(C.WINDOW_START), str(C.WINDOW_END)],
        "portfolio": {k: (float(v) if not isinstance(v, str) else v) for k, v in s.items()},
        "portfolio_2024": {k: float(v) for k, v in s24.items()},
        "portfolio_2025": {k: float(v) for k, v in s25.items()},
        "portfolio_non_cat_loss_ratio": float(port_noncat),
        "portfolio_written_premium_growth": float(port_growth),
        "cat_share_of_incurred": float(state.cat_incurred_loss.sum() / state.incurred_loss.sum()),
        "state_scorecard": score.round(6).to_dict(orient="records"),
        "risk_segment_window": seg[["loss_ratio", "claim_frequency", "claim_severity"]].round(6).to_dict(orient="index"),
        "risk_segment_2025": seg25[["loss_ratio"]].round(6).to_dict(orient="index"),
        "roof_age": roof.set_index("roof_age")[["loss_ratio", "claim_frequency"]].round(6).to_dict(orient="index"),
        "construction": res["perf_by_construction"].set_index("construction_type")[["loss_ratio", "claim_frequency"]].round(6).to_dict(orient="index"),
        "premium_band": res["perf_by_premium_band"].set_index("annual_premium")[["loss_ratio"]].round(6).to_dict(orient="index"),
        "claim_type_share": ct["share_of_incurred"].round(6).to_dict(),
        "retention_by_payment_plan": res["retention_by_payment_plan"].set_index("payment_plan")["retention_rate"].round(6).to_dict(),
        "conversion_by_channel": res["conversion_by_channel"].set_index("acquisition_channel")["quote_to_bind_rate"].round(6).to_dict(),
        "growth_candidates": candidates.state.tolist(),
        "loss_ratio_above_100pct": watch.state.tolist(),
        "pricing_2025_static": static.set_index("name")["modeled_loss_ratio"].round(6).to_dict(),
        "pricing_2025_elastic_premium_change": elastic.set_index("name")["premium_change_vs_base"].round(6).to_dict(),
    }
    (C.REPORTS_DIR / "key_figures.json").write_text(json.dumps(kf, indent=1, default=float), encoding="utf-8")
    write_markdown(kf, score, res, static)
    return kf


def write_markdown(kf: dict, score: pd.DataFrame, res: dict, static: pd.DataFrame) -> None:
    p, p24, p25 = kf["portfolio"], kf["portfolio_2024"], kf["portfolio_2025"]
    rows = "\n".join(
        f"| {r.state} | {usd(r.earned_premium)} | {usd(r.incurred_loss)} | {int(r.claim_count):,} | {pct(r.loss_ratio)} | {pct(r.non_cat_loss_ratio)} | {r.claim_frequency * 100:.1f} | "
        f"{usd(r.claim_severity)} | {pct(r.written_premium_growth_yoy)} | {pct(r.quote_to_bind_rate)} | {pct(r.retention_rate)} |"
        for r in score.sort_values("loss_ratio", ascending=False).itertuples())
    q = res["quarterly_trend"]
    qrows = "\n".join(f"| {r.quarter} | {usd(r.earned_premium)} | {pct(r.loss_ratio)} | {r.claim_frequency * 100:.1f} | {usd(r.claim_severity)} |"
                      for r in q.itertuples())
    srows = "\n".join(f"| {r.name} | {pct(r.modeled_loss_ratio)} | {usd(r.modeled_earned_premium)} | {usd(r.loss_margin_before_expenses)} |"
                      for r in static.itertuples())
    md = f"""# Portfolio Performance Report (automated)

Generated {kf['generated_at_utc']} by `python -m src.generate_report`. **Synthetic data.** Window {kf['window'][0]} to {kf['window'][1]};
losses on an accident-period basis, valued 2025-12-31 (case incurred, no IBNR).

## Portfolio KPIs

| Metric | 24 months | 2024 | 2025 |
|---|---|---|---|
| Earned premium | {usd(p['earned_premium'])} | {usd(p24['earned_premium'])} | {usd(p25['earned_premium'])} |
| Written premium | {usd(p['written_premium'])} | {usd(p24['written_premium'])} | {usd(p25['written_premium'])} |
| Incurred losses | {usd(p['incurred_loss'])} | {usd(p24['incurred_loss'])} | {usd(p25['incurred_loss'])} |
| Paid losses | {usd(p['paid_loss'])} | {usd(p24['paid_loss'])} | {usd(p25['paid_loss'])} |
| Outstanding reserves | {usd(p['outstanding_reserves'])} | {usd(p24['outstanding_reserves'])} | {usd(p25['outstanding_reserves'])} |
| Loss ratio | {pct(p['loss_ratio'])} | {pct(p24['loss_ratio'])} | {pct(p25['loss_ratio'])} |
| Claim count | {int(p['claim_count']):,} | {int(p24['claim_count']):,} | {int(p25['claim_count']):,} |
| Claim frequency (per 100 house-years) | {p['claim_frequency'] * 100:.1f} | {p24['claim_frequency'] * 100:.1f} | {p25['claim_frequency'] * 100:.1f} |
| Claim severity | {usd(p['claim_severity'])} | {usd(p24['claim_severity'])} | {usd(p25['claim_severity'])} |
| Quote-to-bind | {pct(p['quote_to_bind_rate'])} | {pct(p24['quote_to_bind_rate'])} | {pct(p25['quote_to_bind_rate'])} |
| Retention | {pct(p['retention_rate'])} | {pct(p24['retention_rate'])} | {pct(p25['retention_rate'])} |
| Active policies at period end | {int(p['active_policies_at_period_end']):,} | {int(p24['active_policies_at_period_end']):,} | {int(p25['active_policies_at_period_end']):,} |

Non-catastrophe loss ratio (24 months): {pct(kf['portfolio_non_cat_loss_ratio'])}. Catastrophe share of incurred: {pct(kf['cat_share_of_incurred'])}.
Written premium growth 2025 vs 2024: {pct(kf['portfolio_written_premium_growth'])}.

## State scorecard (24 months; growth = 2025 vs 2024 written premium)

Loss ratio = incurred losses / earned premium (both columns shown so each ratio can be recomputed). Claims exclude Closed Without Payment. Retention = renewed / all renewal decisions (incl. company non-renewals).

| State | Earned premium | Incurred losses | Claims | Loss ratio | Non-cat LR | Freq /100 | Severity | WP growth | Quote-to-bind | Retention |
|---|---|---|---|---|---|---|---|---|---|---|
{rows}

![Loss ratio by state](../docs/screenshots/loss_ratio_by_state.png)

## Quarterly trend

| Quarter | Earned premium | Loss ratio | Freq /100 | Severity |
|---|---|---|---|---|
{qrows}

![Monthly frequency and severity](../docs/screenshots/monthly_frequency_severity.png)

## Pricing scenarios (2025 base, static)

| Scenario | Modeled LR | Modeled earned premium | Loss margin before expenses |
|---|---|---|---|
{srows}

Loss margin before expenses is **not** underwriting profit (expenses, LAE, reinsurance and catastrophe load excluded).
"""
    (C.REPORTS_DIR / "portfolio_performance_report.md").write_text(md, encoding="utf-8")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    kf = build()
    log.info("report written; candidates=%s, LR>100%%=%s", kf["growth_candidates"], kf["loss_ratio_above_100pct"])


if __name__ == "__main__":
    main()
