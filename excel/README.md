# Excel Workbook

`homeowners_risk_analytics.xlsm` is a macro-enabled workbook built **by Excel itself** through COM automation
(`build_workbook.py`). It is a separate implementation of the metrics: Power Query reads raw-grain CSVs
(no pre-aggregation) and the worksheet formulas compute every ratio. Its results feed the `excel` column of
`reports/validation_report.csv`: **47 checks, all PASS** against SQL, Databricks, Pandas and MCP.

**Synthetic data.** The pricing sheet is illustrative and is not a rate indication.

## Build / refresh

```powershell
.\.venv\Scripts\python.exe -m src.export_excel_feed      # cleaned tables -> data\excel_feed\*.csv (format conversion only)
.\.venv\Scripts\python.exe excel\build_workbook.py       # builds the .xlsm, imports VBA, runs RunAll (~1 minute)
```
To refresh an existing copy, open it and run the **RunAll** macro (Developer > Macros). The committed workbook keeps the
last results, so it can be browsed without the data.

## Contents

| Sheet | What it shows | Technique |
|---|---|---|
| README | Purpose, definitions, how to refresh | - |
| Settings | Last refresh time | Named cell `LastRefreshed` |
| data_Performance | Month x state x segment: earned premium, exposure, PIF, claims, incurred, catastrophe incurred (960 rows) | **Power Query**: exposure (325,625 rows) and claims aggregated *separately*, then union + group (no fan-out join) |
| data_Claims | One row per claim with state, segment, accident month/year, `is_counted` (excludes Closed Without Payment), catastrophe incurred | Power Query merge + custom columns |
| data_QuoteSummary | Quotes and bound quotes by year, state, channel | Power Query Group By over 100,000 quotes |
| data_RenewalSummary | Renewal decisions and renewals by year, state, payment plan, age band | Power Query filter + two merges + Group By |
| data_WrittenPremium | Written premium by effective year and state | Power Query |
| Metrics | Portfolio KPIs (24 months, 2024, 2025) and state scorecard; bar chart | `SUMIFS`/`COUNTIFS` with structured references; conditional formatting by macro |
| Pricing | Premium-change input cell (named `RateChange`) and -5%..+15% scenario table, 2025 base | Formulas |
| Pivots | Loss ratio by state x year; claims and incurred by type x year | **PivotTables**; calculated field `LossRatio = incurred_loss / earned_premium` (computed on sums, i.e. ratio of sums) |
| Validation | `check, key, value` rows exported for the validation framework | Table + VBA export |

## Power Query design

- `DataFolder`: a text parameter. The **RunAll** macro sets it to `..\data\excel_feed\` relative to the workbook, so the saved file contains no machine-specific path. The build also removes the `absPath` element Excel writes into `workbook.xml`.
- `fnLoadCsv(fileName, types)`: a function that loads a CSV and applies column types with the `en-US` culture.
- `raw*`: six queries that each read exactly one file. Power Query's privacy firewall rejects a query that both reads a data source and references other queries ("Formula.Firewall ... rebuild this data combination"), so file access is isolated here.
- `stgPolicies`, then `Claims`, `Performance`, `QuoteSummary`, `RenewalSummary`, `WrittenPremium`: combinations and aggregations that reference only other queries.

## VBA (`vba/InsuranceTools.bas`)

| Macro | Purpose |
|---|---|
| `RunAll` | `RefreshAll`, then `HighlightStateLossRatios`, then `ExportValidationValues` |
| `RefreshAll` | Sets the `DataFolder` parameter, refreshes each query table synchronously, refreshes the PivotCaches, recalculates, and stamps the refresh time |
| `HighlightStateLossRatios` | Conditional format on the state loss ratio column: above `PortfolioLossRatio` turns orange and bold |
| `ExportValidationValues` | Writes `excel_validation_values.csv` next to the workbook (locale-independent number format via `Str$`) |

The macros read local CSV files and write one CSV. They make no network calls and no registry or security-setting changes.
The build imports the module through the VBA object model, which requires the Excel option "Trust access to the VBA
project object model". That option was already enabled on the build machine and was not changed by this project.
Without it, import the `.bas` manually (Alt+F11 > File > Import).

## Verified

- Built and re-opened in Excel 16 (Microsoft 365) on Windows 11. Re-opening and re-running RunAll reproduced identical exported values.
- 47 / 47 Excel validation checks PASS. The largest absolute difference vs Pandas is 6e-6 on earned exposure (floating-point summation order).
- File scanned for local paths and user names before commit.

![Excel chart](../docs/screenshots/excel_loss_ratio_chart.png)
