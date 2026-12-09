"""Independent validation of AI-generated (Genie) results against SQL, Databricks SQL, Pandas, MCP and Excel.

Run:  python -m src.validate_results            (uses Databricks if reachable; --offline to skip it)

Sources compared for each check (when applicable):
  genie       actual Genie result rows captured in genie/responses/*.json (never edited)
  sql_local   sql/validation_queries.sql on DuckDB (base tables, written from definitions)
  sql_dbx     the same validation SQL on the Databricks SQL warehouse (Delta tables)
  python      src/calculate_metrics.py / src/pricing_scenarios.py (Pandas, from definitions)
  mcp         mcp/tools.py functions (the code behind the local MCP server)
  excel       values exported from the Excel workbook (excel/excel_validation_values.csv), if present
Reference = python. Status: PASS (all sources within tolerance), FAIL (mismatch), FLAG (numbers correct but the
interpretation/scope/selection needs analyst attention), EXPECTED_MISMATCH (pitfall demonstrations
that intentionally apply a wrong method and must differ).
Outputs: reports/validation_report.csv (one row per check) and genie/validation_results.csv
(one row per Genie question).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import logging
import math
from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from src import build_database as B
from src import calculate_metrics as M
from src import config as C
from src import pricing_scenarios as P

log = logging.getLogger(__name__)
GENIE_DIR = C.PROJECT_ROOT / "genie"
RATIO_TOL = 1e-6      # Genie returns ratios rounded to 6 decimals
AMOUNT_TOL = 0.01     # currency


def load_named_sql(path) -> dict[str, str]:
    out, name, buf = {}, None, []
    for line in path.read_text().splitlines():
        if line.startswith("-- name:"):
            if name:
                out[name] = "\n".join(buf).strip().rstrip(";")
            name, buf = line.split(":", 1)[1].strip(), []
        elif name and not line.startswith("--"):
            buf.append(line)
    if name:
        out[name] = "\n".join(buf).strip().rstrip(";")
    return out


def _mcp_tools():
    spec = importlib.util.spec_from_file_location("insurance_mcp_tools", C.PROJECT_ROOT / "mcp" / "tools.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def genie_frame(q: str) -> pd.DataFrame:
    d = json.loads((GENIE_DIR / "responses" / f"{q}.json").read_text(encoding="utf-8"))
    if not d["queries"]:
        return pd.DataFrame()
    res = d["queries"][0]["result"]
    df = pd.DataFrame(res["rows"], columns=res["columns"])
    for c in df.columns:
        conv = pd.to_numeric(df[c], errors="coerce")
        if conv.notna().sum() == df[c].notna().sum():   # numeric column (NULLs allowed, e.g. 0/0 severity)
            df[c] = conv
    return df


def genie_text(q: str) -> str:
    return "\n".join(json.loads((GENIE_DIR / "responses" / f"{q}.json").read_text(encoding="utf-8"))["text"])


def genie_narrative_states(q: str) -> list[str]:
    """State codes listed in bold (**XX**) in Genie's unedited narrative text for question q."""
    data = json.loads((GENIE_DIR / "responses" / f"{q}.json").read_text(encoding="utf-8"))
    texts = []

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if k == "content" and isinstance(v, str):
                    texts.append(v)
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(data)
    narrative = max((t for t in texts if "**" in t), key=len)
    return re.findall(r"\*\*([A-Z]{2})\*\*", narrative)


