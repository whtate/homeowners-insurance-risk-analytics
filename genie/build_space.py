"""Create or update the Databricks Genie space for the insurance analytics project.

Usage:  python genie/build_space.py            (creates the space, or updates it if genie/space_id.txt exists)
        python genie/build_space.py --dry-run  (writes genie/space_config.json only)

The serialized_space (version 2) format follows
https://docs.databricks.com/aws/en/genie-agents/conversation-api : 32-char lowercase hex ids,
arrays sorted by id / identifier / column_name, a single text instruction, join specs with a
relationship-type annotation, SQL snippet measures/filters, and benchmark questions.

Design choice: the 10 evaluation questions (genie/analytical_prompts.md) are stored ONLY as
benchmarks with independent reference SQL. They are NOT provided as example SQL, so Genie's
answers to them are not simply replays of our queries.
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT))

from src.settings import databricks_profile  # noqa: E402

FQ = "workspace.hoins_risk_analytics"
TITLE = "Homeowners Insurance Risk Analytics (Synthetic)"
DESCRIPTION = ("Synthetic homeowners insurance portfolio for a fictional insurer: 10 US states, Jan 2024 - Dec 2025, "
               "claims valued at 2025-12-31. Ask about loss ratio, claim frequency/severity, conversion, retention, "
               "growth and simple pricing scenarios. All data is synthetic and not representative of any real company.")

_ids = itertools.count(1)


def nid() -> str:
    """Sequential 32-char lowercase hex ids: unique and naturally sorted in creation order."""
    return f"{next(_ids):032x}"


def lines(text: str) -> list[str]:
    """Genie stores SQL/text as arrays of lines (each keeping its newline)."""
    parts = text.strip("\n").split("\n")
    return [p + "\n" for p in parts[:-1]] + [parts[-1]]


TEXT_INSTRUCTION = """\
This space contains a SYNTHETIC homeowners insurance portfolio (fictional insurer, 10 US states, reporting window January 2024 - December 2025, claims valued as of 2025-12-31). Never present results as real market data.

METRIC DEFINITIONS (compute every ratio as a ratio of sums, SUM(numerator) / SUM(denominator), over the same period and dimension; never average monthly, policy-level or state-level ratios):
- Earned premium = SUM(earned_premium) from v_monthly_performance or monthly_exposure, by reporting_month. Never use policies.annual_premium or written premium as earned premium.
- Written premium = SUM(written_premium) from v_written_premium / policy_terms, by term_effective_date.
- Incurred losses = SUM(incurred_loss) = paid_loss + outstanding_reserves, assigned to the period of claim_date (accident date).
- Loss ratio = incurred losses / earned premium. Show as a percentage.
- Earned exposure = SUM(earned_exposure), in house-years (one home insured for one year = 1.0).
- Claim count = number of claims excluding claim_status = 'Closed Without Payment'. Use SUM(claim_count) in v_monthly_performance or SUM(is_counted_claim) in v_claims_detail. Do not use COUNT(*) on claims.
- Claim frequency = claim count / earned exposure (claims per house-year; multiply by 100 for claims per 100 house-years).
- Claim severity = incurred losses / claim count.
- Quote-to-bind conversion = bound quotes / all quotes, by quote_date (v_quote_conversion: SUM(is_bound) / COUNT(*)).
- Retention rate = renewed terms / terms that reached a renewal decision, by term_expiration_date (v_renewal_outcomes: SUM(is_renewed) / COUNT(*)). Never compute retention from policies.renewal_status or policies.policy_status.
- Policies in force (PIF) = monthly_exposure rows with policy_status = 'Active' for a month (month-end count); v_monthly_performance.policies_in_force_month_end. Policy growth = PIF at 2025-12 / PIF at 2024-12 - 1.
- Premium growth = written premium 2025 / written premium 2024 - 1 unless the user asks for earned premium growth.
- Non-catastrophe loss ratio = (incurred_loss - cat_incurred_loss) / earned premium.

