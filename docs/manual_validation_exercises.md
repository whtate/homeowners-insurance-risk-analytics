# Manual Validation Exercises

Five short exercises to verify key numbers yourself and be able to explain them. Each takes 5-10 minutes.
Prerequisite: `python run_pipeline.py` has been run (creates `data/insurance.duckdb`). Use the DuckDB CLI, Python, or Excel.

Open a read-only SQL session in Python:
```python
import duckdb; con = duckdb.connect("data/insurance.duckdb", read_only=True); q = lambda s: con.sql(s).df()
```

## 1. Florida loss ratio (expected 50.1%)
Write the query yourself from the definition (incurred / earned premium, aggregated separately):
```sql
SELECT (SELECT SUM(c.incurred_loss) FROM claims c JOIN policies p USING (policy_id) WHERE p.state = 'FL')
     / (SELECT SUM(e.earned_premium) FROM monthly_exposure e JOIN policies p USING (policy_id) WHERE p.state = 'FL');
```
Check: about $11.17M / $22.29M. Explain why `JOIN`ing claims to monthly_exposure in a single query would be wrong.

## 2. June 2024 claim frequency (expected 44.0 per 100 house-years)
```sql
SELECT (SELECT COUNT(*) FROM claims WHERE claim_date BETWEEN '2024-06-01' AND '2024-06-30'
          AND claim_status <> 'Closed Without Payment')
     / (SELECT SUM(earned_exposure) FROM monthly_exposure WHERE reporting_month = '2024-06-01') * 100;
```
Then answer: why is a monthly frequency per house-year about 12x the share of policies that claimed that month?
(Exposure for one month is about 1/12 of a house-year, so the rate is annualized.) Also: which catastrophe events occurred in June 2024? (`SELECT * FROM cat_events WHERE event_date BETWEEN '2024-06-01' AND '2024-06-30'`)

## 3. +5% premium scenario (expected 68.0% -> 64.8%)
From `reports/portfolio_performance_report.md`, take 2025 incurred ($49,403,469) and earned premium ($72,658,460).
Compute 49,403,469 / 72,658,460 and 49,403,469 / (72,658,460 x 1.05) on a calculator. Explain why this is *not*
"a 5% rate increase improves profit by 3.2 points" (customer response, expenses, adverse selection, regulation, timing of earning).

## 4. Louisiana retention (expected 76.9%) and loss ratio (141.2%)
```sql
SELECT SUM(CASE WHEN t.renewal_outcome = 'Renewed' THEN 1 ELSE 0 END) * 1.0 / COUNT(*)
FROM policy_terms t JOIN policies p USING (policy_id)
WHERE p.state = 'LA' AND t.renewal_outcome IN ('Renewed', 'Customer Non-Renewed', 'Company Non-Renewed');
```
Also verify the Louisiana **loss ratio** (expected 141.2%), which the state scorecard now lets you recompute:
```sql
SELECT (SELECT SUM(c.incurred_loss) FROM claims c JOIN policies p USING (policy_id) WHERE p.state = 'LA')   -- 15,161,973.90
     / (SELECT SUM(e.earned_premium) FROM monthly_exposure e JOIN policies p USING (policy_id) WHERE p.state = 'LA');  -- 10,735,970.14
```
Then compute retention the *wrong* way, from `policies.renewal_status`, and explain the difference (one row per policy vs one row per renewal decision; cancelled and pending terms).

## 5. Fan-out demonstration (expected about 17x)
```sql
SELECT SUM(c.incurred_loss) FROM claims c JOIN monthly_exposure e USING (policy_id);   -- wrong
SELECT SUM(incurred_loss) FROM claims;                                                   -- right
```
Explain in one sentence to a non-technical manager why the first number is wrong.

Record completion in `docs/ai_usage_log.md` section 6.
