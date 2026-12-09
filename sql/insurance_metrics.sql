-- Reusable analytical queries (portable: DuckDB and Databricks SQL).
-- Built on the views in analytical_views.sql. All ratios are ratios of sums.
-- Each query starts with "-- name:" so tests can run them individually.

-- name: portfolio_kpis_by_year
SELECT YEAR(reporting_month) AS calendar_year,
       SUM(earned_premium) AS earned_premium,
       SUM(incurred_loss) AS incurred_loss,
       SUM(incurred_loss) / NULLIF(SUM(earned_premium), 0) AS loss_ratio,
       SUM(claim_count) / NULLIF(SUM(earned_exposure), 0) AS claim_frequency,
       SUM(incurred_loss) / NULLIF(SUM(claim_count), 0) AS claim_severity
FROM v_monthly_performance
GROUP BY YEAR(reporting_month)
ORDER BY calendar_year;

-- name: state_loss_ratio_ranking
SELECT state,
       SUM(earned_premium) AS earned_premium,
       SUM(incurred_loss) AS incurred_loss,
       SUM(incurred_loss) / NULLIF(SUM(earned_premium), 0) AS loss_ratio,
       (SUM(incurred_loss) - SUM(cat_incurred_loss)) / NULLIF(SUM(earned_premium), 0) AS non_cat_loss_ratio,
       RANK() OVER (ORDER BY SUM(incurred_loss) / NULLIF(SUM(earned_premium), 0) DESC) AS loss_ratio_rank
FROM v_monthly_performance
GROUP BY state
ORDER BY loss_ratio_rank;

-- name: rolling_3_month_loss_ratio
WITH m AS (
    SELECT reporting_month AS month, SUM(earned_premium) AS ep, SUM(incurred_loss) AS il
    FROM v_monthly_performance GROUP BY reporting_month
)
SELECT month,
       il / NULLIF(ep, 0) AS loss_ratio,
       SUM(il) OVER (ORDER BY month ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)
         / NULLIF(SUM(ep) OVER (ORDER BY month ROWS BETWEEN 2 PRECEDING AND CURRENT ROW), 0) AS rolling_3m_loss_ratio,
       month >= DATE '2025-11-01' AS immature_flag
FROM m
ORDER BY month;

-- name: quarterly_trend_qoq
WITH q AS (
    SELECT DATE_TRUNC('quarter', reporting_month) AS quarter,
           SUM(earned_premium) AS ep, SUM(incurred_loss) AS il,
           SUM(claim_count) AS n, SUM(earned_exposure) AS ee
    FROM v_monthly_performance GROUP BY DATE_TRUNC('quarter', reporting_month)
)
SELECT quarter, ep AS earned_premium, il / NULLIF(ep, 0) AS loss_ratio, n / NULLIF(ee, 0) AS claim_frequency,
       ep / NULLIF(LAG(ep) OVER (ORDER BY quarter), 0) - 1 AS earned_premium_qoq_change
FROM q
ORDER BY quarter;

-- name: segment_loss_ratio_by_year
SELECT risk_segment, YEAR(reporting_month) AS calendar_year,
       SUM(incurred_loss) / NULLIF(SUM(earned_premium), 0) AS loss_ratio,
       SUM(claim_count) AS claim_count
FROM v_monthly_performance
GROUP BY risk_segment, YEAR(reporting_month)
ORDER BY risk_segment, calendar_year;

-- name: roof_age_one_way
SELECT roof_age_band,
       COUNT(*) AS policies,
       SUM(claim_count) AS claim_count,
       SUM(incurred_loss) / NULLIF(SUM(earned_premium), 0) AS loss_ratio,
       SUM(claim_count) / NULLIF(SUM(earned_exposure), 0) AS claim_frequency
FROM v_policy_performance
GROUP BY roof_age_band
ORDER BY roof_age_band;

-- name: conversion_by_state_channel
SELECT state, acquisition_channel,
       COUNT(*) AS quotes,
       SUM(CASE WHEN conversion_status = 'Bound' THEN 1 ELSE 0 END) AS bound,
       SUM(CASE WHEN conversion_status = 'Bound' THEN 1 ELSE 0 END) * 1.0 / COUNT(*) AS quote_to_bind_rate
FROM v_quote_conversion
GROUP BY state, acquisition_channel
ORDER BY state, acquisition_channel;

-- name: retention_by_state
SELECT state,
       COUNT(*) AS renewal_decisions,
       SUM(CASE WHEN renewal_outcome = 'Renewed' THEN 1 ELSE 0 END) * 1.0 / COUNT(*) AS retention_rate
FROM v_renewal_outcomes
GROUP BY state
ORDER BY retention_rate DESC;

-- name: growth_screen_vs_portfolio
-- States with a loss ratio AND non-cat loss ratio below the portfolio's, ranked by written premium growth.
WITH p AS (
    SELECT SUM(incurred_loss) / SUM(earned_premium) AS lr,
           (SUM(incurred_loss) - SUM(cat_incurred_loss)) / SUM(earned_premium) AS nc_lr
    FROM v_state_scorecard
)
SELECT s.state, s.loss_ratio, s.non_cat_loss_ratio, s.written_premium_growth_yoy, s.retention_rate, s.quote_to_bind_rate
FROM v_state_scorecard s CROSS JOIN p
WHERE s.loss_ratio < p.lr AND s.non_cat_loss_ratio < p.nc_lr
ORDER BY s.written_premium_growth_yoy DESC;

-- name: premium_change_scenarios_2025
WITH b AS (
    SELECT SUM(earned_premium) AS ep, SUM(incurred_loss) AS il
    FROM v_monthly_performance WHERE YEAR(reporting_month) = 2025
), r AS (
    SELECT * FROM (VALUES (-0.05), (0.0), (0.05), (0.10), (0.15)) AS t(rate_change)
)
SELECT r.rate_change, b.ep * (1 + r.rate_change) AS modeled_earned_premium,
       b.il / (b.ep * (1 + r.rate_change)) AS modeled_loss_ratio
FROM b CROSS JOIN r
ORDER BY r.rate_change;
