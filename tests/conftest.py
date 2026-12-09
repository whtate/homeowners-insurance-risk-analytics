"""Shared fixtures: a tiny, hand-checkable dataset with independently calculated expected values.

Hand calculation (Jan-Feb 2024):
  monthly_exposure  P1: Jan EP 100 EE 0.10, Feb EP 100 EE 0.10   (FL, Standard)
                    P2: Jan EP  50 EE 0.10, Feb EP  50 EE 0.10   (FL, Preferred, no claims)
                    P3: Jan EP 200 EE 0.10, Feb EP 100 EE 0.05   (TX, High Risk, cancelled 2024-02-15)
  claims  CL1 P1 2024-01-15 paid 200 + reserve 100 = 300 (Open)
          CL2 P1 2024-02-10 paid 100                = 100 (Closed)
          CL3 P3 2024-01-20 0                        (Closed Without Payment -> not counted)
          CL4 P3 2024-02-05 paid 50                 =  50 (Closed)
  Portfolio: EP 600, EE 0.55, incurred 450, counted claims 3
             loss ratio 0.75, frequency 3/0.55 = 5.454545..., severity 150
  FL: EP 300, incurred 400, LR 1.333333, claims 2, EE 0.40
  TX: EP 300, incurred  50, LR 0.166667, claims 1, EE 0.15
  January only: EP 350, incurred 300 (CL1 + CL3), counted claims 1, LR 0.857143
  Retention (terms with a renewal decision): T1 Renewed, T3 Customer Non-Renewed -> 1/2 = 0.5
             (T4 cancelled mid-term is excluded; T2 pending is excluded)
  Quotes: Q1 FL Bound, Q2 FL Not Taken, Q3 TX Not Taken, Q4 TX Declined -> overall 0.25, FL 0.5, TX 0.0
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

D = pd.Timestamp


def _tiny() -> dict[str, pd.DataFrame]:
    states = pd.DataFrame({"state_code": ["FL", "TX"], "state_name": ["Florida", "Texas"],
                           "region": ["Southeast", "South Central"], "coastal_state": [True, True]})
    zones = pd.DataFrame({"geo_zone_id": ["FL-Z01", "TX-Z01"], "state_code": ["FL", "TX"],
                          "coastal_zone": [True, False], "geographic_risk_score": [80, 40]})
    customers = pd.DataFrame({"customer_id": ["C1", "C2", "C3"], "customer_age_band": ["35-49", "65+", "18-34"],
                              "payment_plan": ["Escrow", "Annual Pay", "Monthly Installments"],
                              "acquisition_channel": ["Agent", "Direct Online", "Direct Online"],
                              "prior_insurance": [True, True, False],
                              "customer_since": [D("2020-07-01"), D("2023-03-01"), D("2023-11-01")]})
    policies = pd.DataFrame({
        "policy_id": ["P1", "P2", "P3"], "customer_id": ["C1", "C2", "C3"], "state": ["FL", "FL", "TX"],
        "geo_zone_id": ["FL-Z01", "FL-Z01", "TX-Z01"],
        "original_inception_date": [D("2020-07-01"), D("2023-03-01"), D("2023-11-01")],
        "policy_effective_date": [D("2024-07-01"), D("2023-03-01"), D("2023-11-01")],
        "policy_expiration_date": [D("2025-07-01"), D("2024-03-01"), D("2024-11-01")],
        "policy_status": ["Active", "Expired", "Cancelled"],
        "cancel_date": [pd.NaT, pd.NaT, D("2024-02-15")],
        "property_age": pd.array([20, 5, 40], dtype="Int64"), "year_built": pd.array([2005, 2020, 1985], dtype="Int64"),
        "roof_age": [10, 5, 22], "property_value": [300000.0, 400000.0, 200000.0],
        "construction_type": ["Frame", "Masonry", "Frame"], "square_feet": [1800, 2200, 1500],
        "coverage_amount": [300000.0, 400000.0, 200000.0], "deductible": [1000.0, 2500.0, 1000.0],
        "annual_premium": [1300.0, 600.0, 1000.0], "risk_segment": ["Standard", "Preferred", "High Risk"],
        "geographic_risk_score": [80, 80, 40],
        "renewal_status": ["Renewed", "Customer Non-Renewed", "Cancelled"],
        "new_business_in_window": [False, False, False],
    })
    terms = pd.DataFrame({
        "term_id": ["T1", "T2", "T3", "T4"], "policy_id": ["P1", "P1", "P2", "P3"], "term_number": [4, 5, 1, 1],
        "term_effective_date": [D("2023-07-01"), D("2024-07-01"), D("2023-03-01"), D("2023-11-01")],
        "term_expiration_date": [D("2024-07-01"), D("2025-07-01"), D("2024-03-01"), D("2024-11-01")],
        "written_premium": [1200.0, 1300.0, 600.0, 1000.0], "rate_change_pct": [None, 0.0833, None, None],
        "prior_term_id": [None, "T1", None, None], "cancel_date": [pd.NaT, pd.NaT, pd.NaT, D("2024-02-15")],
        "term_status": ["Expired", "Active", "Expired", "Cancelled"],
        "renewal_outcome": ["Renewed", "Pending", "Customer Non-Renewed", "Cancelled"],
    })
    exposure = pd.DataFrame({
        "policy_id": ["P1", "P1", "P2", "P2", "P3", "P3"],
        "reporting_month": [D("2024-01-01"), D("2024-02-01")] * 3,
        "term_id": ["T1", "T1", "T3", "T3", "T4", "T4"],
        "earned_premium": [100.0, 100.0, 50.0, 50.0, 200.0, 100.0],
        "earned_exposure": [0.10, 0.10, 0.10, 0.10, 0.10, 0.05],
        "days_in_force": [31, 29, 31, 29, 31, 14],
        "policy_status": ["Active", "Active", "Active", "Active", "Active", "Cancelled"],
    })
    cat = pd.DataFrame({"cat_event_id": ["CAT-1"], "state_code": ["TX"], "peril": ["Wind/Hail"],
                        "event_date": [D("2024-02-05")], "intensity": [0.02]})
    claims = pd.DataFrame({
        "claim_id": ["CL1", "CL2", "CL3", "CL4"], "policy_id": ["P1", "P1", "P3", "P3"],
        "term_id": ["T1", "T1", "T4", "T4"],
        "claim_date": [D("2024-01-15"), D("2024-02-10"), D("2024-01-20"), D("2024-02-05")],
        "report_date": [D("2024-01-16"), D("2024-02-12"), D("2024-01-21"), D("2024-02-06")],
        "claim_type": ["Water Damage", "Fire/Lightning", "Theft/Vandalism", "Wind/Hail"],
        "cat_event_id": [None, None, None, "CAT-1"],
        "claim_status": ["Open", "Closed", "Closed Without Payment", "Closed"],
        "closed_date": [pd.NaT, D("2024-03-01"), D("2024-02-01"), D("2024-03-01")],
        "paid_loss": [200.0, 100.0, 0.0, 50.0], "outstanding_reserves": [100.0, 0.0, 0.0, 0.0],
        "incurred_loss": [300.0, 100.0, 0.0, 50.0],
    })
    tx = pd.DataFrame({
        "transaction_id": ["CL1-01", "CL1-02", "CL2-01", "CL2-02", "CL3-01", "CL3-02", "CL4-01", "CL4-02"],
        "claim_id": ["CL1", "CL1", "CL2", "CL2", "CL3", "CL3", "CL4", "CL4"],
        "transaction_date": [D("2024-01-16"), D("2024-01-30"), D("2024-02-12"), D("2024-03-01"),
                             D("2024-01-21"), D("2024-02-01"), D("2024-02-06"), D("2024-03-01")],
        "transaction_type": ["RESERVE_SET", "PAYMENT", "RESERVE_SET", "PAYMENT", "RESERVE_SET", "RESERVE_CHANGE",
                             "RESERVE_SET", "PAYMENT"],
        "paid_amount": [0.0, 200.0, 0.0, 100.0, 0.0, 0.0, 0.0, 50.0],
        "reserve_change": [300.0, -200.0, 100.0, -100.0, 500.0, -500.0, 50.0, -50.0],
    })
    quotes = pd.DataFrame({
        "quote_id": ["Q1", "Q2", "Q3", "Q4"], "quote_date": [D("2024-01-05"), D("2024-01-06"), D("2024-02-01"), D("2024-02-02")],
        "state": ["FL", "FL", "TX", "TX"], "geo_zone_id": ["FL-Z01", "FL-Z01", "TX-Z01", "TX-Z01"],
        "quoted_premium": [600.0, 900.0, 1100.0, 2000.0], "risk_segment": ["Preferred", "Standard", "Standard", "High Risk"],
        "property_age": [5, 30, 12, 60], "roof_age": [5, 15, 10, 25], "construction_type": ["Masonry", "Frame", "Frame", "Frame"],
        "property_value": [400000.0, 250000.0, 300000.0, 180000.0], "coverage_amount": [400000.0, 250000.0, 300000.0, 180000.0],
        "deductible": [2500.0, 1000.0, 1000.0, 500.0], "acquisition_channel": ["Direct Online", "Agent", "Agent", "Direct Online"],
        "conversion_status": ["Bound", "Not Taken", "Not Taken", "Declined - Underwriting"],
        "bound_policy_id": ["P2", None, None, None],
    })
    return {"states": states, "geo_zones": zones, "customers": customers, "policies": policies,
            "policy_terms": terms, "quotes": quotes, "monthly_exposure": exposure, "cat_events": cat,
            "claims": claims, "claim_transactions": tx}


@pytest.fixture
def tiny() -> dict[str, pd.DataFrame]:
    return _tiny()


def full_data_available() -> bool:
    from src import config as C
    return (C.CLEAN_DIR / "claims.parquet").exists() and C.DUCKDB_PATH.exists()


requires_full_data = pytest.mark.skipif(not full_data_available(),
                                        reason="full dataset not generated; run the pipeline first")
