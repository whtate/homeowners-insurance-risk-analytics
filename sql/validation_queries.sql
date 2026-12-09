-- =====================================================================================
-- Independent validation queries.
-- Written from the metric definitions against BASE TABLES only (no analytical views), so they
-- do not share logic with the views Genie queries. Portable: run unchanged on DuckDB and on
-- Databricks SQL (catalog/schema set by the caller). Each block starts with "-- name:".
-- Ratios are computed in DOUBLE to avoid DECIMAL-division rounding differences across engines.
-- =====================================================================================

-- name: state_metrics_window
WITH prem AS (
    SELECT p.state, SUM(e.earned_premium) AS ep, SUM(e.earned_exposure) AS ee
    FROM monthly_exposure e JOIN policies p ON p.policy_id = e.policy_id
    GROUP BY p.state
), loss AS (
    SELECT p.state,
           SUM(CASE WHEN c.claim_status <> 'Closed Without Payment' THEN 1 ELSE 0 END) AS n,
           SUM(c.incurred_loss) AS il,
           SUM(CASE WHEN c.cat_event_id IS NOT NULL THEN c.incurred_loss ELSE 0 END) AS cat_il
    FROM claims c JOIN policies p ON p.policy_id = c.policy_id
    GROUP BY p.state
)
SELECT prem.state,
       CAST(ep AS DOUBLE) AS earned_premium, CAST(il AS DOUBLE) AS incurred_loss,
       CAST(il AS DOUBLE) / CAST(ep AS DOUBLE) AS loss_ratio,
       CAST(il - cat_il AS DOUBLE) / CAST(ep AS DOUBLE) AS non_cat_loss_ratio,
       CAST(n AS DOUBLE) / ee AS claim_frequency,
       CAST(il AS DOUBLE) / n AS claim_severity
FROM prem JOIN loss ON loss.state = prem.state
ORDER BY prem.state;

-- name: monthly_frequency_severity
WITH prem AS (
    SELECT reporting_month AS m, SUM(earned_exposure) AS ee FROM monthly_exposure GROUP BY reporting_month
), loss AS (
    SELECT CAST(DATE_TRUNC('MONTH', claim_date) AS DATE) AS m,
           SUM(CASE WHEN claim_status <> 'Closed Without Payment' THEN 1 ELSE 0 END) AS n,
           SUM(incurred_loss) AS il
    FROM claims GROUP BY CAST(DATE_TRUNC('MONTH', claim_date) AS DATE)
)
SELECT CAST(prem.m AS VARCHAR(10)) AS month, CAST(n AS DOUBLE) / ee AS claim_frequency,
       CAST(il AS DOUBLE) / n AS claim_severity
FROM prem JOIN loss ON loss.m = prem.m
ORDER BY 1;

-- name: segment_metrics_2025
WITH prem AS (
    SELECT p.risk_segment, SUM(e.earned_premium) AS ep
    FROM monthly_exposure e JOIN policies p ON p.policy_id = e.policy_id
    WHERE e.reporting_month BETWEEN DATE '2025-01-01' AND DATE '2025-12-01'
    GROUP BY p.risk_segment
), loss AS (
    SELECT p.risk_segment, SUM(c.incurred_loss) AS il
    FROM claims c JOIN policies p ON p.policy_id = c.policy_id
    WHERE c.claim_date BETWEEN DATE '2025-01-01' AND DATE '2025-12-31'
    GROUP BY p.risk_segment
)
SELECT prem.risk_segment, CAST(ep AS DOUBLE) AS earned_premium, CAST(il AS DOUBLE) AS incurred_loss,
       CAST(il AS DOUBLE) / CAST(ep AS DOUBLE) AS loss_ratio
FROM prem JOIN loss ON loss.risk_segment = prem.risk_segment
ORDER BY 1;

-- name: conversion_by_state
SELECT state, COUNT(*) AS quotes,
       SUM(CASE WHEN conversion_status = 'Bound' THEN 1 ELSE 0 END) AS bound,
       CAST(SUM(CASE WHEN conversion_status = 'Bound' THEN 1 ELSE 0 END) AS DOUBLE) / COUNT(*) AS quote_to_bind_rate
FROM quotes GROUP BY state ORDER BY state;