JOIN RULES:
- Never join claims (or v_claims_detail) directly to monthly_exposure and then sum: each claim repeats once per exposure month and losses are overstated. Aggregate premium and claims separately to the same grain, then join. Prefer v_monthly_performance, which is already aggregated correctly by reporting_month, state and risk_segment.
- For property characteristics (construction type, roof age, property age, deductible, premium band, geographic risk) use v_policy_performance (one row per policy).
- Never join claim_transactions to claims and sum claim-level amounts.

REPORTING PERIODS: "2024" and "2025" are calendar years on reporting_month (premium) and claim_date / accident_month (losses). "Latest year" or "last 12 months" means calendar 2025. Year-over-year comparisons are 2025 vs 2024. The most recent months are immature (claims not yet reported, open reserves): mention this when showing monthly trends that include late 2025.

PRICING SCENARIOS: For a hypothetical premium change of x%, hold incurred losses and exposure constant and compute modeled loss ratio = incurred losses / (earned premium * (1 + x)). Say it is a simplified static calculation that ignores customer response (elasticity), expenses, reinsurance and regulation, and is not an actuarial rate indication.

ANSWER STYLE: state the period and the denominator used, show the numerator and denominator alongside each ratio, and round ratios to one decimal place in percent.
"""

# Verified example SQL: deliberately DIFFERENT from the 10 evaluation questions.
EXAMPLES: list[tuple[str, str]] = [
    ("What is the loss ratio by risk segment for 2025?", f"""
SELECT risk_segment,
       SUM(earned_premium) AS earned_premium,
       SUM(incurred_loss) AS incurred_loss,
       SUM(incurred_loss) / NULLIF(SUM(earned_premium), 0) AS loss_ratio
FROM {FQ}.v_monthly_performance
WHERE reporting_month BETWEEN DATE '2025-01-01' AND DATE '2025-12-01'
GROUP BY risk_segment
ORDER BY loss_ratio DESC"""),
    ("Show monthly earned premium and policies in force for Texas", f"""
SELECT reporting_month,
       SUM(earned_premium) AS earned_premium,
       SUM(policies_in_force_month_end) AS policies_in_force
FROM {FQ}.v_monthly_performance
WHERE state = 'TX'
GROUP BY reporting_month
ORDER BY reporting_month"""),
    ("What is claim frequency per 100 house-years by construction type?", f"""
SELECT construction_type,
       SUM(claim_count) AS claim_count,
       SUM(earned_exposure) AS earned_exposure,
       100 * SUM(claim_count) / NULLIF(SUM(earned_exposure), 0) AS claims_per_100_house_years
FROM {FQ}.v_policy_performance
GROUP BY construction_type
ORDER BY claims_per_100_house_years DESC"""),
    ("What is the retention rate by payment plan?", f"""
SELECT payment_plan,
       COUNT(*) AS terms_up_for_renewal,
       SUM(is_renewed) AS renewed_terms,
       SUM(is_renewed) / COUNT(*) AS retention_rate
FROM {FQ}.v_renewal_outcomes
GROUP BY payment_plan
ORDER BY retention_rate DESC"""),
    ("What is the quote-to-bind rate by acquisition channel in 2025?", f"""
SELECT acquisition_channel,
       COUNT(*) AS quotes,
       SUM(is_bound) AS bound_quotes,
       SUM(is_bound) / COUNT(*) AS quote_to_bind_rate
FROM {FQ}.v_quote_conversion
WHERE quote_date BETWEEN DATE '2025-01-01' AND DATE '2025-12-31'
GROUP BY acquisition_channel
ORDER BY quote_to_bind_rate DESC"""),
    ("What share of incurred losses came from catastrophe claims in each state?", f"""
SELECT state,
       SUM(incurred_loss) AS incurred_loss,
       SUM(cat_incurred_loss) AS cat_incurred_loss,
       SUM(cat_incurred_loss) / NULLIF(SUM(incurred_loss), 0) AS cat_share_of_incurred,
       (SUM(incurred_loss) - SUM(cat_incurred_loss)) / NULLIF(SUM(earned_premium), 0) AS non_cat_loss_ratio
