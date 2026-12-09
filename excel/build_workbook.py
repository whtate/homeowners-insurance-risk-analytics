"""Build excel/homeowners_risk_analytics.xlsm with Excel itself (COM automation, Windows + desktop Excel).

Run:  python -m src.export_excel_feed  &&  python excel/build_workbook.py

What gets built (all inside Excel - Python only issues the automation calls):
  Power Query (M)   9 queries: a DataFolder parameter, a CSV loader function, staging joins, and Group By
                    aggregations of the raw-grain CSVs (325k exposure rows, 100k quotes, 41k terms, 5k claims)
  Tables            Performance (month x state x segment), Claims, QuoteSummary, RenewalSummary, WrittenPremium
  Formulas          Metrics sheet: portfolio KPIs (24m / 2024 / 2025) and a state scorecard via SUMIFS/COUNTIFS
  Scenario          Pricing sheet: input cell for premium change, 2025 base, scenario table
  PivotTables       loss ratio by state x year (calculated field = ratio of sums) and claims by type x year
  Chart             loss ratio by state
  VBA               excel/vba/InsuranceTools.bas imported; RunAll executed (refresh, highlight, export)
Output also: excel/excel_validation_values.csv (read by src/validate_results.py).
"""
from __future__ import annotations

import re
import shutil
import sys
import time
import zipfile
from pathlib import Path

import win32com.client as win32

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "excel" / "homeowners_risk_analytics.xlsm"
BAS = ROOT / "excel" / "vba" / "InsuranceTools.bas"
FEED = ROOT / "data" / "excel_feed"
PLACEHOLDER = "SET_BY_RefreshAll_MACRO"
PARAM_META = ' meta [IsParameterQuery=true, Type="Text", IsParameterQueryRequired=true]'
STATES = ["AL", "AZ", "FL", "GA", "LA", "MS", "NC", "SC", "TN", "TX"]
BLUE, ORANGE, INK = 0xE07D25, 0x3072F4, 0x1A1A1A   # BGR for Excel: #257de0, #f47230

# ------------------------------------------------------------------ Power Query (M)
Q = {}
Q["fnLoadCsv"] = r'''(fileName as text, types as list) as table =>
let
    Source = Csv.Document(File.Contents(DataFolder & fileName), [Delimiter = ",", Encoding = 65001, QuoteStyle = QuoteStyle.Csv]),
    Promoted = Table.PromoteHeaders(Source, [PromoteAllScalars = true]),
    Typed = Table.TransformColumnTypes(Promoted, types, "en-US")
in
    Typed'''
# Raw queries: each touches exactly one file (Power Query's privacy firewall forbids a query that both reads a
# data source and references other queries). Combining queries below reference only these.
Q["rawPolicies"] = 'fnLoadCsv("policies.csv", {{"policy_id", type text}, {"customer_id", type text}, {"state", type text}, {"risk_segment", type text}})'
Q["rawCustomers"] = 'fnLoadCsv("customers.csv", {{"customer_id", type text}, {"payment_plan", type text}, {"customer_age_band", type text}})'
Q["rawClaims"] = 'fnLoadCsv("claims.csv", {{"claim_id", type text}, {"policy_id", type text}, {"claim_date", type date}, {"claim_type", type text}, {"claim_status", type text}, {"paid_loss", type number}, {"outstanding_reserves", type number}, {"incurred_loss", type number}, {"cat_event_id", type text}})'
Q["rawExposure"] = 'fnLoadCsv("monthly_exposure.csv", {{"policy_id", type text}, {"reporting_month", type date}, {"earned_premium", type number}, {"earned_exposure", type number}, {"policy_status", type text}})'
Q["rawQuotes"] = 'fnLoadCsv("quotes.csv", {{"quote_id", type text}, {"quote_date", type date}, {"state", type text}, {"acquisition_channel", type text}, {"risk_segment", type text}, {"conversion_status", type text}})'
Q["rawTerms"] = 'fnLoadCsv("policy_terms.csv", {{"term_id", type text}, {"policy_id", type text}, {"term_effective_date", type date}, {"term_expiration_date", type date}, {"written_premium", type number}, {"renewal_outcome", type text}})'
Q["stgPolicies"] = r'''let
    P = rawPolicies,
    C = rawCustomers,
    J = Table.NestedJoin(P, {"customer_id"}, C, {"customer_id"}, "c", JoinKind.LeftOuter),
    X = Table.ExpandTableColumn(J, "c", {"payment_plan", "customer_age_band"}),
    Out = Table.Buffer(Table.SelectColumns(X, {"policy_id", "state", "risk_segment", "payment_plan", "customer_age_band"}))
in
    Out'''
