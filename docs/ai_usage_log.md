# AI Usage Log

This project was built with AI assistance on purpose, and this log records exactly how. The aim is to show
responsible AI-assisted analysis: AI output was treated as a draft to verify, never as an answer.

## 1. Claude Code (development agent)

| Area | What Claude Code did | What was reviewed / verified |
|---|---|---|
| Environment | Inspected Python, Git, gh, SSH, Databricks CLI/profile, warehouses, catalogs, Genie, MCP, Excel, Power BI | Results recorded in `development_log.md`. No credentials were read; the existing CLI profile was used. |
| Research | Read official docs (Genie Conversation API / serialized space; Databricks managed MCP; Claude Code MCP config) before implementing; inspected installed SDKs (MCP 2.x API change) | APIs were confirmed against a live example (starter Genie space) and by reading the stored configuration back after creation |
| Code | Wrote the generator, cleaning, SQL, Pandas engine, Databricks notebooks and setup, Genie builder and runner, MCP server, validation framework, tests, notebooks, report | 75 automated tests; 48 data checks; 170 validation checks; full regeneration reproduces identical key figures |
| Debugging | 20 real errors diagnosed and fixed (see `development_log.md`) | Each fix re-tested |
| Docs | Drafted all documentation | Every number in docs comes from generated outputs (`reports/key_figures.json`, CSVs); drafting errors were caught in review and corrected against the data (development log #11, #13-15) |

**Prompt structure** used for the project: a role, objective and constraints brief (phased priorities, security rules,
"do not fabricate", "do not invent APIs"), followed by autonomous execution with checkpoints. Inside the build, Claude Code
used narrow, verifiable steps: inspect -> read docs -> implement -> run -> compare with an independent calculation.

## 2. Databricks Genie (AI analytics tool under evaluation)

- Configured through the API with metric definitions, join rules, measures, examples and benchmarks (`genie/configuration.md`).
- Asked the 10 evaluation questions plus one clarification follow-up; all responses captured unedited (`genie/responses/`).
- Queried from Claude Code through the Databricks-managed MCP endpoint.

**Validation outcome** (`genie/validation_results.csv`, `reports/validation_report.csv`):

| Outcome | Count | Detail |
|---|---|---|
| Numeric results matching all independent sources | 152 of 152 Genie-computed values (plus 1 narrative-consistency check, the Q5 FAIL) | State loss ratios, monthly frequency/severity, segment loss ratios, conversion, retention, written-premium growth, the +5% scenario, follow-up values |
| Narrative error | 1 (Q5) | Invented thresholds (LR < 60%, growth > 70%), then listed FL (growth 69.6%) as meeting them |
| Interpretation flags | Q3, Q4, Q6 | Missing immaturity caveat; silently changed scope to 2025; conclusions drawn from single-claim cells |
| Clarification request | Q10 | Appropriate for a vague question; correct after explicit criteria |

**Lesson:** with good definitions and views, Genie's SQL arithmetic was reliable here. The risk was in framing:
period choice, invented thresholds, small samples, and narrative text that did not match its own table.

## 3. MCP

- **Local server** (`mcp/server.py`): 13 read-only tools over DuckDB/Pandas, including `validate_analytical_result`, which recomputes any metric independently.
- **Databricks-managed Genie MCP**: connected to Claude Code with an OAuth `headersHelper`; the managed SQL MCP endpoint was deliberately not connected because it allows writes.
- **Demonstrated workflow**: Claude Code asked Genie (managed MCP) for the 2025 loss ratio (0.679941), then validated it with the local tool (PASS, relative difference 7e-8). Transcript: `docs/evidence/claude_code_mcp_session.jsonl`.
- One caveat seen in that transcript: Claude's summary marked earned premium "consistent" by inference rather than a direct check. The validation framework checks it directly (`q09_earned_premium`, PASS).

## 4. Independent validation performed

| Implementation | Independence |
|---|---|
| `sql/validation_queries.sql` (DuckDB) | Written from the definitions against **base tables**, not the views Genie used |
| Same SQL on Databricks | Confirms the cloud load matches local data |
| `src/calculate_metrics.py` (Pandas) | Separate implementation from the definitions on the cleaned Parquet files (no SQL) |
| `mcp/tools.py` | The governed tool layer (SQL views + Pandas) |
| Excel workbook | Power Query aggregates raw-grain CSVs and SUMIFS formulas compute every ratio (47 checks, all PASS) |
| Hand-calculated test fixtures | `tests/conftest.py`: a tiny dataset with expected values worked out by hand |

Checks covered: totals, ratios, denominators, reporting periods, duplicates, joins / double counting (fan-out, transactions),
missing values, referential integrity, aggregation grain, numerical precision (DECIMAL vs DOUBLE), and unsupported statistical
conclusions (Q6).

## 5. Manual ChatGPT review (independent second opinion)

Status: **pending, to be done by the repository owner.** Results will be recorded here only after the review is actually done.

Copy this prompt into ChatGPT together with `reports/portfolio_performance_report.md`, `genie/validation_results.csv`
and `docs/methodology.md`:

```text
You are reviewing an analytics project that uses SYNTHETIC homeowners insurance data (not real market data).
Please review critically and independently:
1. Are the metric definitions correct and consistently applied? (loss ratio = incurred / earned premium, accident-period,
   ratio of sums; frequency = claims excl. closed-without-payment / earned house-years; severity = incurred / claims;
   retention = renewed / renewal decisions; conversion = bound / quotes)
2. Do the stated findings follow from the numbers shown? Flag any conclusion that is not supported, especially ones based
   on two years of catastrophe-exposed data, small samples, or immature recent months.
3. Are the business recommendations appropriately hedged (observations vs hypotheses vs recommendations)?
4. Is anything presented as profit or as an actuarial rate recommendation that should not be?
5. Check these three numbers by hand from the report tables: the 24-month portfolio loss ratio, the LA loss ratio, and the
   modeled 2025 loss ratio after a +5% premium change.
List concrete issues with the file and line or table where you found them. Do not rewrite the report.
```

| Date | Reviewer | Findings | Actions taken |
|---|---|---|---|
| (pending) | Owner via ChatGPT | - | - |

## 6. Manual verification by the repository owner

See [`manual_validation_exercises.md`](manual_validation_exercises.md). Record completion here:

| Exercise | Done | Result |
|---|---|---|
| 1. Florida loss ratio by hand | (pending) | |
| 2. June 2024 frequency | (pending) | |
| 3. +5% scenario arithmetic | (pending) | |
| 4. Louisiana retention | (pending) | |
| 5. Fan-out demonstration | (pending) | |

## 7. Remaining limitations of AI use

- Genie output is non-deterministic; captured answers are a single run.
- The quality of Genie's answers depends heavily on the curated views and instructions built in this project; base-table-only spaces were not tested.
- Claude Code wrote most of the code; its correctness rests on the tests and the independent implementations, which the repository owner should be able to explain (see `interview_preparation.md`).
