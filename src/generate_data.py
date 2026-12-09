"""Generate a reproducible, fully synthetic homeowners insurance dataset.

Run:  python -m src.generate_data

Outputs (data/raw/, CSV): states, geo_zones, customers, policies, policy_terms, quotes,
monthly_exposure, cat_events, claims, claim_transactions, plus a data-quality
injection manifest.

Design (see docs/methodology.md for the full list of assumptions):
* Risk is generated from property characteristics, geography and random catastrophe
  events. Premiums come from an *imperfect* pricing function (some risk drivers are
  only partially rated, territorial factors are capped, a premium cap and a minimum
  premium apply). Loss ratios are therefore an emergent result, not an input.
* Policies renew (or not) based on rate change, tenure, payment plan and claims.
* Claims develop to the evaluation date: recent accidents may be unreported (IBNR)
  or open with case reserves.
* A small, documented set of data-quality defects is injected into the raw layer so
  that the cleaning step has realistic work to do.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.stats import norm

from src import config as C

log = logging.getLogger(__name__)

# --------------------------------------------------------------------------------------
# Model assumptions (generator inputs, NOT findings)
# --------------------------------------------------------------------------------------
FREQ_SCALE = 1.25                 # global frequency calibration toward ~5,000 claims
TARGET_PRICED_LOSS_RATIO = 0.60   # permissible loss ratio used by the synthetic pricing
POLICY_FEE = 75.0
MIN_PREMIUM = 650.0
MAX_RATE_PER_COVERAGE = 0.030     # premium cap: 3.0% of dwelling coverage
TRUE_SEVERITY_TREND = 0.07        # annual loss-cost inflation actually experienced
CANCEL_HAZARD = 0.04              # annual probability of mid-term cancellation
TARGET_CONVERSION = 0.19
ZONES_PER_STATE = 12

# median ground-up severity (2024 dollars), lognormal sigma, coverage elasticity, report-lag mean days,
# median days to close
SEVERITY = {
    "Wind/Hail":       (9_000, 0.90, 0.5, 10, 60),
    "Hurricane":       (18_000, 1.00, 0.7, 14, 120),
    "Water Damage":    (8_000, 0.85, 0.3, 8, 45),
    "Fire/Lightning":  (22_000, 1.20, 0.8, 4, 150),
    "Theft/Vandalism": (3_500, 0.80, 0.0, 5, 30),
    "Liability":       (12_000, 1.10, 0.0, 45, 240),
    "Freeze":          (7_000, 0.80, 0.3, 10, 50),
    "Other":           (4_000, 0.80, 0.3, 10, 40),
}
# monthly seasonality multipliers (Jan..Dec) for non-catastrophe perils
SEASON_WIND = np.array([0.6, 0.7, 1.2, 1.6, 1.7, 1.4, 1.0, 0.9, 0.9, 0.8, 0.6, 0.6])
SEASON_WATER = np.array([1.25, 1.2, 1.0, 0.9, 0.9, 0.9, 0.9, 0.9, 0.9, 1.0, 1.05, 1.25])
CONSTR_FIRE = {"Frame": 1.30, "Masonry": 0.85, "Masonry Veneer": 1.00, "Superior": 0.60}
CONSTR_WIND = {"Frame": 1.30, "Masonry": 0.80, "Masonry Veneer": 1.00, "Superior": 0.55}
# catastrophe event processes: events/yr per unit exposure, mean intensity, sigma, season (month list)
CAT_PROCESS = {
    "Hurricane": (1.20, 0.040, 0.9, [6, 8, 9, 9, 10, 10, 11], "hurricane_exposure"),  # incl. tropical storms
    "Wind/Hail": (3.00, 0.016, 0.7, [3, 4, 4, 5, 5, 6], "hail_exposure"),
    "Freeze":    (0.60, 0.018, 0.6, [1, 2], "freeze_exposure"),
}

EVAL = pd.Timestamp(C.EVALUATION_DATE)
WSTART = pd.Timestamp(C.WINDOW_START)
EVAL_EXCL = EVAL + pd.Timedelta(days=1)


def _years_since_2024(ts: pd.Series | pd.Timestamp) -> pd.Series | float:
    return (ts - WSTART) / pd.Timedelta(days=365.25)


def _logit_inv(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-x))


# --------------------------------------------------------------------------------------
# Reference tables
# --------------------------------------------------------------------------------------
def build_states() -> pd.DataFrame:
    regions = {"FL": "Southeast", "GA": "Southeast", "SC": "Southeast", "NC": "Southeast",
               "AL": "Gulf South", "MS": "Gulf South", "LA": "Gulf South",
               "TX": "South Central", "TN": "South Central", "AZ": "Southwest"}
    return pd.DataFrame({
        "state_code": [s.code for s in C.STATES],
        "state_name": [s.name for s in C.STATES],
        "region": [regions[s.code] for s in C.STATES],
        "coastal_state": [s.hurricane_exposure > 0 for s in C.STATES],
    })


def build_geo_zones(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    for s in C.STATES:
        n_coastal = int(round(4 * s.hurricane_exposure))
        for z in range(1, ZONES_PER_STATE + 1):
            coastal = z <= n_coastal
            if coastal:
                score = 55 + 40 * s.hurricane_exposure * rng.beta(4, 2)
            else:
                score = 12 + 35 * rng.beta(2, 3) + 25 * s.hail_exposure * rng.beta(2, 2)
            rows.append({
                "geo_zone_id": f"{s.code}-Z{z:02d}",
                "state_code": s.code,
                "coastal_zone": coastal,
                "geographic_risk_score": int(np.clip(round(score), 1, 99)),
                "zone_weight": float(rng.uniform(0.5, 1.5)),
            })
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------------------
# Property / customer characteristics
# --------------------------------------------------------------------------------------
def draw_properties(rng: np.random.Generator, states: np.ndarray, zones: pd.DataFrame) -> pd.DataFrame:
    """Draw property and customer characteristics for an array of state codes."""
    n = len(states)
    df = pd.DataFrame({"state": states})
    zone_ids = np.empty(n, dtype=object)
    for code in C.STATE_CODES:
        mask = states == code
        z = zones[zones.state_code == code]
        w = z.zone_weight.to_numpy() / z.zone_weight.sum()
        zone_ids[mask] = rng.choice(z.geo_zone_id.to_numpy(), size=mask.sum(), p=w)
    df["geo_zone_id"] = zone_ids
    df = df.merge(zones[["geo_zone_id", "geographic_risk_score"]], on="geo_zone_id", how="left")

    newer = np.isin(states, ["AZ", "TX", "FL"])
    age = np.where(newer, rng.gamma(2.0, 10.0, n), rng.gamma(2.3, 13.0, n))
    df["property_age"] = np.clip(np.round(age), 0, 100).astype(int)
    df["year_built"] = C.EVALUATION_DATE.year - df["property_age"]
    roof = np.minimum(df["property_age"].to_numpy(), np.round(rng.gamma(2.0, 6.5, n)))
    df["roof_age"] = np.clip(roof, 0, 40).astype(int)

    constr_p = {
        "FL": [0.20, 0.55, 0.15, 0.10], "LA": [0.55, 0.15, 0.25, 0.05], "TX": [0.45, 0.15, 0.35, 0.05],
        "AZ": [0.30, 0.50, 0.15, 0.05],
    }
    default_p = [0.55, 0.15, 0.25, 0.05]
    constr = np.empty(n, dtype=object)
    for code in C.STATE_CODES:
        mask = states == code
        constr[mask] = rng.choice(C.CONSTRUCTION_TYPES, size=mask.sum(), p=constr_p.get(code, default_p))
    df["construction_type"] = constr

    med = np.array([C.STATE_BY_CODE[s].median_home_value for s in states])
    value = np.clip(med * np.exp(rng.normal(0, 0.45, n)), 80_000, 2_500_000)
    df["property_value"] = (np.round(value / 1000) * 1000).astype(int)
    cov = df["property_value"] * rng.uniform(0.85, 1.15, n)
    df["coverage_amount"] = (np.round(cov / 1000) * 1000).astype(int)
    df["deductible"] = rng.choice(C.DEDUCTIBLES, size=n, p=[0.08, 0.45, 0.35, 0.12])
    df["square_feet"] = np.clip(np.round(df["property_value"] / rng.uniform(140, 260, n) / 10) * 10, 700, 9000).astype(int)

    df["customer_age_band"] = rng.choice(["18-34", "35-49", "50-64", "65+"], size=n, p=[0.18, 0.32, 0.30, 0.20])
    df["payment_plan"] = rng.choice(["Escrow", "Annual Pay", "Monthly Installments"], size=n, p=[0.50, 0.25, 0.25])
    df["acquisition_channel"] = rng.choice(["Direct Online", "Agent", "Partner Referral"], size=n, p=[0.55, 0.30, 0.15])
    df["prior_insurance"] = rng.random(n) < 0.9
    return df


# --------------------------------------------------------------------------------------
# Risk and pricing
# --------------------------------------------------------------------------------------
def _state_attr(df: pd.DataFrame, attr: str) -> np.ndarray:
    return df["state"].map({s.code: getattr(s, attr) for s in C.STATES}).to_numpy(dtype=float)


def risk_factors(df: pd.DataFrame, priced: bool = False) -> dict[str, np.ndarray]:
    """Annual expected claim rates by peril (before FREQ_SCALE) and cat susceptibilities.

    priced=True returns the *rating plan's view* of risk: roof age is only partially
    rated and the territorial (geographic) factor is capped. This is the deliberate
    source of pricing imperfection.
    """
    age_f = np.clip(1 + 0.012 * (df["property_age"].to_numpy() - 20), 0.7, 2.0)
    roof_f = np.clip(1 + 0.045 * (df["roof_age"].to_numpy() - 10), 0.6, 2.2)
    geo = df["geographic_risk_score"].to_numpy() / 50.0
    if priced:
        roof_f = roof_f ** 0.4
        geo = np.minimum(geo, 1.5)
    cf = df["construction_type"].map(CONSTR_FIRE).to_numpy(dtype=float)
    cw = df["construction_type"].map(CONSTR_WIND).to_numpy(dtype=float)
    hail = _state_attr(df, "hail_exposure")
    high_value = (df["property_value"].to_numpy() > 500_000).astype(float)
    return {
        # non-catastrophe annual frequencies
        "Water Damage": 0.040 * age_f,
        "Fire/Lightning": 0.007 * cf,
        "Theft/Vandalism": 0.012 * (1 + 0.3 * high_value),
        "Liability": 0.005 * np.ones(len(df)),
        "Other": 0.012 * np.ones(len(df)),
        "Wind/Hail": (0.008 + 0.022 * hail) * roof_f * geo ** 0.3,
        # catastrophe susceptibilities (multiplied by event intensity)
        "sus_Hurricane": geo ** 1.6 * cw * roof_f ** 0.5,
        "sus_Wind/Hail": roof_f * geo ** 0.4 * cw ** 0.5,
        "sus_Freeze": age_f,
    }


def _lognormal_params(df: pd.DataFrame, claim_type: str) -> tuple[np.ndarray, float]:
    median, sigma, elasticity, _, _ = SEVERITY[claim_type]
    cov_rel = df["coverage_amount"].to_numpy() / 300_000
    mu = np.log(median * cov_rel ** elasticity)
    return mu, sigma


def _applicable_deductible(df: pd.DataFrame, claim_type: str) -> np.ndarray:
    ded = df["deductible"].to_numpy(dtype=float)
    if claim_type == "Liability":
        return np.zeros(len(df))
    if claim_type == "Hurricane":  # percentage hurricane deductible
        return np.maximum(ded, 0.02 * df["coverage_amount"].to_numpy())
    return ded


def expected_net_severity(df: pd.DataFrame, claim_type: str) -> np.ndarray:
    """E[max(X - d, 0)] for lognormal X (2024 cost level); coverage cap ignored."""
    mu, s = _lognormal_params(df, claim_type)
    d = _applicable_deductible(df, claim_type)
    mean = np.exp(mu + s ** 2 / 2)
    with np.errstate(divide="ignore"):
        lnd = np.where(d > 0, np.log(np.maximum(d, 1e-9)), -np.inf)
    out = mean * norm.cdf((mu + s ** 2 - lnd) / s) - d * norm.cdf((mu - lnd) / s)
    return np.where(d > 0, out, mean)


def expected_annual_loss(df: pd.DataFrame, priced: bool) -> np.ndarray:
    """Expected annual loss cost at 2024 cost level, true or as seen by the rating plan."""
    rf = risk_factors(df, priced=priced)
    total = np.zeros(len(df))
    for ct in ("Water Damage", "Fire/Lightning", "Theft/Vandalism", "Liability", "Other", "Wind/Hail"):
        total += FREQ_SCALE * rf[ct] * expected_net_severity(df, ct)
    for peril, (rate, mean_int, _, _, attr) in CAT_PROCESS.items():
        exposure = _state_attr(df, attr)
        p = np.minimum(0.6, FREQ_SCALE * mean_int * rf[f"sus_{peril}"])
        total += rate * exposure * p * expected_net_severity(df, peril)
    return total


def rate_index(df: pd.DataFrame, when: pd.Series) -> np.ndarray:
    """Filed rate level relative to 2024-01-01 for each record's state at date `when`."""
    rc = _state_attr(df, "annual_rate_change")
    t = _years_since_2024(pd.to_datetime(when)).to_numpy(dtype=float)
    return (1 + rc) ** t


