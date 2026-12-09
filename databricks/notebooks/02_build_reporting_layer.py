# Databricks notebook source
# MAGIC %md
# MAGIC # 02 — Build the reporting layer (analytical views + gold tables)
# MAGIC
# MAGIC Executes `sql/analytical_views.sql` (the same file used locally with DuckDB) and materializes
# MAGIC two small gold Delta tables used by the dashboard. Also performs a PySpark transformation:
# MAGIC a monthly state KPI table with rolling 3-month loss ratio computed with window functions.

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "hoins_risk_analytics")
CATALOG = dbutils.widgets.get("catalog")
SCHEMA = dbutils.widgets.get("schema")
LANDING = f"/Volumes/{CATALOG}/{SCHEMA}/landing"

import json, re
from pyspark.sql import functions as F, Window

spark.sql(f"USE CATALOG {CATALOG}")
spark.sql(f"USE SCHEMA {SCHEMA}")

sql_text = dbutils.fs.head(f"{LANDING}/config/analytical_views.sql", 1_000_000)
statements = [s.strip() for s in re.sub(r"--[^\n]*", "", sql_text).split(";") if s.strip()]
for s in statements:
    spark.sql(s)
    print("ok:", s.split("AS")[0].strip()[:80])

meta = json.loads(dbutils.fs.head(f"{LANDING}/config/schema_metadata.json", 1_000_000))
for v, m in meta["views"].items():
    spark.sql(f"COMMENT ON TABLE {v} IS '{(m['description'] + ' Grain: ' + m['grain']).replace(chr(39), chr(92) + chr(39))}'")

# COMMAND ----------

# Gold table 1: monthly state KPIs with rolling 3-month loss ratio (PySpark window functions).
mp = spark.table("v_monthly_performance")
monthly_state = (mp.groupBy("reporting_month", "state")
                   .agg(*[F.sum(c).alias(c) for c in ["earned_premium", "earned_exposure", "policies_in_force_month_end",
                                                       "claim_count", "incurred_loss", "cat_incurred_loss"]]))
w3 = Window.partitionBy("state").orderBy("reporting_month").rowsBetween(-2, 0)
monthly_state = (monthly_state
    .withColumn("loss_ratio", F.col("incurred_loss") / F.nullif(F.col("earned_premium"), F.lit(0)))
    .withColumn("claim_frequency", F.col("claim_count") / F.nullif(F.col("earned_exposure"), F.lit(0)))
    .withColumn("claim_severity", F.col("incurred_loss") / F.nullif(F.col("claim_count"), F.lit(0)))
    .withColumn("rolling_3m_loss_ratio", F.sum("incurred_loss").over(w3) / F.sum("earned_premium").over(w3)))
monthly_state.write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable("gold_monthly_state_kpis")
spark.sql("COMMENT ON TABLE gold_monthly_state_kpis IS 'Gold: monthly KPIs by state incl. rolling 3-month loss ratio (ratio of sums). Grain: reporting_month x state.'")

# Gold table 2: pricing scenario grid (simplified, NOT actuarial; see docs/methodology.md)
spark.sql("""
CREATE OR REPLACE TABLE gold_pricing_scenarios AS
WITH base AS (
  SELECT state, SUM(earned_premium) AS earned_premium, SUM(incurred_loss) AS incurred_loss
  FROM v_monthly_performance WHERE reporting_month >= DATE '2025-01-01' GROUP BY state
), scen AS (
  SELECT * FROM VALUES (-0.05, '5% decrease'), (0.0, 'Current'), (0.05, '5% increase'),
                       (0.10, '10% increase'), (0.15, '15% increase') AS s(rate_change, scenario)
)
SELECT b.state, s.scenario, s.rate_change,
       b.earned_premium AS base_earned_premium, b.incurred_loss AS base_incurred_loss,
       b.earned_premium * (1 + s.rate_change) AS modeled_earned_premium,
       b.incurred_loss / (b.earned_premium * (1 + s.rate_change)) AS modeled_loss_ratio
FROM base b CROSS JOIN scen s
""")
spark.sql("COMMENT ON TABLE gold_pricing_scenarios IS 'Gold: static rate-change scenarios on 2025 accident-year experience, holding exposure and losses constant (no elasticity). Grain: state x scenario.'")
print(spark.table("gold_monthly_state_kpis").count(), spark.table("gold_pricing_scenarios").count())
