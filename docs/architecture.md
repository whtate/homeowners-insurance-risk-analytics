# Architecture

```mermaid
flowchart LR
    subgraph Local["Local (Windows, Python 3.13 venv)"]
        G[generate_data.py<br/>synthetic raw CSV] --> CL[clean_data.py<br/>profile, clean, 48 checks]
        CL --> PQ[(Parquet<br/>data/clean)]
        PQ --> DDB[(DuckDB<br/>enforced PK/FK/CHECK<br/>+ analytical views)]
        PQ --> PD[calculate_metrics.py<br/>pricing_scenarios.py<br/>Pandas]
        DDB --> MCPL[Local MCP server<br/>mcp/server.py<br/>13 read-only tools]
        PD --> MCPL
        PD --> RPT[generate_report.py<br/>charts + Markdown]
        PD --> NB[Jupyter notebooks 01-04]
        VAL[validate_results.py] --> VR[(validation_report.csv)]
        XL[Excel workbook<br/>Power Query, PivotTables, VBA]
    end
    subgraph DBX["Databricks Free Edition"]
        VOL[(UC volume<br/>landing)] --> J1[Job task 1<br/>PySpark -> Delta]
        J1 --> J2[Job task 2<br/>views + gold tables]
        J2 --> J3[Job task 3<br/>validation log]
        J2 --> WH[Serverless SQL warehouse]
        WH --> GEN[Genie space]
        WH --> DASH[AI/BI dashboard]
        GEN --> GMCP[Managed MCP<br/>/api/2.0/mcp/genie/id]
    end
    PQ -- databricks/setup.py (SDK) --> VOL
    CC[Claude Code] -- stdio --> MCPL
    CC -- HTTP + OAuth headersHelper --> GMCP
    GEN -- captured answers --> VAL
    WH -- same validation SQL --> VAL
    DDB --> VAL
    PD --> VAL
    MCPL --> VAL
    XL --> VAL
```

## Data model

```mermaid
erDiagram
    states ||--o{ geo_zones : contains
    states ||--o{ policies : "located in"
    geo_zones ||--o{ policies : "rated in"
    customers ||--o{ policies : holds
    policies ||--o{ policy_terms : "renews as"
    policies ||--o{ monthly_exposure : "earns"
    policy_terms ||--o{ monthly_exposure : "term in force"
    policies ||--o{ claims : has
    policy_terms ||--o{ claims : "covers"
    cat_events ||--o{ claims : causes
    claims ||--o{ claim_transactions : "paid/reserved via"
    quotes |o--o| policies : "binds to"
```

| Table | Grain | Rows |
|---|---|---|
| states | state | 10 |
| geo_zones | rating zone | 120 |
| customers | customer | 24,914 |
| policies | policy contract (latest-term attributes) | 24,914 |
| policy_terms | annual term | 41,197 |
| quotes | quote | 100,000 |
| monthly_exposure | policy x calendar month (composite PK) | 325,625 |
| cat_events | event x state | 46 |
| claims | claim (valued 2025-12-31) | 5,119 |
| claim_transactions | financial transaction | 16,577 |

Why a separate `policy_terms` table: policies renew annually with a new premium. A single policies table cannot hold
term-level written premium or renewal outcomes without duplicating policy rows. Column definitions: [`data/data_dictionary.md`](../data/data_dictionary.md).

## Technology choices

| Need | Choice | Reason |
|---|---|---|
| Local relational DB | DuckDB | Enforces PK/FK/CHECK, fast analytics on 300k+ rows, single file, SQL close to Databricks SQL (the view file runs unchanged on both). |
| Cloud platform | Databricks Free Edition | Target-role stack: Unity Catalog, Delta, serverless SQL, Genie, AI/BI dashboards, Jobs. |
| Orchestration | Databricks SDK + Jobs (serverless) | Repeatable, scriptable; no manual UI steps. |
| AI analytics | Genie (via REST API and managed MCP) | The tool under evaluation; configured with definitions and guardrails. |
| Agent tooling | Claude Code + MCP | Agentic development, plus governed tool access to metrics. |
| Validation | Pandas + base-table SQL + Excel | Independent implementations from definitions. |

## Databricks resources (all project-scoped)

| Resource | Name |
|---|---|
| Schema | `workspace.hoins_risk_analytics` (tables, views, gold tables, `pipeline_validation_log`) |
| Volume | `workspace.hoins_risk_analytics.landing` |
| Workspace folder | `/Workspace/Users/<you>/hoins_risk_analytics` (notebooks, Genie space, dashboard) |
| Job | `hoins_risk_analytics_pipeline` (serverless; weekly schedule created **PAUSED** to conserve Free Edition quota) |
| Genie space | "Homeowners Insurance Risk Analytics (Synthetic)" |
| AI/BI dashboard | "Homeowners Insurance Risk Analytics (Synthetic)" (published, no embedded credentials) |
| SQL warehouse | existing "Serverless Starter Warehouse" (not created by this project) |

No billable or classic compute resources were created.

### Cleanup

Set `$env:DATABRICKS_CONFIG_PROFILE` to your CLI profile name first.

```powershell
databricks jobs delete <job_id> -p $env:DATABRICKS_CONFIG_PROFILE
databricks lakeview trash $(Get-Content databricks\dashboard\dashboard_id.txt) -p $env:DATABRICKS_CONFIG_PROFILE
databricks genie trash-space $(Get-Content genie\space_id.txt) -p $env:DATABRICKS_CONFIG_PROFILE
databricks schemas delete workspace.hoins_risk_analytics --force -p $env:DATABRICKS_CONFIG_PROFILE   # drops tables, views, volume
databricks workspace delete /Workspace/Users/<you>/hoins_risk_analytics --recursive -p $env:DATABRICKS_CONFIG_PROFILE
```