Q["Claims"] = r'''// One row per claim (accident-period, valued 2025-12-31) with policy attributes and flags
let
    Src = rawClaims,
    J = Table.NestedJoin(Src, {"policy_id"}, stgPolicies, {"policy_id"}, "p", JoinKind.LeftOuter),
    X = Table.ExpandTableColumn(J, "p", {"state", "risk_segment"}),
    AddMonth = Table.AddColumn(X, "accident_month", each Date.StartOfMonth([claim_date]), type date),
    AddYear = Table.AddColumn(AddMonth, "accident_year", each Date.Year([claim_date]), Int64.Type),
    // Closed Without Payment claims are excluded from claim counts
    AddCounted = Table.AddColumn(AddYear, "is_counted", each if [claim_status] = "Closed Without Payment" then 0 else 1, Int64.Type),
    AddCat = Table.AddColumn(AddCounted, "cat_incurred", each if [cat_event_id] = null or [cat_event_id] = "" then 0 else [incurred_loss], type number),
    Out = Table.RemoveColumns(AddCat, {"cat_event_id"})
in
    Out'''
Q["Performance"] = r'''// Month x state x segment. Premium/exposure and losses are aggregated SEPARATELY, then combined
// (union + group) - never by joining claims to exposure rows, which would repeat each claim once per month.
let
    E = rawExposure,
    EJ = Table.NestedJoin(E, {"policy_id"}, stgPolicies, {"policy_id"}, "p", JoinKind.LeftOuter),
    EX = Table.ExpandTableColumn(EJ, "p", {"state", "risk_segment"}),
    EG = Table.Group(EX, {"reporting_month", "state", "risk_segment"}, {
            {"earned_premium", each List.Sum([earned_premium]), type number},
            {"earned_exposure", each List.Sum([earned_exposure]), type number},
            {"policies_in_force", each List.Count(List.Select([policy_status], each _ = "Active")), Int64.Type}}),
    CG = Table.Group(Claims, {"accident_month", "state", "risk_segment"}, {
            {"claim_count", each List.Sum([is_counted]), Int64.Type},
            {"incurred_loss", each List.Sum([incurred_loss]), type number},
            {"cat_incurred_loss", each List.Sum([cat_incurred]), type number}}),
    CR = Table.RenameColumns(CG, {{"accident_month", "reporting_month"}}),
    U = Table.Combine({EG, CR}),
    G = Table.Group(U, {"reporting_month", "state", "risk_segment"}, {
            {"earned_premium", each List.Sum([earned_premium]) ?? 0, type number},
            {"earned_exposure", each List.Sum([earned_exposure]) ?? 0, type number},
            {"policies_in_force", each List.Sum([policies_in_force]) ?? 0, Int64.Type},
            {"claim_count", each List.Sum([claim_count]) ?? 0, Int64.Type},
            {"incurred_loss", each List.Sum([incurred_loss]) ?? 0, type number},
            {"cat_incurred_loss", each List.Sum([cat_incurred_loss]) ?? 0, type number}}),
    AddYear = Table.AddColumn(G, "year", each Date.Year([reporting_month]), Int64.Type),
    Sorted = Table.Sort(AddYear, {{"reporting_month", Order.Ascending}, {"state", Order.Ascending}, {"risk_segment", Order.Ascending}})
in
    Sorted'''
Q["QuoteSummary"] = r'''let
    Src = rawQuotes,
    AddYear = Table.AddColumn(Src, "quote_year", each Date.Year([quote_date]), Int64.Type),
    G = Table.Group(AddYear, {"quote_year", "state", "acquisition_channel"}, {
            {"quotes", each Table.RowCount(_), Int64.Type},
            {"bound", each List.Count(List.Select([conversion_status], each _ = "Bound")), Int64.Type}})
in
    G'''
