# Databricks AI/BI Dashboard

**"Homeowners Insurance Risk Analytics (Synthetic)"**: a published Lakeview (AI/BI) dashboard in the project's workspace
folder, built entirely through the API by `build_dashboard.py`. The definition is in `hoins_risk_analytics.lvdash.json`
(exported-dashboard format). The id is saved locally in `dashboard_id.txt` (git-ignored) so re-runs update the same dashboard.

```powershell
.\.venv\Scripts\python.exe databricks\dashboard\build_dashboard.py --verify   # create/update, publish, run every widget query
```

## Contents (one page, "Portfolio overview")

| Widget | Type | Value expression |
|---|---|---|
| State, Risk segment | multi-select filters (applied to all datasets that have the field) | - |
| Earned premium, Incurred, Loss ratio, Frequency, Quote-to-bind, Retention | counters | `SUM(incurred_loss)/SUM(earned_premium)` etc. (ratio of sums) |
| Loss ratio by state, by underwriting tier | bar | ratio of sums |
| Monthly loss ratio, monthly claim frequency | line (two separate charts, no dual axis) | ratio of sums by month |
| Quote-to-bind by state, Retention by payment plan | bar | `SUM(is_bound)/COUNT(*)`, `SUM(is_renewed)/COUNT(*)` |
| State scorecard | table | from `v_state_scorecard` |
| Header and definitions | text | synthetic-data and no-profit disclaimers |

Datasets query the Unity Catalog views `v_monthly_performance`, `v_renewal_outcomes`, `v_quote_conversion` and
`v_state_scorecard`, so the dashboard uses the same governed definitions as Genie, SQL, Pandas and Excel. Because
every ratio is computed from sums inside the widget, it stays correct when a filter narrows the data. A precomputed
ratio column would be averaged instead.

## Verification

- Create, publish and read-back through the API: 17 widgets and 4 datasets stored; lifecycle ACTIVE; published without embedded credentials (viewers use their own permissions).
- `--verify` executes the SQL equivalent of each of the 13 data widgets on the warehouse. Unfiltered results equal the validated figures: loss ratio 69.3%, frequency 17.2, quote-to-bind 18.7%, retention 87.5%, LA 141.2%, High Risk 79.9%, Escrow 90.3%.
- **Not verified by automation:** the visual rendering in the browser (the API stores but does not render widgets). Open the dashboard in the workspace (Dashboards, then the title above) to check the layout.

Format reference: Databricks' public bundle example `knowledge_base/dashboard_nyc_taxi` (`.lvdash.json`), used as reference
material only.