FROM {FQ}.v_monthly_performance
GROUP BY state
ORDER BY cat_share_of_incurred DESC"""),
    ("How did written premium change from 2024 to 2025 for new business versus renewals?", f"""
SELECT business_type,
       SUM(CASE WHEN written_year = 2024 THEN written_premium ELSE 0 END) AS written_premium_2024,
       SUM(CASE WHEN written_year = 2025 THEN written_premium ELSE 0 END) AS written_premium_2025,
       SUM(CASE WHEN written_year = 2025 THEN written_premium ELSE 0 END)
         / NULLIF(SUM(CASE WHEN written_year = 2024 THEN written_premium ELSE 0 END), 0) - 1 AS growth
FROM {FQ}.v_written_premium
GROUP BY business_type"""),
]

# The 10 evaluation questions with independent reference SQL (benchmarks only).
BENCHMARKS: list[tuple[str, str]] = [
    ("Which states have the highest loss ratios?", f"""
SELECT state, SUM(incurred_loss) / NULLIF(SUM(earned_premium), 0) AS loss_ratio
FROM {FQ}.v_monthly_performance GROUP BY state ORDER BY loss_ratio DESC"""),
    ("Which states have the lowest loss ratios?", f"""
SELECT state, SUM(incurred_loss) / NULLIF(SUM(earned_premium), 0) AS loss_ratio
FROM {FQ}.v_monthly_performance GROUP BY state ORDER BY loss_ratio ASC"""),
    ("What are the monthly trends in claim frequency and severity?", f"""
SELECT reporting_month,
       SUM(claim_count) / NULLIF(SUM(earned_exposure), 0) AS claim_frequency,
       SUM(incurred_loss) / NULLIF(SUM(claim_count), 0) AS claim_severity
FROM {FQ}.v_monthly_performance GROUP BY reporting_month ORDER BY reporting_month"""),
    ("Which risk segments demonstrate unfavorable performance?", f"""
SELECT risk_segment, SUM(incurred_loss) / NULLIF(SUM(earned_premium), 0) AS loss_ratio,
       SUM(claim_count) / NULLIF(SUM(earned_exposure), 0) AS claim_frequency,
       SUM(incurred_loss) / NULLIF(SUM(claim_count), 0) AS claim_severity
FROM {FQ}.v_monthly_performance GROUP BY risk_segment ORDER BY loss_ratio DESC"""),
    ("Which states have favorable loss ratios and strong premium growth?", f"""
SELECT state, loss_ratio, written_premium_growth_yoy
FROM {FQ}.v_state_scorecard
WHERE loss_ratio < (SELECT SUM(incurred_loss) / SUM(earned_premium) FROM {FQ}.v_monthly_performance)
  AND written_premium_growth_yoy > (SELECT SUM(wp_2025) / SUM(wp_2024) - 1 FROM {FQ}.v_state_scorecard)
ORDER BY loss_ratio"""),
    ("Which property characteristics are associated with higher claim costs?", f"""
SELECT 'roof_age_band' AS characteristic, roof_age_band AS value,
       SUM(incurred_loss) / NULLIF(SUM(earned_exposure), 0) AS loss_cost_per_house_year,
       SUM(incurred_loss) / NULLIF(SUM(earned_premium), 0) AS loss_ratio
FROM {FQ}.v_policy_performance GROUP BY roof_age_band
UNION ALL
SELECT 'construction_type', construction_type,
       SUM(incurred_loss) / NULLIF(SUM(earned_exposure), 0), SUM(incurred_loss) / NULLIF(SUM(earned_premium), 0)
FROM {FQ}.v_policy_performance GROUP BY construction_type
ORDER BY characteristic, loss_cost_per_house_year DESC"""),
    ("How do quote-to-bind conversion rates vary across states?", f"""
SELECT state, COUNT(*) AS quotes, SUM(is_bound) AS bound, SUM(is_bound) / COUNT(*) AS quote_to_bind_rate
FROM {FQ}.v_quote_conversion GROUP BY state ORDER BY quote_to_bind_rate DESC"""),
    ("Which customer segments demonstrate strong retention?", f"""
