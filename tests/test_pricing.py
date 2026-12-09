"""Pricing scenario simulator: closed-form expectations."""
from __future__ import annotations

import pytest

from src import pricing_scenarios as P

BASE = P.Baseline(earned_premium=1000.0, incurred_loss=700.0, earned_exposure=10.0, claim_count=5,
                  policies_in_force=100, retention_rate=0.8, conversion_rate=0.2, renewal_share=0.75)


def test_current_scenario_is_identity():
    r = P.run_scenario(BASE, P.Scenario("Current"))
    assert r["modeled_loss_ratio"] == pytest.approx(0.70)
    assert r["volume_factor"] == pytest.approx(1.0)
    assert r["modeled_earned_premium"] == pytest.approx(1000.0)


@pytest.mark.parametrize("rate", [-0.05, 0.05, 0.10, 0.15])
def test_static_rate_change_scales_loss_ratio(rate):
    r = P.run_scenario(BASE, P.Scenario("x", premium_rate_change=rate))
    assert r["modeled_loss_ratio"] == pytest.approx(0.70 / (1 + rate))
    assert r["premium_change_vs_base"] == pytest.approx(rate)


def test_five_percent_increase_example():
    r = P.run_scenario(BASE, P.Scenario("+5%", premium_rate_change=0.05))
    assert r["modeled_loss_ratio"] == pytest.approx(0.666667, abs=1e-6)
    assert r["loss_ratio_change_pts"] == pytest.approx(0.666667 - 0.70, abs=1e-6)


def test_frequency_and_severity_shocks_multiply():
    r = P.run_scenario(BASE, P.Scenario("shock", frequency_change=0.10, severity_change=0.05))
    assert r["modeled_incurred_loss"] == pytest.approx(700 * 1.10 * 1.05)
    assert r["modeled_loss_ratio"] == pytest.approx(0.70 * 1.10 * 1.05)


def test_retention_and_conversion_changes_drive_volume():
    r = P.run_scenario(BASE, P.Scenario("vol", retention_change_pts=-0.08, conversion_change_pts=0.02))
    expected_vol = 0.75 * (0.72 / 0.8) + 0.25 * (0.22 / 0.2)
    assert r["volume_factor"] == pytest.approx(expected_vol)
    assert r["modeled_policies_in_force"] == pytest.approx(100 * expected_vol)
    assert r["modeled_loss_ratio"] == pytest.approx(0.70)   # volume alone does not change LR in this model


def test_elasticity_reduces_volume_for_increase():
    r = P.run_scenario(BASE, P.Scenario("e", premium_rate_change=0.10, retention_elasticity=-0.15, conversion_elasticity=-1.5))
    ret = 0.8 - 0.015
    conv = 0.2 * (1 - 0.15)
    assert r["volume_factor"] == pytest.approx(0.75 * ret / 0.8 + 0.25 * conv / 0.2)
    assert r["volume_factor"] < 1


def test_loss_margin_is_not_called_profit():
    r = P.run_scenario(BASE, P.Scenario("Current"))
    assert "loss_margin_before_expenses" in r and not any("profit" in k for k in r)
    assert r["loss_margin_before_expenses"] == pytest.approx(300.0)


@pytest.mark.parametrize("kwargs", [{"premium_rate_change": 2.0}, {"frequency_change": -1.0},
                                    {"retention_change_pts": 0.9}, {"conversion_elasticity": 1.0}])
def test_invalid_inputs_rejected(kwargs):
    with pytest.raises(ValueError):
        P.run_scenario(BASE, P.Scenario("bad", **kwargs))


def test_zero_conversion_base_does_not_crash():
    base = P.Baseline(1000.0, 700.0, 10.0, 5, 100, 0.8, 0.0, 0.75)
    r = P.run_scenario(base, P.Scenario("x", premium_rate_change=0.05))
    assert r["modeled_loss_ratio"] != r["modeled_loss_ratio"] or r["volume_factor"] != r["volume_factor"]  # NaN propagates, no exception


def test_baseline_from_tiny_data(tiny):
    b = P.baseline(tiny, year=2024)
    assert b.earned_premium == pytest.approx(600.0)
    assert b.loss_ratio == pytest.approx(0.75)
    with pytest.raises(ValueError):
        P.baseline(tiny, state="ZZ", year=2024)
