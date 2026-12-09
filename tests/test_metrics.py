"""Metric calculations against hand-calculated expected values (see conftest docstring)."""
from __future__ import annotations

import math
from datetime import date

import pandas as pd
import pytest

from src import calculate_metrics as M
from tests.conftest import requires_full_data

JAN = (date(2024, 1, 1), date(2024, 1, 31))
WINDOW = (date(2024, 1, 1), date(2025, 12, 31))


def test_portfolio_loss_ratio_frequency_severity(tiny):
    s = M.portfolio_summary(tiny, *WINDOW)
    assert s["earned_premium"] == pytest.approx(600.0)
    assert s["earned_exposure"] == pytest.approx(0.55)
    assert s["incurred_loss"] == pytest.approx(450.0)
    assert s["claim_count"] == 3                       # CWP claim excluded
    assert s["loss_ratio"] == pytest.approx(0.75)
    assert s["claim_frequency"] == pytest.approx(3 / 0.55)
    assert s["claim_severity"] == pytest.approx(150.0)
    assert s["paid_loss"] == pytest.approx(350.0)
    assert s["outstanding_reserves"] == pytest.approx(100.0)


def test_state_metrics(tiny):
    df = M.performance_by(tiny, ["state"]).set_index("state")
    assert df.loc["FL", "loss_ratio"] == pytest.approx(400 / 300)
    assert df.loc["TX", "loss_ratio"] == pytest.approx(50 / 300)
    assert df.loc["FL", "claim_count"] == 2
    assert df.loc["TX", "claim_severity"] == pytest.approx(50.0)
    assert df.loc["FL", "claim_frequency"] == pytest.approx(2 / 0.40)


def test_policy_without_claims_keeps_premium(tiny):
    df = M.performance_by(tiny, ["risk_segment"]).set_index("risk_segment")
    assert df.loc["Preferred", "earned_premium"] == pytest.approx(100.0)
    assert df.loc["Preferred", "incurred_loss"] == 0
    assert df.loc["Preferred", "loss_ratio"] == 0
    assert math.isnan(df.loc["Preferred", "claim_severity"])   # 0 / 0 claims -> NaN, not error


def test_reporting_period_alignment(tiny):
    s = M.portfolio_summary(tiny, *JAN)
    assert s["earned_premium"] == pytest.approx(350.0)
    assert s["incurred_loss"] == pytest.approx(300.0)
    assert s["claim_count"] == 1
    assert s["loss_ratio"] == pytest.approx(300 / 350)


def test_multiple_exposure_months_no_fanout(tiny):
    """Correct method aggregates separately; a naive claims x exposure join double counts."""
    correct = M.performance_by(tiny, ["state"]).set_index("state").loc["FL", "incurred_loss"]
    naive = tiny["claims"].merge(tiny["monthly_exposure"], on="policy_id").merge(
        tiny["policies"][["policy_id", "state"]], on="policy_id")
    naive_fl = naive.loc[naive.state == "FL", "incurred_loss"].sum()
    assert correct == pytest.approx(400.0)
    assert naive_fl == pytest.approx(800.0)    # each P1 claim repeated for 2 exposure months


def test_claims_with_multiple_transactions_not_double_counted(tiny):
    naive = tiny["claims"].merge(tiny["claim_transactions"], on="claim_id")["incurred_loss"].sum()
    assert naive == pytest.approx(900.0)       # 2 transactions per claim -> doubled
    assert M.portfolio_summary(tiny, *WINDOW)["incurred_loss"] == pytest.approx(450.0)


def test_retention_excludes_cancelled_and_pending(tiny):
    s = M.portfolio_summary(tiny, *WINDOW)
    assert s["terms_up_for_renewal"] == 2
    assert s["renewed_terms"] == 1
    assert s["retention_rate"] == pytest.approx(0.5)


def test_company_non_renewal_in_overall_but_not_voluntary_retention(tiny):
    # Turn the Pending term into a company non-renewal: decisions = Renewed, Customer NR, Company NR.
    pt = tiny["policy_terms"].copy()
    pt.loc[pt["renewal_outcome"] == "Pending", "renewal_outcome"] = "Company Non-Renewed"
    s = M.portfolio_summary({**tiny, "policy_terms": pt}, *WINDOW)
    assert s["terms_up_for_renewal"] == 3                         # overall denominator includes company non-renewals
    assert s["retention_rate"] == pytest.approx(1 / 3)
    assert s["voluntary_retention_rate"] == pytest.approx(1 / 2)  # customer decisions only
    assert s["company_non_renewed_terms"] == 1


def test_conversion(tiny):
    s = M.portfolio_summary(tiny, *WINDOW)
    assert s["quote_to_bind_rate"] == pytest.approx(0.25)
    by_state = M.conversion_by(tiny, ["state"]).set_index("state")["quote_to_bind_rate"]
    assert by_state["FL"] == pytest.approx(0.5)
    assert by_state["TX"] == 0


def test_expired_policy_still_counts_historic_premium(tiny):
    # P2 expired 2024-03-01 but earned premium in Jan/Feb must be included
    pol = M.characteristic_performance(tiny, "construction_type").set_index("construction_type")
    assert pol.loc["Masonry", "earned_premium"] == pytest.approx(100.0)


@pytest.mark.parametrize("num,den", [(5, 0), (0, 0), (5, None), (5, float("nan"))])
def test_safe_divide_zero_and_missing_denominators(num, den):
    assert math.isnan(M.safe_divide(num, den))


def test_safe_divide_series():
    out = M.safe_divide(pd.Series([1.0, 2.0, 3.0]), pd.Series([2.0, 0.0, None]))
    assert out.iloc[0] == 0.5 and math.isnan(out.iloc[1]) and math.isnan(out.iloc[2])


def test_period_with_no_activity_returns_nan_not_error(tiny):
    s = M.portfolio_summary(tiny, date(2025, 6, 1), date(2025, 6, 30))
    assert s["earned_premium"] == 0
    assert math.isnan(s["loss_ratio"])


@requires_full_data
def test_full_data_state_totals_reconcile_to_portfolio():
    t = M.load_clean()
    s = M.portfolio_summary(t)
    st = M.performance_by(t, ["state"])
    assert st["earned_premium"].sum() == pytest.approx(s["earned_premium"], rel=1e-9)
    assert st["incurred_loss"].sum() == pytest.approx(s["incurred_loss"], rel=1e-9)
    assert st["claim_count"].sum() == s["claim_count"]
    seg = M.performance_by(t, ["state", "risk_segment"])
    assert seg["incurred_loss"].sum() == pytest.approx(s["incurred_loss"], rel=1e-9)


@requires_full_data
def test_full_data_ratio_of_sums_not_average_of_ratios():
    t = M.load_clean()
    st = M.performance_by(t, ["state"])
    portfolio = M.portfolio_summary(t)["loss_ratio"]
    assert st["loss_ratio"].mean() != pytest.approx(portfolio, rel=1e-3)   # averaging state LRs is wrong
    assert (st["incurred_loss"].sum() / st["earned_premium"].sum()) == pytest.approx(portfolio)
