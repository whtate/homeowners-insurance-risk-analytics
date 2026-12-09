-- =====================================================================================
-- Homeowners insurance analytics: relational schema (DuckDB dialect, ANSI-style).
-- Constraints here are ENFORCED by DuckDB at load time (PK, FK, NOT NULL, CHECK).
-- The Databricks equivalent (databricks/sql/01_create_delta_tables.sql) uses Delta tables
-- where PK/FK are informational and CHECK constraints are enforced.
-- Grain of every table is documented in data/data_dictionary.md.
-- Load order respects foreign keys.
-- =====================================================================================

-- Grain: one row per state
CREATE TABLE states (
    state_code      VARCHAR(2)   PRIMARY KEY,
    state_name      VARCHAR(40)  NOT NULL,
    region          VARCHAR(20)  NOT NULL,
    coastal_state   BOOLEAN      NOT NULL
);

-- Grain: one row per synthetic geographic rating zone (replaces ZIP code)
CREATE TABLE geo_zones (
    geo_zone_id            VARCHAR(8)  PRIMARY KEY,
    state_code             VARCHAR(2)  NOT NULL REFERENCES states(state_code),
    coastal_zone           BOOLEAN     NOT NULL,
    geographic_risk_score  INTEGER     NOT NULL CHECK (geographic_risk_score BETWEEN 1 AND 99)
);

-- Grain: one row per customer (named insured)
CREATE TABLE customers (
    customer_id          VARCHAR(10) PRIMARY KEY,
    customer_age_band    VARCHAR(8)  NOT NULL,
    payment_plan         VARCHAR(25) NOT NULL,
    acquisition_channel  VARCHAR(20) NOT NULL,
    prior_insurance      BOOLEAN     NOT NULL,
    customer_since       DATE        NOT NULL
);

-- Grain: one row per policy contract. Term-varying fields reflect the LATEST term.
CREATE TABLE policies (
    policy_id                VARCHAR(10)   PRIMARY KEY,
    customer_id              VARCHAR(10)   NOT NULL REFERENCES customers(customer_id),
    state                    VARCHAR(2)    NOT NULL REFERENCES states(state_code),
    geo_zone_id              VARCHAR(8)    NOT NULL REFERENCES geo_zones(geo_zone_id),
    original_inception_date  DATE          NOT NULL,
    policy_effective_date    DATE          NOT NULL,
    policy_expiration_date   DATE          NOT NULL,
    policy_status            VARCHAR(12)   NOT NULL CHECK (policy_status IN ('Active', 'Expired', 'Cancelled')),
    cancel_date              DATE,
    property_age             INTEGER       CHECK (property_age BETWEEN 0 AND 150),
    year_built               INTEGER,
    roof_age                 INTEGER       NOT NULL CHECK (roof_age >= 0),
    property_value           DECIMAL(12,2) NOT NULL CHECK (property_value > 0),
    construction_type        VARCHAR(20)   NOT NULL,
    square_feet              INTEGER       NOT NULL CHECK (square_feet > 0),
    coverage_amount          DECIMAL(12,2) NOT NULL CHECK (coverage_amount > 0),
    deductible               DECIMAL(10,2) NOT NULL CHECK (deductible >= 0),
    annual_premium           DECIMAL(12,2) NOT NULL CHECK (annual_premium > 0),
    risk_segment             VARCHAR(12)   NOT NULL CHECK (risk_segment IN ('Preferred', 'Standard', 'Elevated', 'High Risk')),
    geographic_risk_score    INTEGER       NOT NULL,
    renewal_status           VARCHAR(25)   NOT NULL,
    new_business_in_window   BOOLEAN       NOT NULL,
    CHECK (policy_expiration_date > policy_effective_date)
);

-- Grain: one row per annual policy term (new business or renewal)
CREATE TABLE policy_terms (
    term_id               VARCHAR(10)   PRIMARY KEY,
    policy_id             VARCHAR(10)   NOT NULL REFERENCES policies(policy_id),
    term_number           INTEGER       NOT NULL CHECK (term_number >= 1),
    term_effective_date   DATE          NOT NULL,
    term_expiration_date  DATE          NOT NULL,
    written_premium       DECIMAL(12,2) NOT NULL CHECK (written_premium > 0),
    rate_change_pct       DOUBLE,
    prior_term_id         VARCHAR(10),
    cancel_date           DATE,
    term_status           VARCHAR(12)   NOT NULL CHECK (term_status IN ('Active', 'Expired', 'Cancelled')),
    renewal_outcome       VARCHAR(25)   NOT NULL CHECK (renewal_outcome IN
                              ('Renewed', 'Customer Non-Renewed', 'Company Non-Renewed', 'Cancelled', 'Pending')),
    CHECK (term_expiration_date > term_effective_date)
);