Q["RenewalSummary"] = r'''// Renewal decisions: terms expiring in the window with outcome Renewed / Customer Non-Renewed / Company Non-Renewed
let
    Src = rawTerms,
    Decisions = Table.SelectRows(Src, each List.Contains({"Renewed", "Customer Non-Renewed", "Company Non-Renewed"}, [renewal_outcome])
                 and [term_expiration_date] >= #date(2024, 1, 1) and [term_expiration_date] <= #date(2025, 12, 31)),
    J = Table.NestedJoin(Decisions, {"policy_id"}, stgPolicies, {"policy_id"}, "p", JoinKind.LeftOuter),
    X = Table.ExpandTableColumn(J, "p", {"state", "payment_plan", "customer_age_band"}),
    AddYear = Table.AddColumn(X, "expiration_year", each Date.Year([term_expiration_date]), Int64.Type),
    G = Table.Group(AddYear, {"expiration_year", "state", "payment_plan", "customer_age_band"}, {
            {"decisions", each Table.RowCount(_), Int64.Type},
            {"renewed", each List.Count(List.Select([renewal_outcome], each _ = "Renewed")), Int64.Type}})
in
    G'''
Q["WrittenPremium"] = r'''// Written premium by term effective year (window only)
let
    Src = rawTerms,
    InWindow = Table.SelectRows(Src, each [term_effective_date] >= #date(2024, 1, 1) and [term_effective_date] <= #date(2025, 12, 31)),
    J = Table.NestedJoin(InWindow, {"policy_id"}, stgPolicies, {"policy_id"}, "p", JoinKind.LeftOuter),
    X = Table.ExpandTableColumn(J, "p", {"state"}),
    AddYear = Table.AddColumn(X, "effective_year", each Date.Year([term_effective_date]), Int64.Type),
    G = Table.Group(AddYear, {"effective_year", "state"}, {
            {"terms", each Table.RowCount(_), Int64.Type},
            {"written_premium", each List.Sum([written_premium]), type number}})
in
    G'''
LOADED = ["Performance", "Claims", "QuoteSummary", "RenewalSummary", "WrittenPremium"]


def load_query(ws, name: str):
    lo = ws.ListObjects.Add(0, f"OLEDB;Provider=Microsoft.Mashup.OleDb.1;Data Source=$Workbook$;Location={name};Extended Properties=\"\"",
                            None, 1, ws.Range("A1"))
    lo.QueryTable.CommandType = 2
    lo.QueryTable.CommandText = f"SELECT * FROM [{name}]"
    lo.QueryTable.BackgroundQuery = False
    lo.QueryTable.Refresh(False)
    lo.Name = name
    lo.TableStyle = "TableStyleLight1"
    return lo


def add_sheet(wb, name: str):
    ws = wb.Worksheets.Add(None, wb.Worksheets(wb.Worksheets.Count))   # positional: pywin32 ignores After=
    ws.Name = name
    return ws


def write_table(ws, top_left: str, header: list[str], rows: list[list], name: str):
    r0, c0 = ws.Range(top_left).Row, ws.Range(top_left).Column
    for j, h in enumerate(header):
        ws.Cells(r0, c0 + j).Value = h
    for i, row in enumerate(rows, start=1):
        for j, v in enumerate(row):
            ws.Cells(r0 + i, c0 + j).Formula = v if isinstance(v, str) else v
    rng = ws.Range(ws.Cells(r0, c0), ws.Cells(r0 + len(rows), c0 + len(header) - 1))
    lo = ws.ListObjects.Add(1, rng, None, 1)
    lo.Name = name
    lo.TableStyle = "TableStyleLight9"
    return lo


