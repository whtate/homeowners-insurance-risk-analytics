"""Single source of truth for table grain, table descriptions and column descriptions.

Used to: render data/data_dictionary.md, apply Unity Catalog COMMENTs in Databricks,
and populate Genie table/column descriptions.
Run:  python -m src.data_dictionary   (renders data/data_dictionary.md)
"""
from __future__ import annotations

from src import config as C

TABLES: dict[str, dict] = {
    "states": {
        "grain": "One row per state.",
        "description": "Reference list of the 10 synthetic operating states (illustrative only).",
        "columns": {
            "state_code": "Two-letter state code (PK).",
            "state_name": "State name.",
            "region": "Analytical region grouping.",
            "coastal_state": "True if the state has named-storm (hurricane) exposure in the generator.",
        },
    },
    "geo_zones": {
        "grain": "One row per synthetic geographic rating zone (stand-in for ZIP code).",
        "description": "Synthetic rating territories with a 1-99 geographic risk score (higher = more hazard).",
        "columns": {
            "geo_zone_id": "Synthetic zone identifier, e.g. FL-Z03 (PK).",
            "state_code": "State of the zone (FK -> states).",
            "coastal_zone": "True for coastal zones.",
            "geographic_risk_score": "Synthetic hazard score 1-99; higher means more wind/hurricane hazard.",
        },
    },
    "customers": {
        "grain": "One row per customer (named insured).",
        "description": "Synthetic customer attributes. Contains no personal information.",
        "columns": {
            "customer_id": "Customer identifier (PK).",
            "customer_age_band": "Age band of the named insured: 18-34, 35-49, 50-64, 65+.",
            "payment_plan": "Escrow (paid via mortgage), Annual Pay, or Monthly Installments.",
            "acquisition_channel": "Direct Online, Agent, or Partner Referral.",
            "prior_insurance": "True if the customer had prior homeowners coverage.",
            "customer_since": "Original inception date of the customer's policy.",
        },
    },
    "policies": {
        "grain": "One row per policy contract. Term-varying fields (effective/expiration dates, premium, status) reflect the LATEST term.",
        "description": "Homeowners policies. Use policy_terms for term-level premium and renewal analysis and monthly_exposure for earned premium.",
        "columns": {
            "policy_id": "Policy identifier (PK). Stable across renewals.",
            "customer_id": "Customer (FK -> customers).",
            "state": "State where the insured property is located (FK -> states).",
            "geo_zone_id": "Synthetic geographic rating zone (FK -> geo_zones).",
            "original_inception_date": "Date the policy was first written (may pre-date the reporting window).",
            "policy_effective_date": "Effective date of the latest term.",
            "policy_expiration_date": "Expiration date of the latest term.",
            "policy_status": "Status at 2025-12-31: Active, Expired (not renewed) or Cancelled (mid-term).",
            "cancel_date": "Mid-term cancellation date of the latest term, if cancelled.",
            "property_age": "Age of the dwelling in years at 2025-12-31. NULL where missing in source (not imputed).",
            "year_built": "Year the dwelling was built. NULL where missing in source.",
            "roof_age": "Age of the roof in years.",
            "property_value": "Estimated market value of the property (USD).",
            "construction_type": "Frame, Masonry, Masonry Veneer, or Superior (fire-resistive).",
            "square_feet": "Living area in square feet.",
            "coverage_amount": "Dwelling coverage limit (Coverage A, USD).",
            "deductible": "All-other-perils deductible (USD). Hurricane claims use max(deductible, 2% of coverage).",
            "annual_premium": "Annual written premium of the latest term (USD). NOT earned premium.",
            "risk_segment": "Underwriting tier from the rating plan: Preferred, Standard, Elevated, High Risk.",
            "geographic_risk_score": "Geographic risk score of the policy's zone (1-99).",
            "renewal_status": "Outcome of the most recent renewal decision: Renewed, Customer Non-Renewed, Company Non-Renewed, No Decision Yet, or Cancelled. Do NOT use for retention rates; use policy_terms.",
            "new_business_in_window": "True if the policy was first written on/after 2024-01-01.",
        },
    },
    "policy_terms": {
        "grain": "One row per annual policy term (new business or renewal).",
        "description": "Policy terms with written premium and renewal outcome. Source for written premium and retention.",
        "columns": {
            "term_id": "Term identifier (PK).",
            "policy_id": "Policy (FK -> policies).",
            "term_number": "1 = first term of the policy; >1 = renewal.",
            "term_effective_date": "Term start date. Written premium is recognized on this date.",
            "term_expiration_date": "Term end date (exclusive).",
            "written_premium": "Full annual premium written for the term (USD).",
            "rate_change_pct": "Premium change vs prior term for renewals (0.05 = +5%). NULL for first terms in data.",
            "prior_term_id": "Previous term of the same policy for renewals.",
            "cancel_date": "Mid-term cancellation date, if any.",
            "term_status": "Active, Expired or Cancelled at 2025-12-31.",
            "renewal_outcome": "Renewed, Customer Non-Renewed, Company Non-Renewed, Cancelled (mid-term) or Pending (expires after 2025-12-31).",
        },
    },
    "quotes": {
        "grain": "One row per quote.",
        "description": "New-business quotes issued 2024-01-01 to 2025-12-31 with conversion outcome.",
        "columns": {
            "quote_id": "Quote identifier (PK).",
            "quote_date": "Date the quote was issued.",
            "state": "State of the quoted property (FK -> states).",
            "geo_zone_id": "Synthetic geographic rating zone (FK -> geo_zones).",
            "quoted_premium": "Annual premium offered (USD).",
            "risk_segment": "Underwriting tier assigned at quote.",
            "property_age": "Dwelling age in years.",
            "roof_age": "Roof age in years.",
            "construction_type": "Construction type; 'Unknown' where missing in source.",
            "property_value": "Estimated property value (USD).",
            "coverage_amount": "Quoted dwelling coverage (USD).",
            "deductible": "Quoted deductible (USD).",
            "acquisition_channel": "Direct Online, Agent, or Partner Referral.",
            "conversion_status": "Bound, Not Taken (customer declined) or Declined - Underwriting.",
            "bound_policy_id": "Policy created from the quote when conversion_status = 'Bound' (FK -> policies).",
        },
    },
    "monthly_exposure": {
        "grain": "One row per policy per calendar month in force within the reporting window (PK: policy_id + reporting_month).",
        "description": "Monthly earned premium and earned exposure. The ONLY source for earned premium and exposure.",
        "columns": {
            "policy_id": "Policy (FK -> policies).",
            "reporting_month": "First day of the calendar month.",
            "term_id": "Term in force at month end (or the last term active in the month).",
            "earned_premium": "Premium earned in the month (USD) = written premium x days in force / term days.",
            "earned_exposure": "Exposure earned in the month in house-years (a full year in force = 1.0).",
            "days_in_force": "Days the policy was in force during the month.",
            "policy_status": "Status at month end: Active, Expired or Cancelled. Count 'Active' rows for policies in force.",
        },
    },
    "cat_events": {
        "grain": "One row per synthetic catastrophe event per state.",
        "description": "Randomly generated catastrophe events (hurricane, severe convective storm, freeze).",
        "columns": {
            "cat_event_id": "Event identifier (PK).",
            "state_code": "Affected state (FK -> states).",
            "peril": "Hurricane, Wind/Hail or Freeze.",
            "event_date": "Event date.",
            "intensity": "Synthetic intensity (base claim probability for an average property).",
        },
    },
    "claims": {
        "grain": "One row per reported claim, valued as of 2025-12-31.",
        "description": "Claims with paid, reserved and incurred amounts. Incurred = paid + outstanding reserves.",
        "columns": {
            "claim_id": "Claim identifier (PK).",
            "policy_id": "Policy (FK -> policies).",
            "term_id": "Policy term in force on the claim (accident) date (FK -> policy_terms).",
            "claim_date": "Accident (loss) date. Losses are assigned to periods by this date.",
            "report_date": "Date the claim was reported. Claims not reported by 2025-12-31 are absent (IBNR).",
            "claim_type": "Peril: Wind/Hail, Hurricane, Water Damage, Fire/Lightning, Theft/Vandalism, Liability, Freeze, Other.",
            "cat_event_id": "Catastrophe event the claim belongs to; NULL for non-catastrophe claims.",
            "claim_status": "Open, Closed, or Closed Without Payment. Closed Without Payment claims are excluded from claim counts.",
            "closed_date": "Date closed; NULL if open.",
            "paid_loss": "Cumulative loss paid to 2025-12-31 (USD), net of deductible.",
            "outstanding_reserves": "Case reserve outstanding at 2025-12-31 (USD); 0 for closed claims.",
            "incurred_loss": "paid_loss + outstanding_reserves (USD).",
        },
    },
    "claim_transactions": {
        "grain": "One row per claim financial transaction (several per claim).",
        "description": "Reserve and payment history. Do not join to claims and then sum claim-level amounts (double counting).",
        "columns": {
            "transaction_id": "Transaction identifier (PK).",
            "claim_id": "Claim (FK -> claims).",
            "transaction_date": "Transaction date.",
            "transaction_type": "RESERVE_SET, RESERVE_CHANGE or PAYMENT.",
            "paid_amount": "Payment amount (USD); 0 for reserve transactions.",
            "reserve_change": "Change in case reserve (USD); payments reduce reserve.",
        },
    },
}