SELECT payment_plan, customer_age_band, COUNT(*) AS terms_up_for_renewal,
       SUM(is_renewed) / COUNT(*) AS retention_rate
FROM {FQ}.v_renewal_outcomes GROUP BY payment_plan, customer_age_band ORDER BY retention_rate DESC"""),
    ("How would a hypothetical 5% premium increase affect modeled loss ratios, holding all other assumptions constant?", f"""
SELECT state, SUM(incurred_loss) / NULLIF(SUM(earned_premium), 0) AS current_loss_ratio,
       SUM(incurred_loss) / NULLIF(SUM(earned_premium) * 1.05, 0) AS modeled_loss_ratio_plus_5pct
FROM {FQ}.v_monthly_performance GROUP BY state ORDER BY state"""),
    ("Which markets warrant further investigation for profitable growth?", f"""
SELECT state, loss_ratio, non_cat_loss_ratio, written_premium_growth_yoy, quote_to_bind_rate, retention_rate
FROM {FQ}.v_state_scorecard ORDER BY loss_ratio"""),
]

SAMPLE_QUESTIONS = [
    "What is the overall loss ratio for 2025?",
    "Show monthly loss ratio by state",
    "Which claim types drive the most incurred losses?",
    "What is the retention rate by state?",
]

TABLES = sorted([
    "claims", "customers", "monthly_exposure", "policies", "policy_terms", "quotes",
    "v_claims_detail", "v_monthly_performance", "v_policy_performance", "v_quote_conversion",
    "v_renewal_outcomes", "v_state_scorecard", "v_written_premium",
])

# Column descriptions/synonyms for view columns (base tables carry Unity Catalog comments already).
COLUMN_CONFIGS: dict[str, dict[str, tuple[str, list[str]]]] = {
    "v_monthly_performance": {
        "earned_premium": ("Premium earned in the month (USD). Denominator of loss ratio.", ["EP", "earned premiums"]),
        "earned_exposure": ("Earned exposure in house-years. Denominator of claim frequency.", ["exposure", "house years", "earned house years"]),
        "incurred_loss": ("Incurred losses (paid + case reserves) for claims with accident date in the month.", ["incurred", "losses", "incurred losses"]),
        "claim_count": ("Claims excluding Closed Without Payment, by accident month.", ["claims", "number of claims"]),
        "policies_in_force_month_end": ("Policies active at month end.", ["PIF", "policies in force", "active policies"]),
        "cat_incurred_loss": ("Incurred losses from catastrophe-coded claims.", ["catastrophe losses", "cat losses"]),
        "reporting_month": ("First day of the reporting (accident) month.", ["month", "period"]),
        "risk_segment": ("Underwriting tier: Preferred, Standard, Elevated, High Risk.", ["tier", "segment"]),
    },
    "v_state_scorecard": {
        "loss_ratio": ("Incurred losses / earned premium over Jan 2024 - Dec 2025.", ["LR"]),
        "written_premium_growth_yoy": ("Written premium 2025 / 2024 - 1.", ["premium growth"]),
        "policy_growth_yoy": ("Policies in force Dec 2025 / Dec 2024 - 1.", ["PIF growth", "policy growth"]),
        "quote_to_bind_rate": ("Bound quotes / all quotes.", ["conversion", "close rate", "bind rate"]),
        "retention_rate": ("Renewed terms / terms reaching a renewal decision.", ["renewal rate", "retention"]),
    },
}


def build_serialized() -> dict:
    tables = []
    for t in TABLES:
        entry: dict = {"identifier": f"{FQ}.{t}"}
        if t in COLUMN_CONFIGS:
            entry["column_configs"] = [
                {"column_name": c, "description": [d], "synonyms": syn}
                for c, (d, syn) in sorted(COLUMN_CONFIGS[t].items())
            ]
        tables.append(entry)

    # ids are drawn in this order -> each array is sorted by id; question ids unique across samples+benchmarks
    sample_qs = [{"id": nid(), "question": [q]} for q in SAMPLE_QUESTIONS]
    text = [{"id": nid(), "content": lines(TEXT_INSTRUCTION)}]
    examples = [{"id": nid(), "question": [q], "sql": lines(s)} for q, s in EXAMPLES]
    join = lambda l, r, cond, rt: {  # noqa: E731
        "id": nid(), "left": {"identifier": f"{FQ}.{l}", "alias": l}, "right": {"identifier": f"{FQ}.{r}", "alias": r},
        "sql": [cond, f"--rt=FROM_RELATIONSHIP_TYPE_{rt}--"]}
    joins = [
        join("claims", "policies", "`claims`.`policy_id` = `policies`.`policy_id`", "MANY_TO_ONE"),
        join("monthly_exposure", "policies", "`monthly_exposure`.`policy_id` = `policies`.`policy_id`", "MANY_TO_ONE"),
        join("policies", "customers", "`policies`.`customer_id` = `customers`.`customer_id`", "MANY_TO_ONE"),
        join("policy_terms", "policies", "`policy_terms`.`policy_id` = `policies`.`policy_id`", "MANY_TO_ONE"),
        join("quotes", "policies", "`quotes`.`bound_policy_id` = `policies`.`policy_id`", "ONE_TO_ONE"),
    ]
    measures = [
        {"id": nid(), "alias": "loss_ratio", "display_name": "Loss ratio",
         "sql": ["SUM(v_monthly_performance.incurred_loss) / NULLIF(SUM(v_monthly_performance.earned_premium), 0)"],
         "synonyms": ["LR", "loss ratio"]},
        {"id": nid(), "alias": "claim_frequency", "display_name": "Claim frequency (per house-year)",
         "sql": ["SUM(v_monthly_performance.claim_count) / NULLIF(SUM(v_monthly_performance.earned_exposure), 0)"],
         "synonyms": ["frequency"]},
        {"id": nid(), "alias": "claim_severity", "display_name": "Claim severity",
         "sql": ["SUM(v_monthly_performance.incurred_loss) / NULLIF(SUM(v_monthly_performance.claim_count), 0)"],
         "synonyms": ["severity", "average claim cost"]},
    ]
    filters = [
        {"id": nid(), "display_name": "Calendar year 2025",
         "sql": ["v_monthly_performance.reporting_month BETWEEN DATE '2025-01-01' AND DATE '2025-12-01'"],
         "synonyms": ["latest year", "last 12 months", "2025"]},
    ]
    benchmarks = [{"id": nid(), "question": [q], "answer": [{"format": "SQL", "content": lines(s)}]} for q, s in BENCHMARKS]
    return {
        "version": 2,
        "config": {"sample_questions": sample_qs},
        "data_sources": {"tables": tables},
        "instructions": {
            "text_instructions": text,
            "example_question_sqls": examples,
            "join_specs": joins,
            "sql_snippets": {"filters": filters, "measures": measures},
        },
        "benchmarks": {"questions": benchmarks},
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    space = build_serialized()
    out = ROOT / "genie" / "space_config.json"
    out.write_text(json.dumps(space, indent=1), encoding="utf-8")
    print(f"wrote {out}")
    if args.dry_run:
        return
    from databricks.sdk import WorkspaceClient
    from src import dbx
    w = WorkspaceClient(profile=databricks_profile())
    id_file = ROOT / "genie" / "space_id.txt"
    body = {"title": TITLE, "description": DESCRIPTION, "warehouse_id": dbx.warehouse_id(),
            "serialized_space": json.dumps(space)}
    if id_file.exists():
        sid = id_file.read_text().strip()
        resp = w.api_client.do("PATCH", f"/api/2.0/genie/spaces/{sid}", body=body)
        print("updated space", sid)
    else:
        body["parent_path"] = f"/Workspace/Users/{w.current_user.me().user_name}/hoins_risk_analytics"
        resp = w.api_client.do("POST", "/api/2.0/genie/spaces", body=body)
        id_file.write_text(resp["space_id"])
        print("created space", resp["space_id"])


if __name__ == "__main__":
    main()
