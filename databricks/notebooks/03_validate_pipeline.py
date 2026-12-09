# Databricks notebook source
# MAGIC %md
# MAGIC # 03 — Validate the Databricks load against the local pipeline
# MAGIC
# MAGIC Compares row counts and control totals in Delta against the expected values computed locally
# MAGIC (uploaded as `config/expected_controls.json`), checks primary-key uniqueness and foreign-key
# MAGIC orphans (UC PK/FK constraints are informational, so they must be tested), and appends results to
# MAGIC `pipeline_validation_log`. The task fails if any check fails.

# COMMAND ----------

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "hoins_risk_analytics")
CATALOG = dbutils.widgets.get("catalog")
SCHEMA = dbutils.widgets.get("schema")
LANDING = f"/Volumes/{CATALOG}/{SCHEMA}/landing"

import json, datetime
spark.sql(f"USE CATALOG {CATALOG}")
spark.sql(f"USE SCHEMA {SCHEMA}")
meta = json.loads(dbutils.fs.head(f"{LANDING}/config/schema_metadata.json", 1_000_000))
expected = json.loads(dbutils.fs.head(f"{LANDING}/config/expected_controls.json", 1_000_000))
run_ts = datetime.datetime.utcnow().isoformat(timespec="seconds")
results = []

def record(check, expected_value, actual_value, tol=0.0):
    ok = abs(float(actual_value) - float(expected_value)) <= tol
    results.append((run_ts, check, float(expected_value), float(actual_value), "PASS" if ok else "FAIL"))

for t, n in expected["row_counts"].items():
    record(f"row_count:{t}", n, spark.table(t).count())
for t, pk in meta["primary_keys"].items():
    dupes = spark.sql(f"SELECT COUNT(*) FROM (SELECT {', '.join(pk)} FROM {t} GROUP BY {', '.join(pk)} HAVING COUNT(*) > 1)").first()[0]
    record(f"pk_unique:{t}", 0, dupes)
for child, ccol, parent, pcol in meta["foreign_keys"]:
    orphans = spark.sql(f"SELECT COUNT(*) FROM {child} c LEFT ANTI JOIN {parent} p ON c.{ccol} = p.{pcol} WHERE c.{ccol} IS NOT NULL").first()[0]
    record(f"fk_orphans:{child}.{ccol}", 0, orphans)
for name, sql in expected["control_totals_sql"].items():
    record(f"control_total:{name}", expected["control_totals"][name], spark.sql(sql).first()[0], tol=0.01)

df = spark.createDataFrame(results, "run_ts string, check string, expected double, actual double, status string")
df.write.format("delta").mode("append").saveAsTable("pipeline_validation_log")
display(df)
failed = [r for r in results if r[4] == "FAIL"]
if failed:
    raise Exception(f"{len(failed)} validation checks failed: {failed[:5]}")
dbutils.notebook.exit(json.dumps({"checks": len(results), "failed": 0}))
