-- =====================================================================================
-- Analytical (reporting-layer) views. Portable: runs unchanged on DuckDB and Databricks SQL.
--
-- Join discipline: premium/exposure and claims are aggregated SEPARATELY to a common
-- grain and only then joined. Joining claims directly to monthly_exposure would repeat
-- each claim once per exposure month (fan-out) and inflate incurred losses.
--
-- Metric conventions (see genie/business_definitions.md):
--   * Losses are ACCIDENT-period: a claim belongs to the month of claim_date.
--   * Losses are valued as of 2025-12-31 (paid + case reserves; no IBNR).
--   * claim_count excludes 'Closed Without Payment' claims.
-- =====================================================================================

-- -------------------------------------------------------------------------------------
-- v_claims_detail  | grain: one row per claim
-- -------------------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_claims_detail AS
SELECT
    c.claim_id,
    c.policy_id,
    c.term_id,
    c.claim_date,
    CAST(DATE_TRUNC('MONTH', c.claim_date) AS DATE)            AS accident_month,
    c.report_date,
    c.claim_type,
    c.cat_event_id,
    CASE WHEN c.cat_event_id IS NOT NULL THEN 1 ELSE 0 END      AS is_catastrophe,
    c.claim_status,
    CASE WHEN c.claim_status = 'Closed Without Payment' THEN 0 ELSE 1 END AS is_counted_claim,
    c.paid_loss,
    c.outstanding_reserves,
    c.incurred_loss,
    p.state,
    p.risk_segment,
    p.construction_type,
    p.deductible,
    p.coverage_amount,
    p.geographic_risk_score
FROM claims c
JOIN policies p ON p.policy_id = c.policy_id;

-- -------------------------------------------------------------------------------------
-- v_monthly_performance | grain: reporting_month x state x risk_segment
-- -------------------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_monthly_performance AS
WITH prem AS (
    SELECT e.reporting_month, p.state, p.risk_segment,
           SUM(e.earned_premium)                                  AS earned_premium,
           SUM(e.earned_exposure)                                 AS earned_exposure,
           SUM(CASE WHEN e.policy_status = 'Active' THEN 1 ELSE 0 END) AS policies_in_force_month_end
    FROM monthly_exposure e
    JOIN policies p ON p.policy_id = e.policy_id
    GROUP BY e.reporting_month, p.state, p.risk_segment
),
loss AS (
    SELECT accident_month AS reporting_month, state, risk_segment,
           SUM(is_counted_claim)                                  AS claim_count,
           COUNT(*)                                               AS reported_claims_incl_cwp,
           SUM(incurred_loss)                                     AS incurred_loss,
           SUM(paid_loss)                                         AS paid_loss,
           SUM(outstanding_reserves)                              AS outstanding_reserves,
           SUM(CASE WHEN is_catastrophe = 1 THEN incurred_loss ELSE 0 END) AS cat_incurred_loss
    FROM v_claims_detail
    GROUP BY accident_month, state, risk_segment
)
SELECT
    COALESCE(prem.reporting_month, loss.reporting_month)   AS reporting_month,
    COALESCE(prem.state, loss.state)                       AS state,
    COALESCE(prem.risk_segment, loss.risk_segment)         AS risk_segment,
    COALESCE(prem.earned_premium, 0)                       AS earned_premium,
    COALESCE(prem.earned_exposure, 0)                      AS earned_exposure,
    COALESCE(prem.policies_in_force_month_end, 0)          AS policies_in_force_month_end,
    COALESCE(loss.claim_count, 0)                          AS claim_count,
    COALESCE(loss.reported_claims_incl_cwp, 0)             AS reported_claims_incl_cwp,
    COALESCE(loss.incurred_loss, 0)                        AS incurred_loss,
    COALESCE(loss.paid_loss, 0)                            AS paid_loss,
    COALESCE(loss.outstanding_reserves, 0)                 AS outstanding_reserves,
    COALESCE(loss.cat_incurred_loss, 0)                    AS cat_incurred_loss
FROM prem
FULL OUTER JOIN loss
  ON prem.reporting_month = loss.reporting_month
 AND prem.state = loss.state
 AND prem.risk_segment = loss.risk_segment;

