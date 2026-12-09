"""Simplified pricing scenario simulator (educational; NOT an actuarial rate indication).

Base experience: calendar/accident year 2025 by default (most recent full year), optionally by state.

Mechanics for a scenario with premium rate change r, frequency change f, severity change s,
retention change dR (percentage points), conversion change dC (percentage points), and optional
price elasticities (default 0 = static, "holding all other assumptions constant"):

    retention'   = retention  + dR + retention_elasticity  * r
    conversion'  = conversion + dC + conversion_elasticity * r
    volume_factor = renewal_share * retention'/retention + new_business_share * conversion'/conversion
    earned_premium'  = EP * (1 + r) * volume_factor
    incurred_loss'   = IL * (1 + f) * (1 + s) * volume_factor
    loss_ratio'      = incurred_loss' / earned_premium'
    policies'        = policies_in_force * volume_factor

renewal_share / new_business_share are the base-year written-premium mix. "Loss margin before
expenses" = earned premium - incurred loss; it is NOT underwriting profit (expenses, LAE,
reinsurance, catastrophe load, investment income and taxes are excluded).

Excluded/simplified: operating expenses, loss adjustment expense, reinsurance cost, catastrophe
modeling, IBNR development, trend, regulatory approval constraints, adverse selection, mix shift,
and (unless elasticities are set) customer price response.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date

import pandas as pd

from src import calculate_metrics as M

STANDARD_RATE_CHANGES = {"5% decrease": -0.05, "Current": 0.0, "5% increase": 0.05,
                         "10% increase": 0.10, "15% increase": 0.15}
# Illustrative elasticities (assumptions, not estimated): a 10% price increase lowers retention by
# 1.5 points and lowers the conversion rate by 15% of its level.
ILLUSTRATIVE_RETENTION_ELASTICITY = -0.15   # points of retention per 1.00 of rate change
ILLUSTRATIVE_CONVERSION_ELASTICITY = -1.5   # relative change in conversion per 1.00 of rate change


@dataclass(frozen=True)
class Scenario:
    name: str
    premium_rate_change: float = 0.0
    frequency_change: float = 0.0
    severity_change: float = 0.0
    retention_change_pts: float = 0.0
    conversion_change_pts: float = 0.0
    retention_elasticity: float = 0.0       # change in retention (points) per 1.00 rate change
    conversion_elasticity: float = 0.0      # relative change in conversion per 1.00 rate change

    def validate(self) -> None:
        bounds = {"premium_rate_change": (-0.5, 1.0), "frequency_change": (-0.9, 2.0), "severity_change": (-0.9, 2.0),
                  "retention_change_pts": (-0.5, 0.5), "conversion_change_pts": (-0.5, 0.5),
                  "retention_elasticity": (-2.0, 0.0), "conversion_elasticity": (-10.0, 0.0)}
        for k, (lo, hi) in bounds.items():
            v = getattr(self, k)
            if not lo <= v <= hi:
                raise ValueError(f"{k}={v} outside allowed range [{lo}, {hi}]")


@dataclass(frozen=True)
class Baseline:
    earned_premium: float
    incurred_loss: float
    earned_exposure: float
    claim_count: float
    policies_in_force: int
    retention_rate: float
    conversion_rate: float
    renewal_share: float

    @property
    def loss_ratio(self) -> float:
        return M.safe_divide(self.incurred_loss, self.earned_premium)


def baseline(t: dict[str, pd.DataFrame], state: str | None = None, year: int = 2025) -> Baseline:
    start, end = date(year, 1, 1), date(year, 12, 31)
    if state:
        pol_ids = set(t["policies"].loc[t["policies"]["state"] == state, "policy_id"])
        if not pol_ids:
            raise ValueError(f"unknown state {state!r}")
        t = {**t,
             "monthly_exposure": t["monthly_exposure"][t["monthly_exposure"]["policy_id"].isin(pol_ids)],
             "claims": t["claims"][t["claims"]["policy_id"].isin(pol_ids)],
             "policy_terms": t["policy_terms"][t["policy_terms"]["policy_id"].isin(pol_ids)],
             "quotes": t["quotes"][t["quotes"]["state"] == state],
             "policies": t["policies"][t["policies"]["state"] == state]}
    s = M.portfolio_summary(t, start, end)
    pt = t["policy_terms"]
    wp = pt[(pt["term_effective_date"] >= pd.Timestamp(start)) & (pt["term_effective_date"] <= pd.Timestamp(end))]
    renewal_wp = wp.loc[wp["term_number"] > 1, "written_premium"].sum()
    nb_ids = set(t["policies"].loc[t["policies"]["new_business_in_window"], "policy_id"])
    nb_wp = wp.loc[(wp["term_number"] == 1) & wp["policy_id"].isin(nb_ids), "written_premium"].sum()
    other_wp = wp["written_premium"].sum() - renewal_wp - nb_wp   # first terms of pre-window book: treat as renewal
    return Baseline(
        earned_premium=s["earned_premium"], incurred_loss=s["incurred_loss"], earned_exposure=s["earned_exposure"],
        claim_count=s["claim_count"], policies_in_force=s["active_policies_at_period_end"],
        retention_rate=s["retention_rate"], conversion_rate=s["quote_to_bind_rate"],
        renewal_share=M.safe_divide(renewal_wp + other_wp, wp["written_premium"].sum()),
    )


def run_scenario(base: Baseline, sc: Scenario) -> dict:
    sc.validate()
    r = sc.premium_rate_change
    ret_new = min(max(base.retention_rate + sc.retention_change_pts + sc.retention_elasticity * r, 0.0), 1.0)
    conv_new = min(max(base.conversion_rate * (1 + sc.conversion_elasticity * r) + sc.conversion_change_pts, 0.0), 1.0)
    vol = (base.renewal_share * M.safe_divide(ret_new, base.retention_rate)
           + (1 - base.renewal_share) * M.safe_divide(conv_new, base.conversion_rate))
    ep = base.earned_premium * (1 + r) * vol
    il = base.incurred_loss * (1 + sc.frequency_change) * (1 + sc.severity_change) * vol
    return {
        **asdict(sc),
        "base_earned_premium": base.earned_premium,
        "base_incurred_loss": base.incurred_loss,
        "base_loss_ratio": base.loss_ratio,
        "modeled_retention_rate": ret_new,
        "modeled_conversion_rate": conv_new,
        "volume_factor": vol,
        "modeled_policies_in_force": base.policies_in_force * vol,
        "modeled_earned_premium": ep,
        "modeled_incurred_loss": il,
        "modeled_loss_ratio": M.safe_divide(il, ep),
        "loss_ratio_change_pts": M.safe_divide(il, ep) - base.loss_ratio,
        "premium_change_vs_base": M.safe_divide(ep, base.earned_premium) - 1,
        "loss_margin_before_expenses": ep - il,
    }


def standard_scenarios(base: Baseline, with_elasticity: bool = False) -> pd.DataFrame:
    rows = []
    for name, r in STANDARD_RATE_CHANGES.items():
        sc = Scenario(name=name, premium_rate_change=r,
                      retention_elasticity=ILLUSTRATIVE_RETENTION_ELASTICITY if with_elasticity else 0.0,
                      conversion_elasticity=ILLUSTRATIVE_CONVERSION_ELASTICITY if with_elasticity else 0.0)
        rows.append(run_scenario(base, sc))
    return pd.DataFrame(rows)


def main() -> None:
    t = M.load_clean()
    t["customers"] = pd.read_parquet(M.C.CLEAN_DIR / "customers.parquet")
    M.C.RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    base = baseline(t)
    out = pd.concat([standard_scenarios(base).assign(variant="static (no elasticity)"),
                     standard_scenarios(base, True).assign(variant="illustrative elasticity")])
    out.to_csv(M.C.RESULTS_DIR / "pricing_scenarios_portfolio_2025.csv", index=False, float_format="%.6f")
    by_state = []
    for st in sorted(t["policies"]["state"].unique()):
        by_state.append(standard_scenarios(baseline(t, st)).assign(state=st))
    pd.concat(by_state).to_csv(M.C.RESULTS_DIR / "pricing_scenarios_by_state_2025.csv", index=False, float_format="%.6f")
    print(out[["variant", "name", "modeled_loss_ratio", "volume_factor", "modeled_earned_premium", "loss_margin_before_expenses"]].to_string())


if __name__ == "__main__":
    main()
