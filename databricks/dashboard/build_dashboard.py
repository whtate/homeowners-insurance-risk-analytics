"""Create or update the Databricks AI/BI (Lakeview) dashboard for this project.

Run:  python databricks/dashboard/build_dashboard.py            # create/update + publish
      python databricks/dashboard/build_dashboard.py --verify   # also execute every widget query on the warehouse

The definition is written to hoins_risk_analytics.lvdash.json (the same format as a dashboard exported from the
workspace), following the structure of Databricks' published bundle example. All ratio widgets use ratio-of-sums
expressions (e.g. SUM(incurred_loss) / SUM(earned_premium)), so they stay correct when filters narrow the data.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.append(str(ROOT))

from databricks.sdk import WorkspaceClient  # noqa: E402
from databricks.sdk.service.dashboards import Dashboard  # noqa: E402

from src import dbx  # noqa: E402

PROFILE = dbx.PROFILE   # resolved by src.settings.databricks_profile()
FQ = f"{dbx.CATALOG}.{dbx.SCHEMA}"
NAME = "Homeowners Insurance Risk Analytics (Synthetic)"
OUT_JSON = HERE / "hoins_risk_analytics.lvdash.json"
ID_FILE = HERE / "dashboard_id.txt"
BLUE, ORANGE = "#257DE0", "#F47230"

DATASETS = {
    "monthly": ("Monthly performance (month x state x segment)",
                f"SELECT reporting_month, state, risk_segment, earned_premium, earned_exposure, claim_count, incurred_loss, "
                f"cat_incurred_loss FROM {FQ}.v_monthly_performance"),
    "renewals": ("Renewal decisions", f"SELECT term_expiration_date, state, risk_segment, payment_plan, customer_age_band, "
                 f"acquisition_channel, is_renewed FROM {FQ}.v_renewal_outcomes"),
    "quotes": ("Quotes", f"SELECT quote_date, state, risk_segment, acquisition_channel, is_bound FROM {FQ}.v_quote_conversion"),
    "scorecard": ("State scorecard (24 months)",
                  f"SELECT state, ROUND(earned_premium, 0) AS earned_premium, ROUND(100 * loss_ratio, 1) AS loss_ratio_pct, "
                  f"ROUND(100 * non_cat_loss_ratio, 1) AS non_cat_loss_ratio_pct, ROUND(100 * claim_frequency, 1) AS frequency_per_100, "
                  f"ROUND(claim_severity, 0) AS claim_severity, ROUND(100 * written_premium_growth_yoy, 1) AS wp_growth_pct, "
                  f"ROUND(100 * quote_to_bind_rate, 1) AS quote_to_bind_pct, ROUND(100 * retention_rate, 1) AS retention_pct "
                  f"FROM {FQ}.v_state_scorecard ORDER BY loss_ratio DESC"),
}
LR = "ROUND(100 * SUM(`incurred_loss`) / SUM(`earned_premium`), 1)"
FREQ = "ROUND(100 * SUM(`claim_count`) / SUM(`earned_exposure`), 1)"


def field(name: str, expr: str) -> dict:
    return {"name": name, "expression": expr}


def q(dataset: str, fields: list[dict], disaggregated: bool = False, name: str = "main_query") -> dict:
    return {"name": name, "query": {"datasetName": dataset, "disaggregated": disaggregated, "fields": fields}}


def pos(x, y, w, h):
    return {"x": x, "y": y, "width": w, "height": h}


def textbox(name, md, p):
    return {"position": p, "widget": {"name": name, "textbox_spec": md}}


def counter(name, title, dataset, expr, p):
    return {"position": p, "widget": {"name": name, "queries": [q(dataset, [field("value", expr)])],
            "spec": {"version": 2, "widgetType": "counter", "frame": {"showTitle": True, "title": title},
                     "encodings": {"value": {"fieldName": "value", "displayName": title}}}}}


def bar(name, title, dataset, xcol, yexpr, ytitle, p, color=BLUE, sort_desc=False):
    x = {"fieldName": xcol, "displayName": xcol, "scale": {"type": "categorical"}, "axis": {"title": xcol}}
    if sort_desc:
        x["scale"]["sort"] = {"by": "y-reversed"}
    return {"position": p, "widget": {"name": name, "queries": [q(dataset, [field(xcol, f"`{xcol}`"), field("y", yexpr)])],
            "spec": {"version": 3, "widgetType": "bar", "frame": {"showTitle": True, "title": title},
                     "mark": {"colors": [color]},
                     "encodings": {"x": x, "y": {"fieldName": "y", "displayName": ytitle, "scale": {"type": "quantitative"},
                                                 "axis": {"title": ytitle}},
                                   "label": {"show": True}}}}}


def line(name, title, dataset, datecol, yexpr, ytitle, p, color=BLUE):
    xname = f"monthly({datecol})"
    return {"position": p, "widget": {"name": name, "queries": [q(dataset, [field(xname, f'DATE_TRUNC("MONTH", `{datecol}`)'),
                                                                          field("y", yexpr)])],
            "spec": {"version": 3, "widgetType": "line", "frame": {"showTitle": True, "title": title},
                     "mark": {"colors": [color]},
                     "encodings": {"x": {"fieldName": xname, "displayName": "Month", "scale": {"type": "temporal"},
                                         "axis": {"title": "Month"}},
                                   "y": {"fieldName": "y", "displayName": ytitle, "scale": {"type": "quantitative"},
                                         "axis": {"title": ytitle}}}}}}


def multi_filter(name, title, col, datasets, p):
    queries = [q(d, [field(col, f"`{col}`")], name=f"filter_{col}_{d}") for d in datasets]
    return {"position": p, "widget": {"name": name, "queries": queries,
            "spec": {"version": 2, "widgetType": "filter-multi-select", "frame": {"showTitle": True, "title": title},
                     "encodings": {"fields": [{"fieldName": col, "displayName": col, "queryName": f"filter_{col}_{d}"}
                                              for d in datasets]}}}}


def table(name, title, dataset, cols, p):
    columns = []
    for i, (c, disp, typ) in enumerate(cols):
        columns.append({"fieldName": c, "displayName": disp, "title": disp, "type": typ, "visible": True, "order": 100000 + i,
                        "displayAs": "string" if typ == "string" else "number",
                        "alignContent": "left" if typ == "string" else "right",
                        **({} if typ == "string" else {"numberFormat": "#,##0.0" if typ == "float" else "#,##0"})})
    return {"position": p, "widget": {"name": name, "queries": [q(dataset, [field(c, f"`{c}`") for c, _, _ in cols], True)],
            "spec": {"version": 1, "widgetType": "table", "frame": {"showTitle": True, "title": title},
                     "encodings": {"columns": columns}, "condensed": True, "itemsPerPage": 25, "withRowNumber": False}}}


def definition() -> dict:
    lay = [
        textbox("hdr", "# Homeowners Insurance Risk Analytics\n**Synthetic data** generated for a portfolio project - not real "
                       "policyholder, company or market data. Accident-period losses valued 2025-12-31 (case incurred, no IBNR). "
                       "Nov-Dec 2025 are immature.", pos(0, 0, 6, 2)),
        multi_filter("f_state", "State", "state", ["monthly", "renewals", "quotes", "scorecard"], pos(0, 2, 3, 1)),
        multi_filter("f_segment", "Risk segment", "risk_segment", ["monthly", "renewals", "quotes"], pos(3, 2, 3, 1)),
        counter("c_ep", "Earned premium ($M)", "monthly", "ROUND(SUM(`earned_premium`) / 1e6, 2)", pos(0, 3, 1, 2)),
        counter("c_il", "Incurred losses ($M)", "monthly", "ROUND(SUM(`incurred_loss`) / 1e6, 2)", pos(1, 3, 1, 2)),
        counter("c_lr", "Loss ratio (%)", "monthly", LR, pos(2, 3, 1, 2)),
        counter("c_freq", "Claims per 100 house-years", "monthly", FREQ, pos(3, 3, 1, 2)),
        counter("c_conv", "Quote-to-bind (%)", "quotes", "ROUND(100 * SUM(`is_bound`) / COUNT(`*`), 1)", pos(4, 3, 1, 2)),
        counter("c_ret", "Retention (%)", "renewals", "ROUND(100 * SUM(`is_renewed`) / COUNT(`*`), 1)", pos(5, 3, 1, 2)),
        bar("b_lr_state", "Loss ratio by state (%) - incurred / earned premium", "monthly", "state", LR, "Loss ratio (%)",
            pos(0, 5, 3, 6), sort_desc=True),
        bar("b_lr_seg", "Loss ratio by underwriting tier (%)", "monthly", "risk_segment", LR, "Loss ratio (%)", pos(3, 5, 3, 6)),
        line("l_lr", "Monthly loss ratio (%) - catastrophe months spike", "monthly", "reporting_month", LR, "Loss ratio (%)",
             pos(0, 11, 3, 6)),
        line("l_freq", "Monthly claim frequency (per 100 house-years)", "monthly", "reporting_month", FREQ, "Claims per 100",
             pos(3, 11, 3, 6), color=ORANGE),
        bar("b_conv", "Quote-to-bind rate by state (%)", "quotes", "state", "ROUND(100 * SUM(`is_bound`) / COUNT(`*`), 1)",
            "Quote-to-bind (%)", pos(0, 17, 3, 6), sort_desc=True),
        bar("b_ret", "Retention by payment plan (%)", "renewals", "payment_plan",
            "ROUND(100 * SUM(`is_renewed`) / COUNT(`*`), 1)", "Retention (%)", pos(3, 17, 3, 6)),
        table("t_score", "State scorecard (24 months; growth = 2025 vs 2024 written premium)", "scorecard",
              [("state", "State", "string"), ("earned_premium", "Earned premium", "integer"), ("loss_ratio_pct", "Loss ratio %", "float"),
               ("non_cat_loss_ratio_pct", "Non-cat LR %", "float"), ("frequency_per_100", "Freq /100", "float"),
               ("claim_severity", "Severity", "integer"), ("wp_growth_pct", "WP growth %", "float"),
               ("quote_to_bind_pct", "Quote-to-bind %", "float"), ("retention_pct", "Retention %", "float")], pos(0, 23, 6, 7)),
        textbox("notes", "**Definitions.** Loss ratio = incurred / earned premium. Frequency = claims excluding Closed Without "
                         "Payment / earned house-years. Retention = renewed / renewal decisions. All ratios are ratios of sums. "
                         "Premium minus losses is not underwriting profit (expenses are not modeled). "
                         "Source: `workspace.hoins_risk_analytics` views; validated in `reports/validation_report.csv`.",
                pos(0, 30, 6, 2)),
    ]
    return {"datasets": [{"name": k, "displayName": d, "queryLines": [s]} for k, (d, s) in DATASETS.items()],
            "pages": [{"name": "portfolio", "displayName": "Portfolio overview", "layout": lay}]}


def widget_sql(defn: dict) -> list[tuple[str, str]]:
    """Equivalent SQL for each non-filter widget: what the dashboard asks the warehouse to compute (unfiltered)."""
    ds = {d["name"]: "".join(d["queryLines"]) for d in defn["datasets"]}
    def plain(expr: str) -> str:   # dashboard field syntax -> plain SQL
        return expr.replace("COUNT(`*`)", "COUNT(*)").replace(chr(34), chr(39))

    out = []
    for item in defn["pages"][0]["layout"]:
        w = item["widget"]
        if "queries" not in w or w["spec"]["widgetType"].startswith("filter"):
            continue
        qq = w["queries"][0]["query"]
        sel = ", ".join(f'{plain(f["expression"])} AS `{f["name"]}`' for f in qq["fields"])
        aggregate = not qq["disaggregated"] and any("(" in f["expression"] and "DATE_TRUNC" not in f["expression"] for f in qq["fields"])
        dims = [plain(f["expression"]) for f in qq["fields"]
                if "SUM(" not in f["expression"] and "COUNT(" not in f["expression"]]
        group = f" GROUP BY {', '.join(dims)}" if aggregate and dims else ""
        out.append((w["name"], f"SELECT {sel} FROM ({ds[qq['datasetName']]}) d{group}"))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    defn = definition()
    OUT_JSON.write_text(json.dumps(defn, indent=2), encoding="utf-8")
    w = WorkspaceClient(profile=PROFILE)
    wh = dbx.warehouse_id()
    parent = f"/Workspace/Users/{w.current_user.me().user_name}/hoins_risk_analytics"
    body = Dashboard(display_name=NAME, serialized_dashboard=json.dumps(defn), warehouse_id=wh, parent_path=parent)
    if ID_FILE.exists():
        did = ID_FILE.read_text().strip()
        d = w.lakeview.update(did, Dashboard(display_name=NAME, serialized_dashboard=json.dumps(defn), warehouse_id=wh))
    else:
        d = w.lakeview.create(body)
        ID_FILE.write_text(d.dashboard_id)
    w.lakeview.publish(d.dashboard_id, embed_credentials=False, warehouse_id=wh)
    stored = json.loads(w.lakeview.get(d.dashboard_id).serialized_dashboard)
    print(f"dashboard {d.dashboard_id}: lifecycle={d.lifecycle_state}, published; stored widgets="
          f"{len(stored['pages'][0]['layout'])}, datasets={len(stored['datasets'])}")
    if args.verify:
        for name, sql in widget_sql(defn):
            df = dbx.query(sql)
            print(f"  {name:12s} rows={len(df):3d}  first={df.iloc[0].to_dict() if len(df) else None}")


if __name__ == "__main__":
    main()