-- -------------------------------------------------------------------------------------
-- v_policy_performance | grain: one row per policy (totals over the 24-month window)
-- Used for property-characteristic analysis without fan-out.
-- -------------------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_policy_performance AS
WITH prem AS (
    SELECT policy_id, SUM(earned_premium) AS earned_premium, SUM(earned_exposure) AS earned_exposure
    FROM monthly_exposure GROUP BY policy_id
),
loss AS (
    SELECT policy_id, SUM(is_counted_claim) AS claim_count, SUM(incurred_loss) AS incurred_loss
    FROM v_claims_detail GROUP BY policy_id
)
SELECT
    p.policy_id, p.state, p.risk_segment, p.construction_type, p.deductible,
    p.property_age, p.roof_age, p.coverage_amount, p.property_value,
    p.geographic_risk_score, p.annual_premium, p.policy_status,
    CASE WHEN p.property_age IS NULL THEN 'Unknown'
         WHEN p.property_age < 10 THEN '00-09 yrs'
         WHEN p.property_age < 25 THEN '10-24 yrs'
         WHEN p.property_age < 40 THEN '25-39 yrs'
         ELSE '40+ yrs' END                                           AS property_age_band,
    CASE WHEN p.roof_age <= 5 THEN '00-05 yrs'
         WHEN p.roof_age <= 10 THEN '06-10 yrs'
         WHEN p.roof_age <= 15 THEN '11-15 yrs'
         WHEN p.roof_age <= 20 THEN '16-20 yrs'
         ELSE '21+ yrs' END                                           AS roof_age_band,
    CASE WHEN p.annual_premium < 2000 THEN '1: <$2k'
         WHEN p.annual_premium < 4000 THEN '2: $2k-4k'
         WHEN p.annual_premium < 6000 THEN '3: $4k-6k'
         WHEN p.annual_premium < 8000 THEN '4: $6k-8k'
         ELSE '5: $8k+' END                                           AS premium_band,
    CASE WHEN p.geographic_risk_score < 30 THEN '1: Low (<30)'
         WHEN p.geographic_risk_score < 50 THEN '2: Moderate (30-49)'
         WHEN p.geographic_risk_score < 70 THEN '3: High (50-69)'
         ELSE '4: Very High (70+)' END                                AS geo_risk_band,
    COALESCE(prem.earned_premium, 0)  AS earned_premium,
    COALESCE(prem.earned_exposure, 0) AS earned_exposure,
    COALESCE(loss.claim_count, 0)     AS claim_count,
    COALESCE(loss.incurred_loss, 0)   AS incurred_loss
FROM policies p
LEFT JOIN prem ON prem.policy_id = p.policy_id
LEFT JOIN loss ON loss.policy_id = p.policy_id;

-- -------------------------------------------------------------------------------------
-- v_quote_conversion | grain: one row per quote
-- -------------------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_quote_conversion AS
SELECT
    q.quote_id,
    q.quote_date,
    CAST(DATE_TRUNC('MONTH', q.quote_date) AS DATE) AS quote_month,
    q.state, q.risk_segment, q.construction_type, q.acquisition_channel,
    q.quoted_premium, q.coverage_amount, q.deductible, q.property_age, q.roof_age,
    q.conversion_status,
    CASE WHEN q.conversion_status = 'Bound' THEN 1 ELSE 0 END AS is_bound,
    q.bound_policy_id
FROM quotes q;

-- -------------------------------------------------------------------------------------
-- v_renewal_outcomes | grain: one row per policy term that reached a renewal decision
-- (expired in window, not cancelled mid-term). Retention denominator.
-- -------------------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_renewal_outcomes AS
SELECT
    t.term_id, t.policy_id, t.term_number,
    t.term_expiration_date,
    CAST(DATE_TRUNC('MONTH', t.term_expiration_date) AS DATE) AS expiration_month,
    t.written_premium,
    t.renewal_outcome,
    CASE WHEN t.renewal_outcome = 'Renewed' THEN 1 ELSE 0 END AS is_renewed,
    p.state, p.risk_segment, p.construction_type,
    c.customer_age_band, c.payment_plan, c.acquisition_channel
FROM policy_terms t
JOIN policies p  ON p.policy_id = t.policy_id
JOIN customers c ON c.customer_id = p.customer_id
WHERE t.renewal_outcome IN ('Renewed', 'Customer Non-Renewed', 'Company Non-Renewed');

