# Databricks notebook source
# MAGIC %md
# MAGIC # 01 — Ingest synthetic insurance data into Delta tables (PySpark)
# MAGIC
# MAGIC Reads cleaned Parquet files from the Unity Catalog volume `landing`, enforces an explicit schema,
# MAGIC writes managed Delta tables, then applies Unity Catalog comments, informational PK/FK constraints
# MAGIC and enforced CHECK constraints. All data is synthetic.

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "hoins_risk_analytics")
CATALOG = dbutils.widgets.get("catalog")
SCHEMA = dbutils.widgets.get("schema")
LANDING = f"/Volumes/{CATALOG}/{SCHEMA}/landing"

import json
from pyspark.sql import functions as F
from pyspark.sql.types import DecimalType

spark.sql(f"USE CATALOG {CATALOG}")
spark.sql(f"USE SCHEMA {SCHEMA}")
meta = json.loads(dbutils.fs.head(f"{LANDING}/config/schema_metadata.json", 1_000_000))
print("tables:", list(meta["tables"]))

# COMMAND ----------

# Explicit types: money as DECIMAL(14,2), dates as DATE, integers as INT.
MONEY = {"annual_premium", "written_premium", "quoted_premium", "earned_premium", "paid_loss",
         "outstanding_reserves", "incurred_loss", "paid_amount", "reserve_change", "property_value",
         "coverage_amount", "deductible"}
DATES = {"original_inception_date", "policy_effective_date", "policy_expiration_date", "cancel_date",
         "term_effective_date", "term_expiration_date", "quote_date", "reporting_month", "event_date",
         "claim_date", "report_date", "closed_date", "transaction_date", "customer_since"}
INTS = {"property_age", "year_built", "roof_age", "square_feet", "geographic_risk_score", "term_number",
        "days_in_force"}

def typed(df):
    for c in df.columns:
        if c in MONEY:
            df = df.withColumn(c, F.col(c).cast(DecimalType(14, 2)))
        elif c in DATES:
            df = df.withColumn(c, F.to_date(F.col(c)))
        elif c in INTS:
            df = df.withColumn(c, F.col(c).cast("int"))
    return df

# Drop children before parents so FK constraints never block a rebuild.
for t in reversed(meta["load_order"]):
    spark.sql(f"DROP TABLE IF EXISTS {t}")

# COMMAND ----------

counts = {}
for t in meta["load_order"]:
    cols = list(meta["tables"][t]["columns"])
    df = typed(spark.read.parquet(f"{LANDING}/{t}.parquet")).select(*cols)
    df.write.format("delta").mode("overwrite").saveAsTable(t)
    counts[t] = spark.table(t).count()
    print(f"{t:20s} {counts[t]:>9,}")

# COMMAND ----------

def q(s: str) -> str:
    return s.replace("'", "\\'")

for t, m in meta["tables"].items():
    spark.sql(f"COMMENT ON TABLE {t} IS '{q(m['description'] + ' Grain: ' + m['grain'])}'")
    for c, d in m["columns"].items():
        spark.sql(f"ALTER TABLE {t} ALTER COLUMN {c} COMMENT '{q(d)}'")

for t, pk in meta["primary_keys"].items():
    for c in pk:
        spark.sql(f"ALTER TABLE {t} ALTER COLUMN {c} SET NOT NULL")
    spark.sql(f"ALTER TABLE {t} ADD CONSTRAINT pk_{t} PRIMARY KEY ({', '.join(pk)})")

for i, (child, ccol, parent, pcol) in enumerate(meta["foreign_keys"]):
    spark.sql(f"ALTER TABLE {child} ADD CONSTRAINT fk_{child}_{ccol}_{i} FOREIGN KEY ({ccol}) REFERENCES {parent}({pcol})")

# Enforced CHECK constraints (Delta rejects future writes that violate them)
for t, name, expr in meta["check_constraints"]:
    spark.sql(f"ALTER TABLE {t} ADD CONSTRAINT {name} CHECK ({expr})")
print("comments, PK/FK and CHECK constraints applied")

# COMMAND ----------

dbutils.notebook.exit(json.dumps(counts))