def strip_saved_path(path: Path) -> None:
    """Remove the <x15ac:absPath> element Excel writes into workbook.xml (it records the local save folder)."""
    tmp = path.with_suffix(".tmp")
    pattern = re.compile(rb'<mc:AlternateContent[^>]*><mc:Choice Requires="x15"><x15ac:absPath [^>]*/></mc:Choice></mc:AlternateContent>')
    with zipfile.ZipFile(path) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "xl/workbook.xml":
                data, n = pattern.subn(b"", data)
                if n != 1:
                    raise RuntimeError(f"expected one absPath element, found {n}")
            zout.writestr(item, data)
    shutil.move(tmp, path)


def build() -> None:
    if not (FEED / "monthly_exposure.csv").exists():
        sys.exit("run `python -m src.export_excel_feed` first")
    OUT.unlink(missing_ok=True)
    (ROOT / "excel" / "excel_validation_values.csv").unlink(missing_ok=True)
    xl = win32.DispatchEx("Excel.Application")
    xl.Visible = False
    xl.DisplayAlerts = False
    t0 = time.time()
    try:
        wb = xl.Workbooks.Add()
        wb.SaveAs(str(OUT), FileFormat=52)          # .xlsm, so ThisWorkbook.Path is set for the macros

        # ---- README + Settings
        readme = wb.Worksheets(1)
        readme.Name = "README"
        lines = [
            ("Homeowners Insurance Risk Analytics - Excel workbook", True),
            ("SYNTHETIC DATA generated by this repository. Not real policyholder, company or market data.", True),
            ("", False),
            ("How it works", True),
            ("1. Power Query loads raw-grain CSVs from ..\\data\\excel_feed (python -m src.export_excel_feed) and aggregates them (Data > Queries & Connections).", False),
            ("2. Metrics: portfolio KPIs and a state scorecard computed with SUMIFS/COUNTIFS from the query tables.", False),
            ("3. Pricing: change the yellow input cell to model a premium change (static, all else equal; not a rate indication).", False),
            ("4. Pivots: PivotTables with a ratio-of-sums calculated field (LossRatio = incurred_loss / earned_premium).", False),
            ("5. Macro RunAll (Developer > Macros): refresh queries and pivots, highlight states above portfolio LR, export validation values.", False),
            ("", False),
            ("Definitions", True),
            ("Loss ratio = incurred / earned premium (accident period, valued 2025-12-31). Frequency = claims excl. Closed Without Payment / earned house-years.", False),
            ("Severity = incurred / claims. Conversion = bound / quotes. Retention = renewed / renewal decisions. All ratios are ratios of sums.", False),
            ("Premium minus losses is a loss margin BEFORE expenses - not underwriting profit.", False),
        ]
        for i, (txt, bold) in enumerate(lines, start=1):
            readme.Cells(i, 1).Value = txt
            readme.Cells(i, 1).Font.Bold = bold
        readme.Cells(1, 1).Font.Size = 14
        readme.Columns(1).ColumnWidth = 140

        st = add_sheet(wb, "Settings")
        st.Range("A1").Value = "Last refreshed"
        st.Range("B1").NumberFormat = "yyyy-mm-dd hh:mm"
        wb.Names.Add("LastRefreshed", "=Settings!$B$1")
        st.Range("A2").Value = "Data folder"
        st.Range("B2").Value = "Set automatically by the RunAll macro (Power Query parameter 'DataFolder')"
        st.Columns("A:B").AutoFit()

        # ---- Power Query
        wb.Queries.Add("DataFolder", f'"{FEED}\\"{PARAM_META}')
        for name, m in Q.items():
            wb.Queries.Add(name, m)
        for name in LOADED:
            ws = add_sheet(wb, f"data_{name}")
            load_query(ws, name)
            ws.Columns.AutoFit()
        print(f"queries loaded in {time.time() - t0:.0f}s")

        # ---- Metrics sheet
        m = add_sheet(wb, "Metrics")
        m.Range("A1").Value = "Portfolio KPIs (synthetic data; window Jan 2024 - Dec 2025)"
        m.Range("A1").Font.Bold = True
        m.Range("A1").Font.Size = 13
        P, CL, QS, RS, WP = "Performance", "Claims", "QuoteSummary", "RenewalSummary", "WrittenPremium"

        def kpis(y: str | None) -> list[str]:
            yp = f',{P}[year],{y}' if y else ""
            yc = f',{CL}[accident_year],{y}' if y else ""
            yq = f',{QS}[quote_year],{y}' if y else ""
            yr = f',{RS}[expiration_year],{y}' if y else ""
            yw = f',{WP}[effective_year],{y}' if y else ""
            last = "DATE(2025,12,1)" if y in (None, "2025") else "DATE(2024,12,1)"
            return [f"=SUMIFS({P}[earned_premium]{yp})" if y else f"=SUM({P}[earned_premium])",
                    f"=SUMIFS({WP}[written_premium]{yw})" if y else f"=SUM({WP}[written_premium])",
                    f"=SUMIFS({CL}[incurred_loss]{yc})" if y else f"=SUM({CL}[incurred_loss])",
                    f"=SUMIFS({CL}[paid_loss]{yc})" if y else f"=SUM({CL}[paid_loss])",
                    f"=SUMIFS({CL}[outstanding_reserves]{yc})" if y else f"=SUM({CL}[outstanding_reserves])",
                    f"=SUMIFS({CL}[is_counted]{yc})" if y else f"=SUM({CL}[is_counted])",
                    f"=SUMIFS({P}[earned_exposure]{yp})" if y else f"=SUM({P}[earned_exposure])",
                    f"=SUMIFS({P}[policies_in_force],{P}[reporting_month],{last})",
                    f"=SUMIFS({QS}[bound]{yq})/SUMIFS({QS}[quotes]{yq})" if y else f"=SUM({QS}[bound])/SUM({QS}[quotes])",
                    f"=SUMIFS({RS}[renewed]{yr})/SUMIFS({RS}[decisions]{yr})" if y else f"=SUM({RS}[renewed])/SUM({RS}[decisions])"]
        labels = ["earned_premium", "written_premium", "incurred_loss", "paid_loss", "outstanding_reserves", "claim_count",
                  "earned_exposure", "active_policies_at_period_end", "quote_to_bind_rate", "retention_rate"]
        cols = {k: kpis(y) for k, y in (("24 months", None), ("2024", "2024"), ("2025", "2025"))}
        rows = [[lab, cols["24 months"][i], cols["2024"][i], cols["2025"][i]] for i, lab in enumerate(labels)]
        rows.append(["loss_ratio", "=B5/B3", "=C5/C3", "=D5/D3"])
        rows.append(["claim_frequency", "=B8/B9", "=C8/C9", "=D8/D9"])
        rows.append(["claim_severity", "=B5/B8", "=C5/C8", "=D5/D8"])
        rows.append(["non_cat_loss_ratio", f"=(B5-SUM({CL}[cat_incurred]))/B3",
                     f"=(C5-SUMIFS({CL}[cat_incurred],{CL}[accident_year],2024))/C3",
                     f"=(D5-SUMIFS({CL}[cat_incurred],{CL}[accident_year],2025))/D3"])
        kp = write_table(m, "A2", ["metric", "24 months", "2024", "2025"], rows, "PortfolioKPIs")
        wb.Names.Add("PortfolioLossRatio", "=Metrics!$B$13")
        for r in range(3, 3 + len(rows)):
            fmt = "0.0%" if m.Cells(r, 1).Value in ("quote_to_bind_rate", "retention_rate", "loss_ratio", "non_cat_loss_ratio") else \
                  "0.0000" if m.Cells(r, 1).Value == "claim_frequency" else "#,##0.00" if m.Cells(r, 1).Value == "earned_exposure" else "#,##0"
            m.Range(f"B{r}:D{r}").NumberFormat = fmt

        top = 3 + len(rows) + 2
        m.Cells(top - 1, 1).Value = "State scorecard (24 months; growth = 2025 vs 2024 written premium)"
        m.Cells(top - 1, 1).Font.Bold = True
        hdr = ["state", "earned_premium", "incurred_loss", "loss_ratio", "non_cat_loss_ratio", "claim_count", "claim_frequency",
               "claim_severity", "quote_to_bind_rate", "retention_rate", "wp_2024", "wp_2025", "wp_growth"]
        srows = []
        for i, s in enumerate(STATES):
            r = top + 1 + i
            srows.append([s, f'=SUMIFS({P}[earned_premium],{P}[state],A{r})', f'=SUMIFS({CL}[incurred_loss],{CL}[state],A{r})',
                          f"=C{r}/B{r}", f'=(C{r}-SUMIFS({CL}[cat_incurred],{CL}[state],A{r}))/B{r}',
                          f'=SUMIFS({CL}[is_counted],{CL}[state],A{r})', f'=F{r}/SUMIFS({P}[earned_exposure],{P}[state],A{r})',
                          f"=C{r}/F{r}", f'=SUMIFS({QS}[bound],{QS}[state],A{r})/SUMIFS({QS}[quotes],{QS}[state],A{r})',
                          f'=SUMIFS({RS}[renewed],{RS}[state],A{r})/SUMIFS({RS}[decisions],{RS}[state],A{r})',
                          f'=SUMIFS({WP}[written_premium],{WP}[state],A{r},{WP}[effective_year],2024)',
                          f'=SUMIFS({WP}[written_premium],{WP}[state],A{r},{WP}[effective_year],2025)', f"=L{r}/K{r}-1"])
        sm = write_table(m, f"A{top}", hdr, srows, "StateMetrics")
        body = f"{top + 1}:{top + len(STATES)}"
        for col, fmt in {"B": "#,##0", "C": "#,##0", "D": "0.0%", "E": "0.0%", "F": "#,##0", "G": "0.0000", "H": "#,##0",
                         "I": "0.0%", "J": "0.0%", "K": "#,##0", "L": "#,##0", "M": "0.0%"}.items():
            m.Range(f"{col}{top + 1}:{col}{top + len(STATES)}").NumberFormat = fmt
        sm.Sort.SortFields.Clear()
        m.Columns("A:M").AutoFit()

        # chart: loss ratio by state
        ch = m.ChartObjects().Add(m.Cells(top + 13, 1).Left, m.Cells(top + 13, 1).Top, 560, 300).Chart
        ch.ChartType = 57   # xlBarClustered
        ch.SetSourceData(m.Range(f"A{top}:A{top + len(STATES)},D{top}:D{top + len(STATES)}"))
        ch.HasTitle = True
        ch.ChartTitle.Text = "Loss ratio by state, Jan 2024 - Dec 2025 (synthetic)"
        ch.HasLegend = False
        ch.SeriesCollection(1).Format.Fill.ForeColor.RGB = BLUE
        ch.Axes(1).ReversePlotOrder = True
        ch.Axes(2).MinimumScale = 0

        # ---- Pricing sheet
        pr = add_sheet(wb, "Pricing")
        pr.Range("A1").Value = "Premium change scenario - 2025 base (static: losses and exposure held constant)"
        pr.Range("A1").Font.Bold = True
        pr.Range("A2").Value = "Illustrative only. Excludes customer response, expenses, LAE, reinsurance, catastrophe load, IBNR, trend and regulation."
        pr.Range("A4").Value = "Premium change (input)"
        pr.Range("B4").Value = 0.05
        pr.Range("B4").NumberFormat = "0.0%"
        pr.Range("B4").Interior.Color = 0x99FFFF
        wb.Names.Add("RateChange", "=Pricing!$B$4")
        base = [["earned_premium", "=Metrics!D3"], ["incurred_loss", "=Metrics!D5"], ["loss_ratio", "=B7/B6"],
                ["modeled_earned_premium", "=B6*(1+RateChange)"], ["modeled_loss_ratio", "=B7/B9"],
                ["loss_ratio_change_pts", "=(B10-B8)*100"], ["loss_margin_before_expenses", "=B9-B7"]]
        for i, (k, f) in enumerate(base, start=6):
            pr.Cells(i, 1).Value = k
            pr.Cells(i, 2).Formula = f
        pr.Range("B6:B7,B9,B12").NumberFormat = "#,##0"
        pr.Range("B8,B10").NumberFormat = "0.0%"
        pr.Range("B11").NumberFormat = "0.00"
        pr.Range("A14").Value = "Scenario table"
        pr.Range("A14").Font.Bold = True
        srows = [[f"{r:+.0%}".replace("+0%", "0%"), r, f"=$B$6*(1+B{15 + i + 1})", f"=$B$7/C{15 + i + 1}"]
                 for i, r in enumerate([-0.05, 0.0, 0.05, 0.10, 0.15])]
        write_table(pr, "A15", ["scenario", "premium_change", "modeled_earned_premium", "modeled_loss_ratio"], srows, "PricingScenarios")
        pr.Range("B16:B20").NumberFormat = "0%"
        pr.Range("C16:C20").NumberFormat = "#,##0"
        pr.Range("D16:D20").NumberFormat = "0.0%"
        pr.Columns("A:D").AutoFit()

        # ---- PivotTables
        pv = add_sheet(wb, "Pivots")
        pc = wb.PivotCaches().Create(1, "Performance")
        pt = pc.CreatePivotTable(pv.Range("A3"), "pvtLossRatioStateYear")
        pt.PivotFields("state").Orientation = 1
        pt.PivotFields("year").Orientation = 2
        pt.CalculatedFields().Add("LossRatio", "=incurred_loss/earned_premium", True)
        df = pt.AddDataField(pt.PivotFields("LossRatio"), "Loss ratio (ratio of sums)", -4157)
        df.NumberFormat = "0.0%"
        pv.Range("A1").Value = "Loss ratio by state and year - PivotTable calculated field divides SUMS (correct), never averages ratios"
        pv.Range("A1").Font.Bold = True
        pc2 = wb.PivotCaches().Create(1, "Claims")
        pt2 = pc2.CreatePivotTable(pv.Range("H3"), "pvtClaimsByType")
        pt2.PivotFields("claim_type").Orientation = 1
        pt2.PivotFields("accident_year").Orientation = 2
        d1 = pt2.AddDataField(pt2.PivotFields("is_counted"), "Claims (excl. CWP)", -4157)
        d1.NumberFormat = "#,##0"
        d2 = pt2.AddDataField(pt2.PivotFields("incurred_loss"), "Incurred", -4157)
        d2.NumberFormat = "#,##0"
        pv.Range("H1").Value = "Claims by type and accident year"
        pv.Range("H1").Font.Bold = True

        # ---- Validation sheet (exported by the VBA macro)
        va = add_sheet(wb, "Validation")
        va.Range("A1").Value = "Values exported to excel/excel_validation_values.csv by the RunAll macro and compared in reports/validation_report.csv"
        vrows = []
        for i, k in enumerate(labels + ["loss_ratio", "claim_frequency", "claim_severity"]):
            vrows.append(["portfolio", k, f"=Metrics!B{3 + i}"])
        for i, s in enumerate(STATES):
            vrows.append(["state_loss_ratio", s, f"=Metrics!D{top + 1 + i}"])
        for i, s in enumerate(STATES):
            vrows.append(["conversion_by_state", s, f"=Metrics!I{top + 1 + i}"])
        for k, cell in [("earned_premium", "B6"), ("incurred_loss", "B7"), ("loss_ratio", "B8")]:
            vrows.append(["pricing_2025", k, f"=Pricing!{cell}"])
        vrows.append(["pricing_2025", "modeled_loss_ratio_plus_5pct", "=Pricing!D18"])
        write_table(va, "A3", ["check", "key", "value"], vrows, "ValidationValues")
        va.Columns("A:C").AutoFit()

        # ---- VBA: import module and run it
        wb.VBProject.VBComponents.Import(str(BAS))
        wb.Worksheets("README").Activate()
        wb.Save()
        xl.Run(f"'{OUT.name}'!InsuranceTools.RunAll")
        print(f"RunAll macro executed; total {time.time() - t0:.0f}s")

        # keep no machine-specific path in the saved file: the macro sets it at refresh time
        wb.Queries("DataFolder").Formula = f'"{PLACEHOLDER}"{PARAM_META}'
        wb.Save()
        wb.Close(False)
    finally:
        xl.Quit()
    strip_saved_path(OUT)
    print("wrote", OUT.relative_to(ROOT))


if __name__ == "__main__":
    build()
