"""Data-quality and referential-integrity checks, including deliberately broken inputs."""
from __future__ import annotations

import json

import pandas as pd
import pytest

from src import clean_data as CD
from src import config as C
from tests.conftest import requires_full_data


def _status(results, check_prefix, table=None):
    hits = [r for r in results if r.check.startswith(check_prefix) and (table is None or r.table == table)]
    assert hits, f"no check named {check_prefix}"
    return hits


def test_clean_fixture_passes_all_checks(tiny):
    results = CD.run_checks(tiny)
    fails = [r for r in results if r.status == "FAIL"]
    assert not fails, [(r.table, r.check, r.failed_rows) for r in fails]


def test_duplicate_primary_key_detected(tiny):
    tiny["claims"] = pd.concat([tiny["claims"], tiny["claims"].iloc[[0]]], ignore_index=True)
    r = _status(CD.run_checks(tiny), "primary_key_unique", "claims")[0]
    assert r.failed_rows == 1 and r.status == "FAIL"


def test_composite_key_duplicate_exposure_month_detected(tiny):
    dup = tiny["monthly_exposure"].iloc[[0]].assign(earned_premium=1.0)   # same policy+month, different values
    tiny["monthly_exposure"] = pd.concat([tiny["monthly_exposure"], dup], ignore_index=True)
    r = _status(CD.run_checks(tiny), "primary_key_unique", "monthly_exposure")[0]
    assert r.status == "FAIL"


def test_invalid_foreign_key_detected(tiny):
    tiny["claims"].loc[0, "policy_id"] = "P999"
    r = [x for x in CD.run_checks(tiny) if x.check == "foreign_key:policy_id->policies.policy_id" and x.table == "claims"][0]
    assert r.failed_rows == 1 and r.status == "FAIL"


def test_negative_financial_value_detected(tiny):
    tiny["monthly_exposure"].loc[0, "earned_premium"] = -5.0
    r = _status(CD.run_checks(tiny), "non_negative:earned_premium")[0]
    assert r.status == "FAIL"


def test_incurred_not_equal_paid_plus_reserve_detected(tiny):
    tiny["claims"].loc[1, "incurred_loss"] = 999.0
    r = _status(CD.run_checks(tiny), "incurred_equals_paid_plus_reserve")[0]
    assert r.failed_rows == 1


def test_claim_outside_term_detected(tiny):
    tiny["claims"].loc[3, "claim_date"] = pd.Timestamp("2024-03-01")   # after P3's cancel date 2024-02-15
    r = _status(CD.run_checks(tiny), "claim_date_within_term_coverage")[0]
    assert r.failed_rows == 1


def test_inconsistent_reporting_period_detected(tiny):
    tiny["monthly_exposure"].loc[0, "reporting_month"] = pd.Timestamp("2024-01-15")   # not month start
    tiny["monthly_exposure"].loc[1, "reporting_month"] = pd.Timestamp("2026-02-01")   # outside window
    results = CD.run_checks(tiny)
    assert _status(results, "exposure_month_is_first_of_month")[0].failed_rows == 1
    assert _status(results, "exposure_month_in_reporting_window")[0].failed_rows == 1


def test_bound_quote_without_policy_detected(tiny):
    tiny["quotes"].loc[1, "conversion_status"] = "Bound"
    assert _status(CD.run_checks(tiny), "bound_quote_has_policy")[0].failed_rows == 1


def test_reserve_reconciliation_to_transactions(tiny):
    tiny["claim_transactions"].loc[0, "reserve_change"] = 250.0
    assert _status(CD.run_checks(tiny), "claim_reserve_reconciles_to_transactions")[0].failed_rows == 1


def test_cleaning_removes_duplicates_and_standardizes(tiny):
    raw = {k: v.copy() for k, v in tiny.items()}
    raw["quotes"] = pd.concat([raw["quotes"], raw["quotes"].iloc[[0, 1]]], ignore_index=True)
    raw["quotes"].loc[2, "state"] = "tx"
    raw["quotes"].loc[3, "construction_type"] = None
    raw["claims"].loc[0, "claim_type"] = "  WATER DAMAGE "
    prof = CD.profile(raw)
    assert [r for r in prof if r.table == "quotes" and r.check == "exact_duplicate_rows"][0].failed_rows == 2
    cleaned = CD.clean(raw)
    assert len(cleaned["quotes"]) == 4
    assert set(cleaned["quotes"]["state"]) == {"FL", "TX"}
    assert (cleaned["quotes"]["construction_type"] == "Unknown").sum() == 1
    assert cleaned["claims"].loc[0, "claim_type"] == "Water Damage"


def test_unmappable_claim_type_raises(tiny):
    tiny["claims"].loc[0, "claim_type"] = "Meteor Strike"
    with pytest.raises(ValueError):
        CD.clean(tiny)


def test_missing_values_identified_not_imputed(tiny):
    tiny["policies"]["property_age"] = tiny["policies"]["property_age"].astype("Float64")
    tiny["policies"].loc[0, "property_age"] = None
    cleaned = CD.clean(tiny)
    assert cleaned["policies"]["property_age"].isna().sum() == 1
    assert _status(CD.run_checks(cleaned), "null_property_age")[0].failed_rows == 1


@requires_full_data
def test_full_data_quality_report_has_no_failures():
    rep = pd.read_csv(C.REPORTS_DIR / "data_quality_report.csv")
    clean = rep[rep.stage == "clean_validation"]
    assert len(clean) >= 40
    assert (clean.status == "FAIL").sum() == 0


@requires_full_data
def test_full_data_injected_issues_were_all_detected():
    """Detection counts (from profiling, which never reads the manifest) equal the injected counts."""
    manifest = json.loads((C.RAW_DIR / "_dq_injection_manifest.json").read_text())
    rep = pd.read_csv(C.REPORTS_DIR / "data_quality_report.csv").query("stage == 'raw_profile'")
    get = lambda t, c: int(rep[(rep.table == t) & (rep.check == c)].failed_rows.sum())  # noqa: E731
    assert get("quotes", "exact_duplicate_rows") == manifest["quotes"]["exact_duplicate_rows"]
    assert get("monthly_exposure", "exact_duplicate_rows") == manifest["monthly_exposure"]["exact_duplicate_rows"]
    assert get("quotes", "nonstandard_state_code") == manifest["quotes"]["lowercase_state_codes"]
    assert get("claims", "nonstandard_claim_type") == manifest["claims"]["nonstandard_claim_type_labels"]
    assert get("policies", "null_values:property_age") == manifest["policies"]["null_property_age"]
    # missing construction type: counted after de-duplication (some injected duplicates copied null rows)
    clean = pd.read_csv(C.REPORTS_DIR / "data_quality_report.csv").query("stage == 'clean_validation'")
    assert int(clean[(clean.table == "quotes") & (clean.check == "unknown_construction_type")].failed_rows.sum()) == \
        manifest["quotes"]["null_construction_type"]


@requires_full_data
def test_full_data_volumes_match_design_targets():
    t = {n: pd.read_parquet(C.CLEAN_DIR / f"{n}.parquet") for n in ("policies", "quotes", "claims", "monthly_exposure")}
    assert 22_000 <= len(t["policies"]) <= 28_000
    assert len(t["quotes"]) == 100_000
    assert 4_000 <= len(t["claims"]) <= 6_000
    assert 280_000 <= len(t["monthly_exposure"]) <= 360_000
    assert t["policies"]["state"].nunique() == 10
    assert t["monthly_exposure"]["reporting_month"].nunique() == 24
