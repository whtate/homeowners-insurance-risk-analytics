# Portfolio Performance Report (automated)

Generated 2026-12-09T20:09:10+00:00 by `python -m src.generate_report`. **Synthetic data.** Window 2024-01-01 to 2025-12-31;
losses on an accident-period basis, valued 2025-12-31 (case incurred, no IBNR).

## Portfolio KPIs

| Metric | 24 months | 2024 | 2025 |
|---|---|---|---|
| Earned premium | $110,930,824 | $38,272,364 | $72,658,460 |
| Written premium | $150,882,001 | $54,979,782 | $95,902,219 |
| Incurred losses | $76,822,314 | $27,418,845 | $49,403,469 |
| Paid losses | $61,478,402 | $26,816,448 | $34,661,955 |
| Outstanding reserves | $15,343,912 | $602,397 | $14,741,515 |
| Loss ratio | 69.3% | 71.6% | 68.0% |
| Claim count | 4,508 | 1,484 | 3,024 |
| Claim frequency (per 100 house-years) | 17.2 | 15.8 | 17.9 |
| Claim severity | $17,041 | $18,476 | $16,337 |
| Quote-to-bind | 18.7% | 18.0% | 19.3% |
| Retention | 87.5% | 89.8% | 86.4% |
| Active policies at period end | 21,385 | 12,935 | 21,385 |

Non-catastrophe loss ratio (24 months): 35.3%. Catastrophe share of incurred: 49.0%.
Written premium growth 2025 vs 2024: 74.4%.

## State scorecard (24 months; growth = 2025 vs 2024 written premium)

Loss ratio = incurred losses / earned premium (both columns shown so each ratio can be recomputed). Claims exclude Closed Without Payment. Retention = renewed / all renewal decisions (incl. company non-renewals).

| State | Earned premium | Incurred losses | Claims | Loss ratio | Non-cat LR | Freq /100 | Severity | WP growth | Quote-to-bind | Retention |
|---|---|---|---|---|---|---|---|---|---|---|
| LA | $10,735,970 | $15,161,974 | 772 | 141.2% | 35.0% | 31.0 | $19,640 | 73.9% | 23.6% | 76.9% |
| MS | $4,631,910 | $5,192,976 | 363 | 112.1% | 31.4% | 25.5 | $14,306 | 74.2% | 22.9% | 85.9% |
| AL | $6,933,732 | $5,937,908 | 404 | 85.6% | 30.2% | 21.9 | $14,698 | 72.0% | 19.3% | 87.1% |
| TX | $24,233,476 | $16,086,433 | 824 | 66.4% | 39.7% | 16.5 | $19,522 | 73.5% | 21.6% | 87.6% |
| AZ | $5,688,688 | $3,401,102 | 219 | 59.8% | 48.9% | 12.4 | $15,530 | 77.5% | 13.2% | 92.1% |
| GA | $8,420,992 | $4,979,617 | 347 | 59.1% | 43.6% | 15.0 | $14,350 | 56.6% | 16.7% | 89.9% |
| TN | $9,396,408 | $5,410,057 | 428 | 57.6% | 41.2% | 15.5 | $12,640 | 95.2% | 21.9% | 89.1% |
| NC | $10,011,828 | $5,346,176 | 309 | 53.4% | 35.2% | 12.5 | $17,302 | 72.8% | 15.2% | 91.5% |
| FL | $22,292,307 | $11,168,537 | 607 | 50.1% | 23.3% | 14.5 | $18,400 | 69.6% | 18.5% | 85.4% |
| SC | $8,585,512 | $4,137,534 | 235 | 48.2% | 37.1% | 11.8 | $17,607 | 88.3% | 14.9% | 91.4% |

![Loss ratio by state](../docs/screenshots/loss_ratio_by_state.png)

## Quarterly trend

| Quarter | Earned premium | Loss ratio | Freq /100 | Severity |
|---|---|---|---|---|
| 2024Q1 | $6,493,239 | 45.9% | 12.1 | $15,119 |
| 2024Q2 | $8,300,560 | 144.7% | 27.4 | $21,405 |
| 2024Q3 | $10,754,733 | 50.1% | 12.8 | $16,139 |
| 2024Q4 | $12,723,832 | 55.3% | 12.8 | $17,963 |
| 2025Q1 | $14,137,441 | 50.7% | 15.6 | $13,609 |
| 2025Q2 | $16,600,454 | 83.7% | 26.4 | $13,507 |
| 2025Q3 | $19,651,813 | 70.3% | 16.4 | $18,577 |
| 2025Q4 | $22,268,752 | 65.2% | 14.2 | $20,044 |

![Monthly frequency and severity](../docs/screenshots/monthly_frequency_severity.png)

## Pricing scenarios (2025 base, static)

| Scenario | Modeled LR | Modeled earned premium | Loss margin before expenses |
|---|---|---|---|
| 5% decrease | 71.6% | $69,025,537 | $19,622,068 |
| Current | 68.0% | $72,658,460 | $23,254,991 |
| 5% increase | 64.8% | $76,291,383 | $26,887,914 |
| 10% increase | 61.8% | $79,924,306 | $30,520,837 |
| 15% increase | 59.1% | $83,557,229 | $34,153,760 |

Loss margin before expenses is **not** underwriting profit (expenses, LAE, reinsurance and catastrophe load excluded).