def price(df: pd.DataFrame, when: pd.Series, rng: np.random.Generator) -> np.ndarray:
    """Synthetic rating plan: priced loss cost / permissible LR, adequacy, fee, floor and cap."""
    priced_loss = expected_annual_loss(df, priced=True) / _state_attr(df, "pricing_adequacy")
    prem = (priced_loss / TARGET_PRICED_LOSS_RATIO + POLICY_FEE) * rate_index(df, when)
    prem *= np.exp(rng.normal(0, 0.07, len(df)))
    prem = np.clip(prem, MIN_PREMIUM, MAX_RATE_PER_COVERAGE * df["coverage_amount"].to_numpy())
    return np.round(prem, 2)


def assign_risk_segment(df: pd.DataFrame) -> pd.Series:
    """Underwriting tier from the rating plan's loss cost per $1,000 of coverage vs state median."""
    lc = expected_annual_loss(df, priced=True) / (df["coverage_amount"].to_numpy() / 1000)
    rel = lc / pd.Series(lc).groupby(df["state"].to_numpy()).transform("median").to_numpy()
    return pd.Series(np.select([rel < 0.8, rel < 1.2, rel < 1.7], C.RISK_SEGMENTS[:3], C.RISK_SEGMENTS[3]),
                     index=df.index)


