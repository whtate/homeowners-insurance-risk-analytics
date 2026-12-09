"""Write a small, referentially consistent sample (data/sample/, committed to Git).

Run:  python -m src.make_sample
Takes 300 policies (fixed seed) and every related row: customers, terms, exposure, claims, transactions,
bound quotes, plus 1,000 random quotes. The full dataset is regenerated with `python run_pipeline.py`.
"""
from __future__ import annotations

import pandas as pd

from src import config as C


def main() -> None:
    t = {n: pd.read_parquet(C.CLEAN_DIR / f"{n}.parquet") for n in
         ("states", "geo_zones", "customers", "policies", "policy_terms", "quotes", "monthly_exposure",
          "cat_events", "claims", "claim_transactions")}
    pol = t["policies"].sample(300, random_state=C.RANDOM_SEED)
    ids = set(pol.policy_id)
    claims = t["claims"][t["claims"].policy_id.isin(ids)]
    q = t["quotes"]
    quotes = pd.concat([q[q.bound_policy_id.isin(ids)], q[q.bound_policy_id.isna()].sample(1000, random_state=C.RANDOM_SEED)])
    out = {
        "states": t["states"], "geo_zones": t["geo_zones"], "cat_events": t["cat_events"],
        "customers": t["customers"][t["customers"].customer_id.isin(pol.customer_id)],
        "policies": pol, "policy_terms": t["policy_terms"][t["policy_terms"].policy_id.isin(ids)],
        "monthly_exposure": t["monthly_exposure"][t["monthly_exposure"].policy_id.isin(ids)],
        "claims": claims, "claim_transactions": t["claim_transactions"][t["claim_transactions"].claim_id.isin(claims.claim_id)],
        "quotes": quotes,
    }
    C.SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    for n, df in out.items():
        df.to_csv(C.SAMPLE_DIR / f"{n}.csv", index=False, date_format="%Y-%m-%d")
    print({n: len(df) for n, df in out.items()})


if __name__ == "__main__":
    main()