VIEWS: dict[str, dict] = {
    "v_monthly_performance": {
        "grain": "reporting_month x state x risk_segment",
        "description": "Pre-aggregated monthly earned premium, exposure, policies in force and accident-month claims. Preferred source for loss ratio, frequency and severity. Sum components first, then divide.",
    },
    "v_claims_detail": {"grain": "one row per claim", "description": "Claims enriched with policy attributes, accident_month and is_counted_claim flag."},
    "v_policy_performance": {"grain": "one row per policy", "description": "Window totals per policy with characteristic bands (property age, roof age, premium band, geographic risk band)."},
    "v_quote_conversion": {"grain": "one row per quote", "description": "Quotes with is_bound flag for quote-to-bind conversion."},
    "v_renewal_outcomes": {"grain": "one row per term that reached a renewal decision", "description": "Retention denominator with customer attributes; is_renewed flag."},
    "v_written_premium": {"grain": "one row per term effective in the window", "description": "Written premium by term effective date with business_type (New Business / Renewal)."},
    "v_state_scorecard": {"grain": "one row per state", "description": "24-month state KPIs and 2025 vs 2024 growth."},
}


def render_markdown() -> str:
    lines = ["# Data Dictionary", "",
             "All data is **synthetic**. Reporting window: "
             f"{C.WINDOW_START} to {C.WINDOW_END}; claims valued as of {C.EVALUATION_DATE}.", "",
             "Generated from `src/data_dictionary.py` (single source for docs, Unity Catalog comments and Genie).", ""]
    for t, meta in TABLES.items():
        lines += [f"## `{t}`", "", f"**Grain:** {meta['grain']}", "", meta["description"], "",
                  "| Column | Description |", "|---|---|"]
        lines += [f"| `{c}` | {d} |" for c, d in meta["columns"].items()]
        lines.append("")
    lines += ["## Analytical views", "", "| View | Grain | Purpose |", "|---|---|---|"]
    lines += [f"| `{v}` | {m['grain']} | {m['description']} |" for v, m in VIEWS.items()]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    (C.DATA_DIR / "data_dictionary.md").write_text(render_markdown(), encoding="utf-8")
    print("wrote data/data_dictionary.md")