-- -------------------------------------------------------------------------------------
-- v_written_premium | grain: one row per policy term written (effective) in the window
-- -------------------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_written_premium AS
SELECT
    t.term_id, t.policy_id, t.term_effective_date,
    CAST(DATE_TRUNC('MONTH', t.term_effective_date) AS DATE) AS written_month,
    EXTRACT(YEAR FROM t.term_effective_date) AS written_year,
    CASE WHEN t.term_number = 1 AND p.new_business_in_window THEN 'New Business' ELSE 'Renewal' END AS business_type,
    t.written_premium, p.state, p.risk_segment
FROM policy_terms t
JOIN policies p ON p.policy_id = t.policy_id
WHERE t.term_effective_date BETWEEN DATE '2024-01-01' AND DATE '2025-12-31';

-- -------------------------------------------------------------------------------------
-- v_state_scorecard | grain: one row per state (24-month window + 2025 vs 2024 growth)
-- -------------------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_state_scorecard AS
WITH perf AS (
    SELECT state,
           SUM(earned_premium) AS earned_premium, SUM(earned_exposure) AS earned_exposure,
           SUM(claim_count) AS claim_count, SUM(incurred_loss) AS incurred_loss,
           SUM(cat_incurred_loss) AS cat_incurred_loss,
           SUM(CASE WHEN EXTRACT(YEAR FROM reporting_month) = 2024 THEN earned_premium ELSE 0 END) AS ep_2024,
           SUM(CASE WHEN EXTRACT(YEAR FROM reporting_month) = 2025 THEN earned_premium ELSE 0 END) AS ep_2025,
           SUM(CASE WHEN reporting_month = DATE '2024-12-01' THEN policies_in_force_month_end ELSE 0 END) AS pif_2024_12,
           SUM(CASE WHEN reporting_month = DATE '2025-12-01' THEN policies_in_force_month_end ELSE 0 END) AS pif_2025_12
    FROM v_monthly_performance GROUP BY state
),
wp AS (
    SELECT state,
           SUM(CASE WHEN written_year = 2024 THEN written_premium ELSE 0 END) AS wp_2024,
           SUM(CASE WHEN written_year = 2025 THEN written_premium ELSE 0 END) AS wp_2025
    FROM v_written_premium GROUP BY state
),
conv AS (
    SELECT state, COUNT(*) AS quotes, SUM(is_bound) AS bound_quotes FROM v_quote_conversion GROUP BY state
),
ret AS (
    SELECT state, COUNT(*) AS terms_up_for_renewal, SUM(is_renewed) AS renewed_terms FROM v_renewal_outcomes GROUP BY state
)
SELECT
    perf.state,
    perf.earned_premium, perf.earned_exposure, perf.claim_count, perf.incurred_loss, perf.cat_incurred_loss,
    perf.incurred_loss / NULLIF(perf.earned_premium, 0)                         AS loss_ratio,
    (perf.incurred_loss - perf.cat_incurred_loss) / NULLIF(perf.earned_premium, 0) AS non_cat_loss_ratio,
    perf.claim_count / NULLIF(perf.earned_exposure, 0)                          AS claim_frequency,
    perf.incurred_loss / NULLIF(perf.claim_count, 0)                            AS claim_severity,
    wp.wp_2024, wp.wp_2025,
    wp.wp_2025 / NULLIF(wp.wp_2024, 0) - 1                                      AS written_premium_growth_yoy,
    perf.ep_2024, perf.ep_2025,
    perf.ep_2025 / NULLIF(perf.ep_2024, 0) - 1                                  AS earned_premium_growth_yoy,
    perf.pif_2024_12, perf.pif_2025_12,
    CAST(perf.pif_2025_12 AS DOUBLE) / NULLIF(perf.pif_2024_12, 0) - 1          AS policy_growth_yoy,
    conv.quotes, conv.bound_quotes,
    CAST(conv.bound_quotes AS DOUBLE) / NULLIF(conv.quotes, 0)                  AS quote_to_bind_rate,
    ret.terms_up_for_renewal, ret.renewed_terms,
    CAST(ret.renewed_terms AS DOUBLE) / NULLIF(ret.terms_up_for_renewal, 0)     AS retention_rate
FROM perf
JOIN wp   ON wp.state = perf.state
JOIN conv ON conv.state = perf.state
JOIN ret  ON ret.state = perf.state;