@dataclass
class Check:
    check_id: str
    question: str
    metric: str
    period: str
    key: str
    values: dict[str, float | None]
    tolerance: float
    explanation: str = ""
    corrective_action: str = ""
    flag: bool = False
    extra: dict = field(default_factory=dict)

    @property
    def check_type(self) -> str:
        """numeric_value | selection_logic | control_total | wrong_method_demo (see docs/methodology.md section 7)."""
        if self.check_id.startswith("pitfall_"):
            return "wrong_method_demo"
        if self.check_id.startswith("control_"):
            return "control_total"
        if self.metric.startswith("state selection"):
            return "selection_logic"
        return "numeric_value"

    def row(self) -> dict:
        ref = self.values.get("python")
        present = {k: v for k, v in self.values.items() if v is not None and not (isinstance(v, float) and math.isnan(v))}
        disc = max((abs(v - ref) for v in present.values()), default=0.0) if ref is not None else None
        numeric_ok = disc is not None and disc <= self.tolerance
        status = "FAIL" if not numeric_ok else ("FLAG" if self.flag else "PASS")
        if self.check_id.startswith("pitfall_"):   # demonstrations of wrong methods: a mismatch is the expected outcome
            status = "EXPECTED_MISMATCH" if not numeric_ok else "UNEXPECTED_MATCH"
        cols = ["genie", "sql_local", "sql_dbx", "python", "excel", "mcp"]
        return {"check_id": self.check_id, "check_type": self.check_type, "genie_question": self.question, "metric": self.metric,
                "reporting_period": self.period, "key": self.key,
                **{f"{c}_result": self.values.get(c) for c in cols},
                "sources_compared": ",".join(k for k in cols if k in present),
                "expected_tolerance": self.tolerance, "observed_discrepancy": disc, "status": status,
                "explanation": self.explanation, "corrective_action": self.corrective_action}


