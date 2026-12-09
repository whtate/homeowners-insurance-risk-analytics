"""Export the cleaned tables to CSV for the Excel workbook's Power Query (data/excel_feed/, git-ignored).

Run:  python -m src.export_excel_feed

Format conversion only: rows are NOT filtered or aggregated here. All grouping, joining and metric logic
happens inside Excel (Power Query M + worksheet formulas), so Excel is an independent implementation.
(This Excel build has no Parquet connector, hence CSV.)
"""
from __future__ import annotations

import pandas as pd

from src import config as C

FEED_DIR = C.DATA_DIR / "excel_feed"
COLUMNS = {
    "monthly_exposure": ["policy_id", "reporting_month", "earned_premium", "earned_exposure", "policy_status"],
    "policies": ["policy_id", "customer_id", "state", "risk_segment", "construction_type", "roof_age"],
    "customers": ["customer_id", "payment_plan", "customer_age_band"],
    "claims": ["claim_id", "policy_id", "claim_date", "claim_type", "claim_status", "paid_loss",
               "outstanding_reserves", "incurred_loss", "cat_event_id"],
    "quotes": ["quote_id", "quote_date", "state", "acquisition_channel", "risk_segment", "conversion_status"],
    "policy_terms": ["term_id", "policy_id", "term_number", "term_effective_date", "term_expiration_date",
                     "written_premium", "renewal_outcome"],
}


def main() -> None:
    FEED_DIR.mkdir(parents=True, exist_ok=True)
    for name, cols in COLUMNS.items():
        df = pd.read_parquet(C.CLEAN_DIR / f"{name}.parquet", columns=cols)
        df.to_csv(FEED_DIR / f"{name}.csv", index=False, date_format="%Y-%m-%d")
        print(f"{name}: {len(df):,} rows")


if __name__ == "__main__":
    main()
