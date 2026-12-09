# CLAUDE.md

Guidance for Claude Code (and humans) working in this repository.

## What this is
Portfolio project: synthetic homeowners insurance pricing & risk analytics, with Databricks Genie answers independently
validated. **All data is synthetic.** Windows, Python 3.13 venv at `.venv`.

## Commands
```powershell
.\.venv\Scripts\python.exe run_pipeline.py              # generate -> clean -> DuckDB -> metrics/report -> sample -> tests
.\.venv\Scripts\python.exe -m pytest                     # 78 tests
.\.venv\Scripts\python.exe databricks\setup.py           # upload + run Databricks job (profile from .env / env var)
.\.venv\Scripts\python.exe genie\build_space.py          # create/update Genie space
.\.venv\Scripts\python.exe genie\run_questions.py        # ask Genie, capture responses (auto-redacted)
.\.venv\Scripts\python.exe -m src.validate_results       # cross-source validation (add --offline to skip Databricks)
.\.venv\Scripts\python.exe databricks\dashboard\build_dashboard.py --verify   # AI/BI dashboard
.\.venv\Scripts\python.exe run_pipeline.py --excel       # also rebuild the Excel workbook (COM)
.\.venv\Scripts\python.exe notebooks\build_notebooks.py  # regenerate notebook sources, then nbconvert --execute
```

## Rules
- **Metric definitions live in `genie/business_definitions.md`.** Ratios are ratios of sums. Earned premium only from `monthly_exposure`. Claim count excludes `Closed Without Payment`. Never join claims to monthly_exposure and sum (fan-out).
- Never type a number into docs: take it from `reports/key_figures.json`, `reports/analytical_results/`, or a query, and check it.
- Never fabricate Genie, MCP or test results. Captured AI output is stored unedited (only metadata redacted via `src/redact.py`).
- Do not call premium minus losses "profit" (use "loss margin before expenses"). Scenarios are illustrative, not rate indications.
- Keep generator assumptions (`src/config.py`, `src/generate_data.py`) separate from findings.
- Do not use `config as C` in notebooks or patsy formulas (it shadows `C()`); use `CFG`.
- `databricks/` must not contain `__init__.py` (it would shadow the `databricks.sdk` namespace).

## Security
- Databricks auth: existing CLI profile only (OAuth), name resolved by `src/settings.py` (env var or git-ignored `.env`; never hard-code it). No tokens in files. `.mcp.json` is generated and git-ignored.
- Local MCP server: read-only DuckDB, allow-listed parameters, no free-form SQL. Do not connect Databricks' managed SQL MCP (write-capable).
- Raw/clean data and `*.duckdb` are git-ignored (regenerate with `run_pipeline.py`); `data/sample/` is committed.
- Scan for secrets and PII before every commit; never force-push; repository visibility changes need owner approval.

## Layout
`src/` pipeline & metrics · `sql/` DDL, views, reusable & validation queries · `databricks/` notebooks + SDK setup ·
`genie/` space config, prompts, captured answers · `mcp/` local server + Claude Code wiring · `notebooks/` analysis ·
`tests/` · `reports/` outputs · `docs/` methodology, architecture, logs, interview prep.