# --------------------------------------------------------------------------------------
# Catastrophe events
# --------------------------------------------------------------------------------------
def build_cat_events(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    for year in (2024, 2025):
        for s in C.STATES:
            for peril, (rate, mean_int, sigma, months, attr) in CAT_PROCESS.items():
                n = rng.poisson(rate * getattr(s, attr))
                for _ in range(n):
                    month = int(rng.choice(months))
                    day = int(rng.integers(1, 29))
                    intensity = mean_int * np.exp(rng.normal(-sigma ** 2 / 2, sigma))
                    rows.append({"state_code": s.code, "peril": peril,
                                 "event_date": pd.Timestamp(year, month, day), "intensity": intensity})
    ev = pd.DataFrame(rows).sort_values(["event_date", "state_code"]).reset_index(drop=True)
    code = {"Hurricane": "HU", "Wind/Hail": "SC", "Freeze": "FZ"}
    ev["cat_event_id"] = [f"CAT-{d.year}-{code[p]}-{i + 1:03d}" for i, (d, p) in enumerate(zip(ev.event_date, ev.peril))]
    ev["intensity"] = ev["intensity"].round(5)
    return ev[["cat_event_id", "state_code", "peril", "event_date", "intensity"]]


# --------------------------------------------------------------------------------------
# Term simulation
# --------------------------------------------------------------------------------------
@dataclass
class SimState:
    rng: np.random.Generator
    props: pd.DataFrame          # one row per policy (indexed by policy_id)
    events: pd.DataFrame
    term_seq: int = 0
    claim_seq: int = 0


def explode_months(terms: pd.DataFrame) -> pd.DataFrame:
    """Split each term into calendar-month exposure pieces inside the reporting window."""
    start = terms["term_effective_date"].where(terms["term_effective_date"] > WSTART, WSTART)
    end = terms["coverage_end_excl"].where(terms["coverage_end_excl"] < EVAL_EXCL, EVAL_EXCL)
    keep = start < end
    t, start, end = terms[keep], start[keep], end[keep]
    m0 = start.dt.year * 12 + start.dt.month - 1
    last = end - pd.Timedelta(days=1)
    m1 = last.dt.year * 12 + last.dt.month - 1
    n = (m1 - m0 + 1).to_numpy()
    idx = np.repeat(np.arange(len(t)), n)
    offs = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
    mi = m0.to_numpy()[idx] + offs
    month_start = pd.to_datetime({"year": mi // 12, "month": mi % 12 + 1, "day": 1})
    next_month = month_start + pd.offsets.MonthBegin(1)
    s = np.maximum(start.to_numpy()[idx], month_start.to_numpy())
    e = np.minimum(end.to_numpy()[idx], next_month.to_numpy())
    out = pd.DataFrame({
        "term_id": t["term_id"].to_numpy()[idx],
        "policy_id": t["policy_id"].to_numpy()[idx],
        "reporting_month": month_start.to_numpy(),
        "piece_start": s,
        "piece_end_excl": e,
    })
    out["days"] = (out["piece_end_excl"] - out["piece_start"]).dt.days
    term_days = (t["term_expiration_date"] - t["term_effective_date"]).dt.days.to_numpy()[idx]
    prem = t["term_premium"].to_numpy()[idx]
    out["earned_exposure"] = out["days"] / term_days
    out["earned_premium"] = prem * out["earned_exposure"]
    return out


def simulate_claims(sim: SimState, pieces: pd.DataFrame) -> pd.DataFrame:
    """Draw claim occurrences for exposure pieces (non-cat Poisson + cat event Bernoulli)."""
    rng = sim.rng
    p = sim.props.loc[pieces["policy_id"].to_numpy()].reset_index(drop=True)
    rf = risk_factors(p)
    month = pieces["reporting_month"].dt.month.to_numpy() - 1
    yrs = pieces["days"].to_numpy() / 365.25
    out = []
    for ct in ("Water Damage", "Fire/Lightning", "Theft/Vandalism", "Liability", "Other", "Wind/Hail"):
        season = SEASON_WIND[month] if ct == "Wind/Hail" else SEASON_WATER[month] if ct == "Water Damage" else 1.0
        lam = FREQ_SCALE * rf[ct] * season * yrs
        k = rng.poisson(lam)
        hit = np.repeat(np.arange(len(pieces)), k)
        if len(hit):
            offset = (rng.random(len(hit)) * pieces["days"].to_numpy()[hit]).astype(int)
            out.append(pd.DataFrame({
                "piece": hit, "claim_type": ct, "cat_event_id": None,
                "claim_date": pieces["piece_start"].to_numpy()[hit] + offset.astype("timedelta64[D]"),
            }))
    # catastrophe events: policy must be in force on the event date
    ev = sim.events
    pc = pieces.assign(piece=np.arange(len(pieces)), state=p["state"].to_numpy())
    joined = pc.merge(ev, left_on="state", right_on="state_code")
    joined = joined[(joined.event_date >= joined.piece_start) & (joined.event_date < joined.piece_end_excl)]
    if len(joined):
        sus = np.array([rf[f"sus_{peril}"][i] for peril, i in zip(joined.peril, joined.piece)])
        prob = np.minimum(0.6, FREQ_SCALE * joined["intensity"].to_numpy() * sus)
        hit = joined[rng.random(len(joined)) < prob]
        lag = rng.integers(0, 3, len(hit)).astype("timedelta64[D]")
        cd = np.minimum(hit["event_date"].to_numpy() + lag, hit["piece_end_excl"].to_numpy() - np.timedelta64(1, "D"))
        out.append(pd.DataFrame({"piece": hit["piece"].to_numpy(), "claim_type": hit["peril"].to_numpy(),
                                 "cat_event_id": hit["cat_event_id"].to_numpy(), "claim_date": cd}))
    if not out:
        return pd.DataFrame(columns=["policy_id", "term_id", "claim_type", "cat_event_id", "claim_date"])
    cl = pd.concat(out, ignore_index=True)
    cl["policy_id"] = pieces["policy_id"].to_numpy()[cl.piece]
    cl["term_id"] = pieces["term_id"].to_numpy()[cl.piece]
    return cl.drop(columns="piece")


def decide_renewals(sim: SimState, terms: pd.DataFrame, claims: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (terms with renewal_outcome, new renewal terms)."""
    rng = sim.rng
    terms = terms.copy()
    n_claims = claims.groupby("term_id").size()
    terms["claims_in_term"] = terms["term_id"].map(n_claims).fillna(0).astype(int)
    expiring = terms["cancel_date"].isna() & (terms["term_expiration_date"] <= EVAL)
    outcome = np.where(terms["cancel_date"].notna(), "Cancelled", "Pending").astype(object)  # object dtype: avoid <U9 truncation
    e = terms[expiring]
    p = sim.props.loc[e["policy_id"].to_numpy()].reset_index(drop=True)
    seg_high = (p["risk_segment"] == "High Risk").to_numpy()
    nc = e["claims_in_term"].to_numpy()
    company_nonrenew = rng.random(len(e)) < np.where(nc >= 2, 0.40, np.where((nc == 1) & seg_high, 0.15, 0.0))
    rc = (_state_attr(p, "annual_rate_change") + rng.normal(0, 0.03, len(e)) + 0.08 * (nc > 0))
    tenure = ((e["term_expiration_date"] - p["original_inception_date"].to_numpy()).dt.days / 365.25).to_numpy()
    logit = (2.0 + 0.08 * np.minimum(tenure, 10) - 8 * (rc - 0.04)
             + p["payment_plan"].map({"Escrow": 0.4, "Annual Pay": 0.0, "Monthly Installments": -0.3}).to_numpy(dtype=float)
             + p["customer_age_band"].map({"18-34": -0.4, "35-49": 0.0, "50-64": 0.15, "65+": 0.3}).to_numpy(dtype=float)
             - 0.6 * (nc > 0) + _state_attr(p, "retention_effect"))
    cust_renew = rng.random(len(e)) < _logit_inv(logit)
    res = np.where(company_nonrenew, "Company Non-Renewed", np.where(cust_renew, "Renewed", "Customer Non-Renewed"))
    outcome[expiring.to_numpy()] = res
    terms["renewal_outcome"] = outcome
    ren = e[res == "Renewed"]
    rc_r = rc[res == "Renewed"]
    new = pd.DataFrame({
        "policy_id": ren["policy_id"].to_numpy(),
        "term_number": ren["term_number"].to_numpy() + 1,
        "term_effective_date": ren["term_expiration_date"].to_numpy(),
        "term_premium": np.round(ren["term_premium"].to_numpy() * (1 + rc_r), 2),
        "rate_change_pct": np.round(rc_r, 4),
        "prior_term_id": ren["term_id"].to_numpy(),
    })
    return terms, new


def finalize_terms(sim: SimState, terms: pd.DataFrame) -> pd.DataFrame:
    rng = sim.rng
    terms = terms.reset_index(drop=True).copy()
    n = len(terms)
    terms["term_id"] = [f"T{sim.term_seq + i + 1:07d}" for i in range(n)]
    sim.term_seq += n
    terms["term_effective_date"] = pd.to_datetime(terms["term_effective_date"])
    terms["term_expiration_date"] = terms["term_effective_date"] + pd.DateOffset(years=1)
    term_days = (terms["term_expiration_date"] - terms["term_effective_date"]).dt.days
    cancels = rng.random(n) < CANCEL_HAZARD
    cdate = terms["term_effective_date"] + pd.to_timedelta((rng.random(n) * term_days).astype(int) + 1, unit="D")
    cdate = cdate.where(cancels & (cdate < terms["term_expiration_date"]) & (cdate <= EVAL))
    terms["cancel_date"] = cdate
    terms["coverage_end_excl"] = terms["cancel_date"].fillna(terms["term_expiration_date"])
    return terms


# --------------------------------------------------------------------------------------
# Claim development to evaluation date
# --------------------------------------------------------------------------------------
def develop_claims(sim: SimState, cl: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    rng = sim.rng
    cl = cl.reset_index(drop=True).copy()
    p = sim.props.loc[cl["policy_id"].to_numpy()].reset_index(drop=True)
    n = len(cl)
    gross = np.zeros(n)
    ded = np.zeros(n)
    lag_mean = np.zeros(n)
    close_med = np.zeros(n)
    trend = (1 + TRUE_SEVERITY_TREND) ** _years_since_2024(pd.to_datetime(cl["claim_date"])).to_numpy(dtype=float)
    for ct in SEVERITY:
        m = (cl["claim_type"] == ct).to_numpy()
        if not m.any():
            continue
        mu, s = _lognormal_params(p[m], ct)
        x = np.exp(mu + rng.normal(0, s, m.sum())) * trend[m]
        cap = 300_000 if ct == "Liability" else p.loc[m, "coverage_amount"].to_numpy()
        gross[m] = np.minimum(x, cap)
        ded[m] = _applicable_deductible(p[m], ct)
        lag_mean[m] = SEVERITY[ct][3]
        close_med[m] = SEVERITY[ct][4]
    ultimate = np.round(np.maximum(gross - ded, 0), 2)
    denied = rng.random(n) < 0.03
    ultimate[denied] = 0.0
    cl["claim_date"] = pd.to_datetime(cl["claim_date"])
    cl["report_date"] = cl["claim_date"] + pd.to_timedelta(np.round(rng.exponential(lag_mean)).astype(int), unit="D")
    cl["ultimate"] = ultimate
    cl = cl[cl["report_date"] <= EVAL].reset_index(drop=True)   # unreported = IBNR, not in table
    n = len(cl)
    med = cl["claim_type"].map({k: v[4] for k, v in SEVERITY.items()}).to_numpy(dtype=float)
    close_days = np.where(cl["ultimate"].to_numpy() == 0, rng.integers(7, 40, n),
                          np.round(med * np.exp(rng.normal(0, 0.7, n)))).astype(int)
    close_date = cl["report_date"] + pd.to_timedelta(np.maximum(close_days, 1), unit="D")
    closed = close_date <= EVAL
    cl["closed_date"] = close_date.where(closed)

    sim.claim_seq = 0
    cl = cl.sort_values(["claim_date", "policy_id"]).reset_index(drop=True)
    cl["claim_id"] = [f"CLM{i + 1:07d}" for i in range(len(cl))]
    tx_rows: list[dict] = []
    paid_out = np.zeros(len(cl))
    res_out = np.zeros(len(cl))
    status = np.empty(len(cl), dtype=object)
    for i, r in enumerate(cl.itertuples(index=False)):
        ult = r.ultimate
        rep = r.report_date
        is_closed = not pd.isna(r.closed_date)
        initial_reserve = round(max(500.0, ult * float(np.exp(rng.normal(0, 0.3)))), 2) if ult > 0 else 500.0
        txs = [(rep, "RESERVE_SET", 0.0, initial_reserve)]
        reserve = initial_reserve
        end = r.closed_date if is_closed else EVAL
        span = max((end - rep).days, 1)
        if ult > 0:
            if is_closed:
                k = int(rng.integers(1, 4))
                shares = rng.dirichlet(np.ones(k))
                to_pay = np.round(shares * ult, 2)
                to_pay[-1] = round(ult - to_pay[:-1].sum(), 2)
            else:
                frac_elapsed = min(1.0, span / max(float((close_date.iloc[i] - rep).days), 1.0))
                paid_total = round(ult * frac_elapsed * float(rng.uniform(0.0, 0.8)), 2)
                k = int(rng.integers(0, 3)) if paid_total > 0 else 0
                to_pay = np.round(rng.dirichlet(np.ones(k)) * paid_total, 2) if k else np.array([])
                if k:
                    to_pay[-1] = round(paid_total - to_pay[:-1].sum(), 2)
            days = np.sort(rng.integers(1, span + 1, len(to_pay)))
            for d, amt in zip(days, to_pay):
                dt = rep + pd.Timedelta(days=int(d))
                if dt > EVAL:
                    dt = EVAL
                txs.append((dt, "PAYMENT", float(amt), -min(float(amt), reserve)))
                reserve = round(reserve - min(float(amt), reserve), 2)
        paid = round(sum(t[2] for t in txs), 2)
        if is_closed:
            target_reserve = 0.0
            status[i] = "Closed" if paid > 0 else "Closed Without Payment"
        else:
            remaining = max(ult - paid, 0.0)
            target_reserve = round(max(remaining * float(np.exp(rng.normal(0, 0.25))), 250.0 if ult > 0 else 500.0), 2)
            status[i] = "Open"
        adj = round(target_reserve - reserve, 2)
        if abs(adj) >= 0.01:
            txs.append((end, "RESERVE_CHANGE", 0.0, adj))
        for j, (dt, tt, amt, rchg) in enumerate(txs):
            tx_rows.append({"transaction_id": f"{r.claim_id}-{j + 1:02d}", "claim_id": r.claim_id,
                            "transaction_date": dt, "transaction_type": tt,
                            "paid_amount": round(amt, 2), "reserve_change": round(rchg, 2)})
        paid_out[i] = paid
        res_out[i] = round(sum(t[3] for t in txs), 2)
    cl["claim_status"] = status
    cl["paid_loss"] = paid_out
    cl["outstanding_reserves"] = res_out
    cl["incurred_loss"] = np.round(cl["paid_loss"] + cl["outstanding_reserves"], 2)
    tx = pd.DataFrame(tx_rows)
    cols = ["claim_id", "policy_id", "term_id", "claim_date", "report_date", "claim_type", "cat_event_id",
            "claim_status", "closed_date", "paid_loss", "outstanding_reserves", "incurred_loss"]
    return cl[cols], tx


# --------------------------------------------------------------------------------------
# Orchestration
# --------------------------------------------------------------------------------------
def build_quotes(rng: np.random.Generator, zones: pd.DataFrame) -> pd.DataFrame:
    months = pd.date_range(WSTART, EVAL, freq="MS")
    season = np.array([0.80, 0.85, 1.00, 1.15, 1.25, 1.25, 1.15, 1.05, 0.95, 0.90, 0.80, 0.85])
    state_growth = {s.code: rng.normal(0.010, 0.012) for s in C.STATES}   # random monthly marketing trend
    w = []
    for mi, m in enumerate(months):
        for s in C.STATES:
            w.append((m, s.code, s.volume_share * season[m.month - 1] * (1 + state_growth[s.code]) ** mi))
    wdf = pd.DataFrame(w, columns=["month", "state", "w"])
    counts = rng.multinomial(C.TARGET_QUOTES, (wdf.w / wdf.w.sum()).to_numpy())
    wdf["n"] = counts
    rep = wdf.loc[wdf.index.repeat(wdf.n)].reset_index(drop=True)
    days_in_month = rep["month"].dt.days_in_month.to_numpy()
    rep["quote_date"] = rep["month"] + pd.to_timedelta((rng.random(len(rep)) * days_in_month).astype(int), unit="D")
    q = draw_properties(rng, rep["state"].to_numpy(), zones)
    q["quote_date"] = rep["quote_date"].to_numpy()
    q = q.sort_values(["quote_date", "state"]).reset_index(drop=True)
    q["quote_id"] = [f"Q{i + 1:07d}" for i in range(len(q))]
    q["quoted_premium"] = price(q, q["quote_date"], rng)
    return q


def generate(seed: int = C.RANDOM_SEED) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    states = build_states()
    zones = build_geo_zones(rng)
    events = build_cat_events(rng)

    # ---- quotes and conversion
    quotes = build_quotes(rng, zones)
    true_loss = expected_annual_loss(quotes, priced=False)
    t = _years_since_2024(quotes["quote_date"]).to_numpy(dtype=float)
    market = (true_loss * (1 + TRUE_SEVERITY_TREND) ** t / 0.63 + POLICY_FEE) * np.exp(rng.normal(0, 0.12, len(quotes)))
    price_rel = np.log(quotes["quoted_premium"].to_numpy() / market)
    chan = quotes["acquisition_channel"].map({"Direct Online": 0.0, "Agent": 0.5, "Partner Referral": 0.2}).to_numpy(dtype=float)
    base = chan + 0.4 * quotes["prior_insurance"].to_numpy() - 5.0 * price_rel
    lo, hi = -10.0, 5.0
    for _ in range(60):  # calibrate intercept to the target average conversion
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if _logit_inv(mid + base).mean() < TARGET_CONVERSION else (lo, mid)
    quotes["risk_segment"] = assign_risk_segment(quotes).to_numpy()
    uw_decline = ((quotes["risk_segment"] == "High Risk") & (quotes["roof_age"] > 20)).to_numpy() & (rng.random(len(quotes)) < 0.5)
    bound = (rng.random(len(quotes)) < _logit_inv(lo + base)) & ~uw_decline
    quotes["conversion_status"] = np.where(bound, "Bound", np.where(uw_decline, "Declined - Underwriting", "Not Taken"))

    # ---- initial book (in force on 2024-01-01)
    nb = C.INITIAL_BOOK_POLICIES
    shares = np.array([s.volume_share for s in C.STATES])
    book = draw_properties(rng, rng.choice(C.STATE_CODES, size=nb, p=shares / shares.sum()), zones)
    term_start = pd.Timestamp("2023-01-02") + pd.to_timedelta(rng.integers(0, 364, nb), unit="D")
    tenure_years = rng.geometric(0.18, nb) - 1
    book["original_inception_date"] = term_start - pd.to_timedelta(tenure_years * 365, unit="D")
    book["current_start"] = term_start
    book["term_number"] = tenure_years + 1
    book["term_premium"] = price(book, pd.Series(term_start), rng)
    book["risk_segment"] = assign_risk_segment(book).to_numpy()
    book["source_quote_id"] = None

    # ---- new business from bound quotes
    bq = quotes[bound].copy()
    lag = rng.integers(1, 22, len(bq))
    room = (EVAL - bq["quote_date"]).dt.days.to_numpy()
    eff = bq["quote_date"] + pd.to_timedelta(np.minimum(lag, room), unit="D")
    bq["original_inception_date"] = eff.to_numpy()
    bq["current_start"] = eff.to_numpy()
    bq["term_number"] = 1
    bq["term_premium"] = bq["quoted_premium"]
    bq["source_quote_id"] = bq["quote_id"]

    keep = ["state", "geo_zone_id", "geographic_risk_score", "property_age", "year_built", "roof_age",
            "construction_type", "property_value", "coverage_amount", "deductible", "square_feet",
            "customer_age_band", "payment_plan", "acquisition_channel", "prior_insurance", "risk_segment",
            "original_inception_date", "current_start", "term_number", "term_premium", "source_quote_id"]
    pol = pd.concat([book[keep], bq[keep]], ignore_index=True)
    pol = pol.sort_values(["original_inception_date", "state"]).reset_index(drop=True)
    pol["policy_id"] = [f"P{i + 1:07d}" for i in range(len(pol))]
    pol["customer_id"] = [f"C{i + 1:07d}" for i in range(len(pol))]
    quotes["bound_policy_id"] = quotes["quote_id"].map(pol.dropna(subset=["source_quote_id"]).set_index("source_quote_id")["policy_id"])

    sim = SimState(rng=rng, props=pol.set_index("policy_id"), events=events)
    pending = pd.DataFrame({
        "policy_id": pol["policy_id"], "term_number": pol["term_number"],
        "term_effective_date": pol["current_start"], "term_premium": pol["term_premium"],
        "rate_change_pct": np.nan, "prior_term_id": None,
    })
    all_terms, all_pieces, all_claims = [], [], []
    rnd = 0
    while len(pending):
        rnd += 1
        terms = finalize_terms(sim, pending)
        pieces = explode_months(terms)
        claims = simulate_claims(sim, pieces)
        terms, pending = decide_renewals(sim, terms, claims)
        log.info("round %d: %d terms, %d pieces, %d claim occurrences, %d renewals",
                 rnd, len(terms), len(pieces), len(claims), len(pending))
        all_terms.append(terms)
        all_pieces.append(pieces)
        all_claims.append(claims)

    terms = pd.concat(all_terms, ignore_index=True)
    pieces = pd.concat(all_pieces, ignore_index=True)
    claims, tx = develop_claims(sim, pd.concat(all_claims, ignore_index=True))

    # ---- monthly exposure: aggregate to policy x month grain
    pieces = pieces.merge(terms[["term_id", "coverage_end_excl", "cancel_date", "renewal_outcome"]], on="term_id")
    month_end_excl = pieces["reporting_month"] + pd.offsets.MonthBegin(1)
    pieces["in_force_at_month_end"] = pieces["piece_end_excl"] >= month_end_excl
    pieces["ended_by"] = np.where(pieces["cancel_date"].notna(), "Cancelled", "Expired")
    pieces = pieces.sort_values(["policy_id", "reporting_month", "piece_start"])
    exp = pieces.groupby(["policy_id", "reporting_month"], as_index=False).agg(
        term_id=("term_id", "last"), earned_premium=("earned_premium", "sum"),
        earned_exposure=("earned_exposure", "sum"), days_in_force=("days", "sum"),
        in_force=("in_force_at_month_end", "max"), ended_by=("ended_by", "last"))
    exp["policy_status"] = np.where(exp["in_force"], "Active", exp["ended_by"])
    exp["earned_premium"] = exp["earned_premium"].round(2)
    exp["earned_exposure"] = exp["earned_exposure"].round(6)
    exposure = exp[["policy_id", "reporting_month", "term_id", "earned_premium", "earned_exposure",
                    "days_in_force", "policy_status"]]

    # ---- policy terms table
    terms["term_status"] = np.where(terms["cancel_date"].notna(), "Cancelled",
                                    np.where(terms["term_expiration_date"] > EVAL, "Active", "Expired"))
    policy_terms = terms[["term_id", "policy_id", "term_number", "term_effective_date", "term_expiration_date",
                          "term_premium", "rate_change_pct", "prior_term_id", "cancel_date", "term_status",
                          "renewal_outcome"]].rename(columns={"term_premium": "written_premium"})

    # ---- policies table (one row per policy; attributes of latest term)
    latest = terms.sort_values(["policy_id", "term_number"]).groupby("policy_id").tail(1).set_index("policy_id")
    last_decision = (terms[terms.renewal_outcome.isin(["Renewed", "Customer Non-Renewed", "Company Non-Renewed"])]
                     .sort_values(["policy_id", "term_number"]).groupby("policy_id")["renewal_outcome"].last())
    policies = pol.drop(columns=["current_start", "term_number", "term_premium", "source_quote_id"]).copy()
    policies["policy_effective_date"] = policies["policy_id"].map(latest["term_effective_date"])
    policies["policy_expiration_date"] = policies["policy_id"].map(latest["term_expiration_date"])
    policies["annual_premium"] = policies["policy_id"].map(latest["term_premium"])
    policies["cancel_date"] = policies["policy_id"].map(latest["cancel_date"])
    policies["policy_status"] = policies["policy_id"].map(latest["term_status"])
    rs = policies["policy_id"].map(last_decision)
    policies["renewal_status"] = np.where(policies["policy_status"] == "Cancelled", "Cancelled",
                                          rs.fillna("No Decision Yet").to_numpy())
    policies["new_business_in_window"] = policies["original_inception_date"] >= WSTART

    customers = pol[["customer_id", "customer_age_band", "payment_plan", "acquisition_channel", "prior_insurance",
                     "original_inception_date"]].rename(columns={"original_inception_date": "customer_since"})
    policies = policies[["policy_id", "customer_id", "state", "geo_zone_id", "original_inception_date",
                         "policy_effective_date", "policy_expiration_date", "policy_status", "cancel_date",
                         "property_age", "year_built", "roof_age", "property_value", "construction_type",
                         "square_feet", "coverage_amount", "deductible", "annual_premium", "risk_segment",
                         "geographic_risk_score", "renewal_status", "new_business_in_window"]]
    quotes = quotes[["quote_id", "quote_date", "state", "geo_zone_id", "quoted_premium", "risk_segment",
                     "property_age", "roof_age", "construction_type", "property_value", "coverage_amount",
                     "deductible", "acquisition_channel", "conversion_status", "bound_policy_id"]]
    zones = zones.drop(columns="zone_weight")
    return {"states": states, "geo_zones": zones, "customers": customers, "policies": policies,
            "policy_terms": policy_terms, "quotes": quotes, "monthly_exposure": exposure,
            "cat_events": events, "claims": claims, "claim_transactions": tx}


# --------------------------------------------------------------------------------------
# Raw-layer data-quality defects (documented; detected and fixed by src.clean_data)
# --------------------------------------------------------------------------------------
def inject_dq_issues(tables: dict[str, pd.DataFrame], rng: np.random.Generator) -> tuple[dict[str, pd.DataFrame], dict]:
    t = {k: v.copy() for k, v in tables.items()}
    manifest: dict[str, dict] = {}
    q = t["quotes"]
    dup_idx = rng.choice(len(q), 480, replace=False)
    null_idx = rng.choice(len(q), 950, replace=False)
    lower_idx = rng.choice(len(q), 400, replace=False)
    q.loc[null_idx, "construction_type"] = None
    q.loc[lower_idx, "state"] = q.loc[lower_idx, "state"].str.lower()
    t["quotes"] = pd.concat([q, q.iloc[dup_idx]], ignore_index=True)
    manifest["quotes"] = {"exact_duplicate_rows": 480, "null_construction_type": int(len(set(null_idx))),
                          "lowercase_state_codes": int(len(set(lower_idx)))}
    e = t["monthly_exposure"]
    dup_e = rng.choice(len(e), 600, replace=False)
    t["monthly_exposure"] = pd.concat([e, e.iloc[dup_e]], ignore_index=True)
    manifest["monthly_exposure"] = {"exact_duplicate_rows": 600}
    c = t["claims"]
    bad = rng.choice(len(c), 60, replace=False)
    c.loc[bad, "claim_type"] = [f" {v.upper()} " if i % 2 else v.lower() for i, v in enumerate(c.loc[bad, "claim_type"])]
    manifest["claims"] = {"nonstandard_claim_type_labels": 60}
    p = t["policies"]
    miss = rng.choice(len(p), 90, replace=False)
    p.loc[miss, ["property_age", "year_built"]] = np.nan
    manifest["policies"] = {"null_property_age": 90}
    return t, manifest


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    tables = generate()
    raw, manifest = inject_dq_issues(tables, np.random.default_rng(C.RANDOM_SEED + 1))
    C.RAW_DIR.mkdir(parents=True, exist_ok=True)
    for name, df in raw.items():
        df.to_csv(C.RAW_DIR / f"{name}.csv", index=False, date_format="%Y-%m-%d")
        log.info("wrote raw/%s.csv  rows=%s", name, f"{len(df):,}")
    (C.RAW_DIR / "_dq_injection_manifest.json").write_text(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