-- Grain: one row per quote
CREATE TABLE quotes (
    quote_id             VARCHAR(10)   PRIMARY KEY,
    quote_date           DATE          NOT NULL,
    state                VARCHAR(2)    NOT NULL REFERENCES states(state_code),
    geo_zone_id          VARCHAR(8)    NOT NULL REFERENCES geo_zones(geo_zone_id),
    quoted_premium       DECIMAL(12,2) NOT NULL CHECK (quoted_premium > 0),
    risk_segment         VARCHAR(12)   NOT NULL,
    property_age         INTEGER       NOT NULL,
    roof_age             INTEGER       NOT NULL,
    construction_type    VARCHAR(20)   NOT NULL,
    property_value       DECIMAL(12,2) NOT NULL,
    coverage_amount      DECIMAL(12,2) NOT NULL,
    deductible           DECIMAL(10,2) NOT NULL,
    acquisition_channel  VARCHAR(20)   NOT NULL,
    conversion_status    VARCHAR(25)   NOT NULL CHECK (conversion_status IN ('Bound', 'Not Taken', 'Declined - Underwriting')),
    bound_policy_id      VARCHAR(10)   UNIQUE REFERENCES policies(policy_id),
    CHECK ((conversion_status = 'Bound') = (bound_policy_id IS NOT NULL))
);

-- Grain: one row per policy per calendar month in force (within the reporting window)
CREATE TABLE monthly_exposure (
    policy_id        VARCHAR(10)   NOT NULL REFERENCES policies(policy_id),
    reporting_month  DATE          NOT NULL CHECK (EXTRACT(day FROM reporting_month) = 1),
    term_id          VARCHAR(10)   NOT NULL REFERENCES policy_terms(term_id),
    earned_premium   DECIMAL(12,2) NOT NULL CHECK (earned_premium >= 0),
    earned_exposure  DOUBLE        NOT NULL CHECK (earned_exposure > 0 AND earned_exposure <= 1.0001),
    days_in_force    INTEGER       NOT NULL CHECK (days_in_force BETWEEN 1 AND 31),
    policy_status    VARCHAR(12)   NOT NULL CHECK (policy_status IN ('Active', 'Expired', 'Cancelled')),
    PRIMARY KEY (policy_id, reporting_month)
);

-- Grain: one row per catastrophe event per state
CREATE TABLE cat_events (
    cat_event_id  VARCHAR(20)  PRIMARY KEY,
    state_code    VARCHAR(2)   NOT NULL REFERENCES states(state_code),
    peril         VARCHAR(20)  NOT NULL,
    event_date    DATE         NOT NULL,
    intensity     DOUBLE       NOT NULL
);

-- Grain: one row per reported claim, valued at the evaluation date (2025-12-31)
CREATE TABLE claims (
    claim_id              VARCHAR(12)   PRIMARY KEY,
    policy_id             VARCHAR(10)   NOT NULL REFERENCES policies(policy_id),
    term_id               VARCHAR(10)   NOT NULL REFERENCES policy_terms(term_id),
    claim_date            DATE          NOT NULL,
    report_date           DATE          NOT NULL,
    claim_type            VARCHAR(20)   NOT NULL CHECK (claim_type IN ('Wind/Hail', 'Hurricane', 'Water Damage',
                              'Fire/Lightning', 'Theft/Vandalism', 'Liability', 'Freeze', 'Other')),
    cat_event_id          VARCHAR(20)   REFERENCES cat_events(cat_event_id),
    claim_status          VARCHAR(25)   NOT NULL CHECK (claim_status IN ('Open', 'Closed', 'Closed Without Payment')),
    closed_date           DATE,
    paid_loss             DECIMAL(14,2) NOT NULL CHECK (paid_loss >= 0),
    outstanding_reserves  DECIMAL(14,2) NOT NULL CHECK (outstanding_reserves >= 0),
    incurred_loss         DECIMAL(14,2) NOT NULL CHECK (incurred_loss >= 0),
    CHECK (report_date >= claim_date),
    CHECK (ABS(incurred_loss - paid_loss - outstanding_reserves) < 0.01)
);

-- Grain: one row per claim financial transaction (reserve set/change or payment)
CREATE TABLE claim_transactions (
    transaction_id    VARCHAR(16)   PRIMARY KEY,
    claim_id          VARCHAR(12)   NOT NULL REFERENCES claims(claim_id),
    transaction_date  DATE          NOT NULL,
    transaction_type  VARCHAR(16)   NOT NULL CHECK (transaction_type IN ('RESERVE_SET', 'RESERVE_CHANGE', 'PAYMENT')),
    paid_amount       DECIMAL(14,2) NOT NULL CHECK (paid_amount >= 0),
    reserve_change    DECIMAL(14,2) NOT NULL
);