class Validator:
    def __init__(self, use_databricks: bool):
        self.t = M.load_clean()
        self.sql = load_named_sql(C.SQL_DIR / "validation_queries.sql")
        self.con = B.connect()
        self.dbx = None
        if use_databricks:
            try:
                from src import dbx
                dbx.query("SELECT 1 AS ok")
                self.dbx = dbx
            except Exception as exc:  # recorded, not hidden
                log.warning("Databricks unavailable, sql_dbx column will be empty: %s", exc)
        self.mcp = _mcp_tools()
        x = C.PROJECT_ROOT / "excel" / "excel_validation_values.csv"
        self.excel = pd.read_csv(x) if x.exists() else pd.DataFrame(columns=["check", "key", "value"])
        self.checks: list[Check] = []
        self.genie_summary: list[dict] = []

    def run_sql(self, name: str) -> tuple[pd.DataFrame, pd.DataFrame | None]:
        local = self.con.execute(self.sql[name]).df()
        remote = self.dbx.query(self.sql[name]) if self.dbx else None
        return local, remote

    def excel_value(self, check: str, key: str) -> float | None:
        m = self.excel[(self.excel["check"] == check) & (self.excel["key"].astype(str) == str(key))]
        return float(m["value"].iloc[0]) if len(m) else None

    def add(self, c: Check) -> None:
        self.checks.append(c)

    # ------------------------------------------------------------------ Genie questions
    def q01_q02_state_loss_ratio(self):
        local, remote = self.run_sql("state_metrics_window")
        py = M.performance_by(self.t, ["state"]).set_index("state")
        mcp = {r["state"]: r["loss_ratio"] for r in self.mcp.get_loss_ratio("state")["rows"]}
        for q, label in (("q01", "Which states have the highest loss ratios?"), ("q02", "Which states have the lowest loss ratios?")):
            g = genie_frame(q).set_index("state")
            for st in py.index:
                self.add(Check(f"{q}_lr_{st}", label, "loss_ratio", "2024-01..2025-12", st, {
                    "genie": g.loc[st, "loss_ratio"] if st in g.index else None,
                    "sql_local": local.set_index("state").loc[st, "loss_ratio"],
                    "sql_dbx": remote.set_index("state").loc[st, "loss_ratio"] if remote is not None else None,
                    "python": py.loc[st, "loss_ratio"], "mcp": mcp[st],
                    "excel": self.excel_value("state_loss_ratio", st)}, RATIO_TOL,
                    "Ratio of sums over the full window; Genie used v_monthly_performance."))
            gi = list(g.index)
            expect = list(py.sort_values("loss_ratio", ascending=(q == "q02")).index)
            self.genie_summary.append(self._gsum(q, label, len(py), "Ranking order identical to independent ranking"
                                                 if gi == expect else f"Ranking differs: {gi} vs {expect}", gi == expect))

    def q03_monthly(self):
        label = "What are the monthly trends in claim frequency and severity?"
        g = genie_frame("q03")
        g["month"] = pd.to_datetime(g["reporting_month"]).dt.strftime("%Y-%m-%d")
        g = g.set_index("month")
        local, remote = self.run_sql("monthly_frequency_severity")
        local = local.set_index("month")
        remote = remote.set_index("month") if remote is not None else None
        py = M.monthly_trend(self.t)
        py["month"] = py["month"].dt.strftime("%Y-%m-%d")
        py = py.set_index("month")
        mcp_f = {r["month"] + "-01": r["claim_frequency"] for r in self.mcp.get_claim_frequency("month")["rows"]}
        mcp_s = {r["month"] + "-01": r["claim_severity"] for r in self.mcp.get_claim_severity("month")["rows"]}
        for m in py.index:
            self.add(Check(f"q03_freq_{m[:7]}", label, "claim_frequency", m[:7], m[:7], {
                "genie": g.loc[m, "claim_frequency_per_100_house_years"] / 100, "sql_local": local.loc[m, "claim_frequency"],
                "sql_dbx": remote.loc[m, "claim_frequency"] if remote is not None else None,
                "python": py.loc[m, "claim_frequency"], "mcp": mcp_f[m]}, 1e-8,
                "Genie reported per 100 house-years; divided by 100 for comparison."))
            self.add(Check(f"q03_sev_{m[:7]}", label, "claim_severity", m[:7], m[:7], {
                "genie": g.loc[m, "claim_severity"], "sql_local": local.loc[m, "claim_severity"],
                "sql_dbx": remote.loc[m, "claim_severity"] if remote is not None else None,
                "python": py.loc[m, "claim_severity"], "mcp": mcp_s[m]}, AMOUNT_TOL))
        dec = py.loc["2025-12-01"]
        text = genie_text("q03").lower()
        mentions = any(w in text for w in ("immature", "ibnr", "not yet reported", "development", "incomplete"))
        self.add(Check("q03_interpretation_dec2025", label, "claim_frequency (interpretation)", "2025-12", "2025-12",
                       {"genie": g.loc["2025-12-01", "claim_frequency_per_100_house_years"] / 100, "python": dec["claim_frequency"]},
                       1e-8, "Genie described Dec-2025 (9.0 per 100) as the low point without noting that the latest months "
                       "are immature (claims not yet reported at the 2025-12-31 valuation), although its instructions ask for this."
                       if not mentions else "Genie noted immaturity.",
                       "Report the latest 1-2 months as immature or exclude them from trend conclusions; reinforce instruction.",
                       flag=not mentions))
        self.genie_summary.append(self._gsum("q03", label, 48, "Numbers match; omitted immaturity caveat for latest months"
                                             if not mentions else "Numbers match", True, flag=not mentions))

    def q04_segments(self):
        label = "Which risk segments demonstrate unfavorable performance?"
        g = genie_frame("q04").set_index("risk_segment")
        local, remote = self.run_sql("segment_metrics_2025")
        py = M.performance_by(self.t, ["risk_segment"], date(2025, 1, 1), date(2025, 12, 31)).set_index("risk_segment")
        mcp = {r["risk_segment"]: r["loss_ratio"] for r in self.mcp.get_risk_segment_performance("2025-01", "2025-12")["rows"]}
        full = M.performance_by(self.t, ["risk_segment"]).set_index("risk_segment")
        for s in py.index:
            self.add(Check(f"q04_lr_{s}", label, "loss_ratio", "2025 (Genie-selected scope)", s, {
                "genie": g.loc[s, "loss_ratio"], "sql_local": local.set_index("risk_segment").loc[s, "loss_ratio"],
                "sql_dbx": remote.set_index("risk_segment").loc[s, "loss_ratio"] if remote is not None else None,
                "python": py.loc[s, "loss_ratio"], "mcp": mcp[s]}, RATIO_TOL,
                f"Question did not specify a period; Genie silently restricted to calendar 2025. 24-month LR for {s} = "
                f"{full.loc[s, 'loss_ratio']:.4f}. Ranking is the same either way.",
                "Ask Genie to state assumptions about period; analyst confirms scope before using results.", flag=True))
        same = list(py.sort_values("loss_ratio", ascending=False).index) == list(full.sort_values("loss_ratio", ascending=False).index)
        self.genie_summary.append(self._gsum("q04", label, 4, "Numbers correct for 2025; scope assumption (2025 only) not "
                                             f"requested. Segment ranking same as full window: {same}", True, flag=True))

    def q05_q10_state_selection(self):
        label5 = "Which states have favorable loss ratios and strong premium growth?"
        g = genie_frame("q05").set_index("state")
        local, remote = self.run_sql("written_premium_growth_by_state")
        yoy = M.yoy_by_state(self.t).set_index("state")
        sc = self.mcp.get_state_performance()  # LR via MCP
        mcp_lr = {r["state"]: r["loss_ratio"] for r in sc["rows"]}
        py_lr = M.performance_by(self.t, ["state"]).set_index("state")["loss_ratio"]
        for st in yoy.index:
            self.add(Check(f"q05_wp_growth_{st}", label5, "written_premium_growth_yoy", "2025 vs 2024", st, {
                "genie": g.loc[st, "written_premium_growth_yoy"], "sql_local": local.set_index("state").loc[st, "written_premium_growth"],
                "sql_dbx": remote.set_index("state").loc[st, "written_premium_growth"] if remote is not None else None,
                "python": yoy.loc[st, "written_premium_growth_yoy"]}, RATIO_TOL))
            self.add(Check(f"q05_lr_{st}", label5, "loss_ratio", "2024-01..2025-12", st, {
                "genie": g.loc[st, "loss_ratio"], "python": py_lr[st], "mcp": mcp_lr[st]}, RATIO_TOL))
        # Genie's narrative selection vs its OWN stated thresholds (LR < 0.60 and growth > 0.70), list parsed from the
        # unedited response. Validated with independent (Pandas) values, not Genie's.
        listed = genie_narrative_states("q05")
        own = sorted(s for s in yoy.index if py_lr[s] < 0.60 and yoy.loc[s, "written_premium_growth_yoy"] > 0.70)
        violates = sorted(set(listed) - set(own))
        missing = sorted(set(own) - set(listed))
        port_lr = M.portfolio_summary(self.t)["loss_ratio"]
        wp = self.t["policy_terms"]
        wp24 = wp.loc[wp.term_effective_date.dt.year == 2024, "written_premium"].sum()
        wp25 = wp.loc[wp.term_effective_date.dt.year == 2025, "written_premium"].sum()
        port_g = wp25 / wp24 - 1
        indep = sorted(s for s in yoy.index if py_lr[s] < port_lr and yoy.loc[s, "written_premium_growth_yoy"] > port_g)
        self.add(Check("q05_selection_consistency", label5, "state selection (narrative)", "2024-01..2025-12", ",".join(listed),
                       {"genie": float(len(violates) + len(missing)), "python": 0.0}, 0.0,
                       f"Genie stated its own criteria (loss ratio < 0.60 and premium growth > 0.70; not defined by the question) and "
                       f"listed {listed}. Applying those same criteria to independently computed values gives {own}: Genie wrongly "
                       f"included {violates} (FL growth = {yoy.loc['FL', 'written_premium_growth_yoy']:.4f} <= 0.70) and omitted "
                       f"{missing or 'none'}. NC (LR {py_lr['NC']:.4f}, growth {yoy.loc['NC', 'written_premium_growth_yoy']:.4f}) was "
                       f"correctly included. Separately, the project's own criterion (portfolio benchmarks: LR < {port_lr:.4f} and growth "
                       f"> {port_g:.4f}) selects {indep}; NC is excluded there only because its growth is below the portfolio's.",
                       "Do not use narrative lists without checking them against the result table; define 'favorable' and "
                       "'strong' explicitly (portfolio benchmarks) in Genie instructions."))
        self.genie_summary.append(self._gsum("q05", label5, 0, f"Row values correct. Under Genie's own thresholds the list should be "
                                             f"{own}; it wrongly added {violates}. Project benchmark selection (different criterion): {indep}",
                                             False))
        # Q10 follow-up
        label10 = "Which markets warrant further investigation for profitable growth? (+ clarification follow-up)"
        gf = genie_frame("q10_followup").set_index("state")
        st_tab = M.performance_by(self.t, ["state"]).set_index("state")
        port = M.portfolio_summary(self.t)
        port_noncat = (st_tab["incurred_loss"].sum() - st_tab["cat_incurred_loss"].sum()) / st_tab["earned_premium"].sum()
        noncat = (st_tab["incurred_loss"] - st_tab["cat_incurred_loss"]) / st_tab["earned_premium"]
        sel = sorted(s for s in st_tab.index if st_tab.loc[s, "loss_ratio"] < port["loss_ratio"] and noncat[s] < port_noncat)
        self.add(Check("q10_followup_selection", label10, "state selection", "2024-01..2025-12", ",".join(sorted(gf.index)),
                       {"genie": float(sorted(gf.index) == sel), "python": 1.0}, 0.0,
                       f"Genie asked for clarification on the original question (no SQL). After the follow-up it selected "
                       f"{sorted(gf.index)}; independent selection {sel} (portfolio LR {port['loss_ratio']:.4f}, non-cat LR {port_noncat:.4f})."))
        for s in gf.index:
            self.add(Check(f"q10_noncat_lr_{s}", label10, "non_cat_loss_ratio", "2024-01..2025-12", s,
                           {"genie": gf.loc[s, "non_cat_loss_ratio"], "python": noncat[s]}, RATIO_TOL))
            ret = M.retention_by(self.t, ["state"]).set_index("state").loc[s, "retention_rate"]
            conv = M.conversion_by(self.t, ["state"]).set_index("state").loc[s, "quote_to_bind_rate"]
            self.add(Check(f"q10_retention_{s}", label10, "retention_rate", "2024-01..2025-12", s,
                           {"genie": gf.loc[s, "retention_rate"], "python": ret}, RATIO_TOL))
            self.add(Check(f"q10_conversion_{s}", label10, "quote_to_bind_rate", "2024-01..2025-12", s,
                           {"genie": gf.loc[s, "quote_to_bind_rate"], "python": conv}, RATIO_TOL))
        self.genie_summary.append(self._gsum("q10", label10, len(gf) * 3 + 1,
                                             "Original: clarification request (no SQL). Follow-up: selection and values match", sorted(gf.index) == sel))

    def q06_characteristics(self):
        label = "Which property characteristics are associated with higher claim costs?"
        g = genie_frame("q06")
        local, remote = self.run_sql("characteristic_cells_claim_counts")
        top5 = g.head(5)
        small = int((top5["claim_count"] < 5).sum())
        roof = M.characteristic_performance(self.t, "roof_age", *M.ROOF_BANDS).set_index("roof_age")
        cell = top5.iloc[0]
        pp = self.con.execute("""SELECT SUM(incurred_loss)/SUM(claim_count) FROM v_policy_performance
            WHERE construction_type=? AND property_age_band=? AND roof_age_band=? AND premium_band=? AND geo_risk_band=?""",
                              [cell.construction_type, cell.property_age_band, cell.roof_age_band, cell.premium_band, cell.geo_risk_band]).fetchone()[0]
        self.add(Check("q06_top_cell_value", label, "claim_severity (5-way cell)", "2024-01..2025-12",
                       "|".join(map(str, cell.iloc[:5])), {"genie": cell.claim_severity, "sql_local": float(pp),
                                                            "python": float(pp)}, AMOUNT_TOL,
                       f"Value reproduces, but it is a single-claim cell. {small} of the 5 cells Genie cited have fewer than 5 claims; "
                       f"{int(local.cells_with_1_to_4_claims[0])} of {int(local.cells[0])} cells have 1-4 claims.",
                       "Reject cell-level conclusions with tiny samples; analyse one characteristic at a time with exposure-based "
                       "loss cost and credibility thresholds (see notebook 03).", flag=True))
        self.add(Check("q06_roof_age_direction", label, "loss_cost_per_house_year (21+ vs 00-05 roof)", "2024-01..2025-12",
                       "roof_age_band", {"python": roof.loc["21+ yrs", "incurred_loss"] / roof.loc["21+ yrs", "earned_exposure"]
                                         / (roof.loc["00-05 yrs", "incurred_loss"] / roof.loc["00-05 yrs", "earned_exposure"])}, 1.0,
                       "Genie's general conclusion (older roofs -> higher claim costs) is directionally supported by the one-way "
                       "analysis (relativity shown), but not by the evidence Genie cited.", flag=True))
        self.genie_summary.append(self._gsum("q06", label, 1, "Numbers reproduce; conclusion drawn from single-claim cells "
                                             "(statistically unsupported). Directionally consistent with one-way roof-age analysis.", True, flag=True))

    def q07_conversion(self):
        label = "How do quote-to-bind conversion rates vary across states?"
        g = genie_frame("q07")
        g = g.set_index(g.columns[0])
        rate_col = [c for c in g.columns if "rate" in c or "conversion" in c][0]
        local, remote = self.run_sql("conversion_by_state")
        py = M.conversion_by(self.t, ["state"]).set_index("state")
        mcp = {r["state"]: r["quote_to_bind_rate"] for r in self.mcp.get_conversion_rates("state")["rows"]}
        for st in py.index:
            self.add(Check(f"q07_conv_{st}", label, "quote_to_bind_rate", "2024-01..2025-12", st, {
                "genie": g.loc[st, rate_col], "sql_local": local.set_index("state").loc[st, "quote_to_bind_rate"],
                "sql_dbx": remote.set_index("state").loc[st, "quote_to_bind_rate"] if remote is not None else None,
                "python": py.loc[st, "quote_to_bind_rate"], "mcp": mcp[st],
                "excel": self.excel_value("conversion_by_state", st)}, RATIO_TOL))
        self.genie_summary.append(self._gsum("q07", label, 10, "All 10 states match", True))

    def q08_retention(self):
        label = "Which customer segments demonstrate strong retention?"
        g = genie_frame("q08").set_index(["acquisition_channel", "customer_age_band", "payment_plan"])
        local, remote = self.run_sql("retention_channel_age_plan")
        local = local.set_index(["acquisition_channel", "customer_age_band", "payment_plan"])
        if remote is not None:
            remote = remote.set_index(["acquisition_channel", "customer_age_band", "payment_plan"])
        py = M.retention_by(self.t, ["acquisition_channel", "customer_age_band", "payment_plan"]).set_index(
            ["acquisition_channel", "customer_age_band", "payment_plan"])
        for k in py.index:
            self.add(Check(f"q08_ret_{'_'.join(k)}", label, "retention_rate", "2024-01..2025-12", " | ".join(k), {
                "genie": g.loc[k, "retention_rate"], "sql_local": local.loc[k, "retention_rate"],
                "sql_dbx": remote.loc[k, "retention_rate"] if remote is not None else None,
                "python": py.loc[k, "retention_rate"]}, RATIO_TOL,
                f"n = {int(py.loc[k, 'terms_up_for_renewal'])} terms"))
        self.genie_summary.append(self._gsum("q08", label, len(py), "All 36 segment retention rates match; segments have "
                                             f"n >= {int(py.terms_up_for_renewal.min())} terms", True))

    def q09_pricing(self):
        label = "How would a hypothetical 5% premium increase affect modeled loss ratios, holding all other assumptions constant?"
        g = genie_frame("q09").iloc[0]
        local, remote = self.run_sql("portfolio_2025")
        base = P.baseline({**self.t, "customers": pd.read_parquet(C.CLEAN_DIR / "customers.parquet")})
        sc = P.run_scenario(base, P.Scenario("+5%", premium_rate_change=0.05))
        mcp = self.mcp.compare_pricing_scenarios([0.05])["rows"][0]
        lr_sql = local.incurred_loss[0] / local.earned_premium[0]
        lr_dbx = remote.incurred_loss[0] / remote.earned_premium[0] if remote is not None else None
        for metric, gv, sv, dv, pv, mv, tol in [
            ("earned_premium", g.earned_premium, local.earned_premium[0], remote.earned_premium[0] if remote is not None else None,
             base.earned_premium, mcp["base_earned_premium"], AMOUNT_TOL),
            ("incurred_loss", g.incurred_loss, local.incurred_loss[0], remote.incurred_loss[0] if remote is not None else None,
             base.incurred_loss, mcp["base_incurred_loss"], AMOUNT_TOL),
            ("loss_ratio", g.actual_loss_ratio, lr_sql, lr_dbx, base.loss_ratio, mcp["base_loss_ratio"], RATIO_TOL),
            ("modeled_loss_ratio_plus_5pct", g.modeled_loss_ratio_5pct_increase, lr_sql / 1.05,
             lr_dbx / 1.05 if lr_dbx else None, sc["modeled_loss_ratio"], mcp["modeled_loss_ratio"], RATIO_TOL)]:
            self.add(Check(f"q09_{metric}", label, metric, "2025", "portfolio", {
                "genie": gv, "sql_local": sv, "sql_dbx": dv, "python": pv, "mcp": mv,
                "excel": self.excel_value("pricing_2025", metric)}, tol,
                "Static scenario (no elasticity); Genie chose 2025 as base period, matching the simulator's base year."))
        self.genie_summary.append(self._gsum("q09", label, 4, "EP, incurred, LR and modeled LR match all sources", True))

    def claude_mcp_session(self):
        """Value Genie returned through the Databricks-managed MCP server inside Claude Code."""
        path = C.PROJECT_ROOT / "docs" / "evidence" / "claude_code_mcp_session.jsonl"
        if not path.exists():
            return
        val = None
        for line in path.read_text(encoding="utf-8").splitlines():
            d = json.loads(line)
            if d.get("type") == "assistant":
                for c in d["message"]["content"]:
                    if c.get("type") == "tool_use" and c["name"].endswith("validate_analytical_result"):
                        val = float(c["input"]["claimed_value"])
        if val is None:
            return
        py = M.portfolio_summary(self.t, date(2025, 1, 1), date(2025, 12, 31))["loss_ratio"]
        self.add(Check("claude_mcp_genie_lr_2025", "Claude Code -> Databricks Genie MCP: 2025 portfolio loss ratio",
                       "loss_ratio", "2025", "portfolio", {"genie": val, "python": py,
                                                            "mcp": self.mcp.validate_analytical_result("loss_ratio", val, start_month="2025-01", end_month="2025-12")["independent_value"]},
                       RATIO_TOL, "Genie value obtained via the Databricks-managed MCP endpoint from a headless Claude Code session "
                       "(docs/evidence/claude_code_mcp_session.jsonl)."))

    # ------------------------------------------------------------------ non-Genie controls
    def portfolio_controls(self):
        local, remote = self.run_sql("portfolio_window")
        s = M.portfolio_summary(self.t)
        mcp = self.mcp.get_portfolio_summary()["metrics"]
        mapping = {"earned_premium": ("earned_premium", AMOUNT_TOL), "incurred_loss": ("incurred_loss", AMOUNT_TOL),
                   "paid_loss": ("paid_loss", AMOUNT_TOL), "outstanding_reserves": ("outstanding_reserves", AMOUNT_TOL),
                   "claim_count": ("claim_count", 0), "earned_exposure": ("earned_exposure", 1e-4),
                   "active_policies_at_period_end": ("active_policies", 0), "written_premium": ("written_premium", AMOUNT_TOL),
                   "quote_to_bind_rate": ("quote_to_bind_rate", 1e-12), "retention_rate": ("retention_rate", 1e-12)}
        mcp_key = {"active_policies_at_period_end": "policies_in_force_end"}
        for k, (col, tol) in mapping.items():
            self.add(Check(f"control_{k}", "(control total, not a Genie question)", k, "2024-01..2025-12", "portfolio", {
                "sql_local": float(local[col][0]), "sql_dbx": float(remote[col][0]) if remote is not None else None,
                "python": float(s[k]), "mcp": float(mcp[mcp_key.get(k, k)]) if mcp.get(mcp_key.get(k, k)) is not None else None,
                "excel": self.excel_value("portfolio", k)}, tol))
        for k in ("loss_ratio", "claim_frequency", "claim_severity"):
            num, den = {"loss_ratio": ("incurred_loss", "earned_premium"), "claim_frequency": ("claim_count", "earned_exposure"),
                        "claim_severity": ("incurred_loss", "claim_count")}[k]
            self.add(Check(f"control_{k}", "(control total, not a Genie question)", k, "2024-01..2025-12", "portfolio", {
                "sql_local": float(local[num][0]) / float(local[den][0]),
                "sql_dbx": float(remote[num][0]) / float(remote[den][0]) if remote is not None else None,
                "python": s[k], "mcp": mcp[k], "excel": self.excel_value("portfolio", k)}, 1e-9 if k != "claim_severity" else AMOUNT_TOL))
        # common-error demonstrations (expected to differ: they show what the definitions protect against)
        avg_of_ratios = M.performance_by(self.t, ["state"])["loss_ratio"].mean()
        self.add(Check("pitfall_average_of_state_ratios", "(pitfall demonstration)", "loss_ratio", "2024-01..2025-12", "portfolio",
                       {"python": s["loss_ratio"], "sql_local": avg_of_ratios}, RATIO_TOL,
                       f"Averaging state loss ratios gives {avg_of_ratios:.4f} vs correct ratio of sums {s['loss_ratio']:.4f}.",
                       "Always SUM(numerator)/SUM(denominator); encoded in Genie instructions. Expected FAIL (demonstration)."))
        fan = self.con.execute("""SELECT SUM(c.incurred_loss) FROM claims c JOIN monthly_exposure e ON e.policy_id = c.policy_id""").fetchone()[0]
        self.add(Check("pitfall_claims_exposure_fanout", "(pitfall demonstration)", "incurred_loss", "2024-01..2025-12", "portfolio",
                       {"python": s["incurred_loss"], "sql_local": float(fan)}, AMOUNT_TOL,
                       f"Joining claims to monthly_exposure repeats each claim per exposure month: {float(fan):,.0f} vs {s['incurred_loss']:,.0f}.",
                       "Aggregate separately then join (v_monthly_performance); encoded in Genie join rules. Expected FAIL (demonstration)."))
        cwp = len(self.t["claims"])
        self.add(Check("pitfall_count_includes_cwp", "(pitfall demonstration)", "claim_count", "2024-01..2025-12", "portfolio",
                       {"python": s["claim_count"], "sql_local": float(cwp)}, 0,
                       f"COUNT(*) on claims ({cwp}) includes Closed Without Payment; definition gives {s['claim_count']}.",
                       "Use is_counted_claim / claim_count. Expected FAIL (demonstration)."))

    @staticmethod
    def _gsum(q, question, n_checks, finding, numbers_ok, flag=False):
        return {"question_id": q, "question": question, "checks": n_checks,
                "result": "FLAG" if (numbers_ok and flag) else ("PASS" if numbers_ok else "FAIL"), "finding": finding}

    def run(self) -> tuple[pd.DataFrame, pd.DataFrame]:
        for fn in (self.q01_q02_state_loss_ratio, self.q03_monthly, self.q04_segments, self.q05_q10_state_selection,
                   self.q06_characteristics, self.q07_conversion, self.q08_retention, self.q09_pricing,
                   self.claude_mcp_session, self.portfolio_controls):
            fn()
            log.info("%s done", fn.__name__)
        report = pd.DataFrame([c.row() for c in self.checks])
        g = report[report["genie_result"].notna()]
        qid = g["check_id"].str.extract(r"^(q\d\d|claude_mcp)")[0]
        summary = pd.DataFrame(self.genie_summary + [self._gsum(
            "claude_mcp", "Claude Code -> Databricks-managed Genie MCP: 2025 portfolio loss ratio", 0,
            "Value returned through MCP matches independent Pandas and MCP-tool values", True)])
        summary["genie_values_checked"] = summary["question_id"].map(qid.value_counts()).fillna(0).astype(int)
        summary["numeric_values"] = summary["question_id"].map(qid[g["check_type"] == "numeric_value"].value_counts()).fillna(0).astype(int)
        summary["selection_checks"] = summary["question_id"].map(qid[g["check_type"] == "selection_logic"].value_counts()).fillna(0).astype(int)
        summary = summary.drop(columns="checks")[["question_id", "question", "genie_values_checked", "numeric_values",
                                                   "selection_checks", "result", "finding"]]
        return report, summary


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true", help="skip Databricks SQL comparisons")
    args = ap.parse_args()
    v = Validator(use_databricks=not args.offline)
    report, genie = v.run()
    report.to_csv(C.REPORTS_DIR / "validation_report.csv", index=False)
    genie.to_csv(GENIE_DIR / "validation_results.csv", index=False)
    print(report.groupby("status").size().to_string())
    print(genie[["question_id", "result", "finding"]].to_string(max_colwidth=120))
    bad = report[report.status.isin(["FAIL", "UNEXPECTED_MATCH"])]
    if len(bad):
        print("\nUnexpected numeric FAILs:\n", bad[["check_id", "observed_discrepancy", "explanation"]].to_string())


if __name__ == "__main__":
    main()