-- name: retention_channel_age_plan
SELECT cu.acquisition_channel, cu.customer_age_band, cu.payment_plan,
       COUNT(*) AS terms_up_for_renewal,
       SUM(CASE WHEN t.renewal_outcome = 'Renewed' THEN 1 ELSE 0 END) AS renewed_terms,
       CAST(SUM(CASE WHEN t.renewal_outcome = 'Renewed' THEN 1 ELSE 0 END) AS DOUBLE) / COUNT(*) AS retention_rate
FROM policy_terms t
JOIN policies p   ON p.policy_id = t.policy_id
JOIN customers cu ON cu.customer_id = p.customer_id
WHERE t.renewal_outcome IN ('Renewed', 'Customer Non-Renewed', 'Company Non-Renewed')
GROUP BY cu.acquisition_channel, cu.customer_age_band, cu.payment_plan
ORDER BY 1, 2, 3;

-- name: written_premium_growth_by_state
SELECT p.state,
       CAST(SUM(CASE WHEN EXTRACT(YEAR FROM t.term_effective_date) = 2025 THEN t.written_premium ELSE 0 END) AS DOUBLE)
         / CAST(SUM(CASE WHEN EXTRACT(YEAR FROM t.term_effective_date) = 2024 THEN t.written_premium ELSE 0 END) AS DOUBLE) - 1
         AS written_premium_growth
FROM policy_terms t JOIN policies p ON p.policy_id = t.policy_id
WHERE t.term_effective_date BETWEEN DATE '2024-01-01' AND DATE '2025-12-31'
GROUP BY p.state ORDER BY 1;

-- name: portfolio_2025
SELECT
    (SELECT CAST(SUM(earned_premium) AS DOUBLE) FROM monthly_exposure
      WHERE reporting_month BETWEEN DATE '2025-01-01' AND DATE '2025-12-01') AS earned_premium,
    (SELECT CAST(SUM(incurred_loss) AS DOUBLE) FROM claims
      WHERE claim_date BETWEEN DATE '2025-01-01' AND DATE '2025-12-31') AS incurred_loss;

-- name: portfolio_window
SELECT
    (SELECT CAST(SUM(earned_premium) AS DOUBLE) FROM monthly_exposure) AS earned_premium,
    (SELECT SUM(earned_exposure) FROM monthly_exposure) AS earned_exposure,
    (SELECT CAST(SUM(incurred_loss) AS DOUBLE) FROM claims) AS incurred_loss,
    (SELECT CAST(SUM(paid_loss) AS DOUBLE) FROM claims) AS paid_loss,
    (SELECT CAST(SUM(outstanding_reserves) AS DOUBLE) FROM claims) AS outstanding_reserves,
    (SELECT COUNT(*) FROM claims WHERE claim_status <> 'Closed Without Payment') AS claim_count,
    (SELECT COUNT(*) FROM monthly_exposure WHERE reporting_month = DATE '2025-12-01' AND policy_status = 'Active') AS active_policies,
    (SELECT CAST(SUM(written_premium) AS DOUBLE) FROM policy_terms
      WHERE term_effective_date BETWEEN DATE '2024-01-01' AND DATE '2025-12-31') AS written_premium,
    (SELECT CAST(SUM(CASE WHEN conversion_status = 'Bound' THEN 1 ELSE 0 END) AS DOUBLE) / COUNT(*) FROM quotes) AS quote_to_bind_rate,
    (SELECT CAST(SUM(CASE WHEN renewal_outcome = 'Renewed' THEN 1 ELSE 0 END) AS DOUBLE) / COUNT(*) FROM policy_terms
      WHERE renewal_outcome IN ('Renewed', 'Customer Non-Renewed', 'Company Non-Renewed')) AS retention_rate;

-- name: characteristic_cells_claim_counts
-- Claim counts in the 5-way characteristic cells Genie used for Q6 (sample-size check).
SELECT COUNT(*) AS cells,
       SUM(CASE WHEN n BETWEEN 1 AND 4 THEN 1 ELSE 0 END) AS cells_with_1_to_4_claims
FROM (
    SELECT construction_type, property_age_band, roof_age_band, premium_band, geo_risk_band, SUM(claim_count) AS n
    FROM v_policy_performance
    GROUP BY construction_type, property_age_band, roof_age_band, premium_band, geo_risk_band
) x;
