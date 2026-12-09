# AI Usage Log

This project was built with AI assistance on purpose, and this log records exactly how. The aim is to show
responsible AI-assisted analysis: AI output was treated as a draft to verify, never as an answer.

## 1. Claude Code (development agent)

| Area | What Claude Code did | What was reviewed / verified |
|---|---|---|
| Environment | Inspected Python, Git, gh, SSH, Databricks CLI/profile, warehouses, catalogs, Genie, MCP, Excel, Power BI | Results recorded in `development_log.md`. No credentials were read; the existing CLI profile was used. |
| Research | Read official docs (Genie Conversation API / serialized space; Databricks managed MCP; Claude Code MCP config) before implementing; inspected installed SDKs (MCP 2.x API change) | APIs were confirmed against a live example (starter Genie space) and by reading the stored configuration back after creation |
| Code | Wrote the generator, cleaning, SQL, Pandas engine, Databricks notebooks and setup, Genie builder and runner, MCP server, validation framework, tests, notebooks, report | 75 automated tests; 48 data checks; 170 validation checks; full regeneration reproduces identical key figures |
| Debugging | 23 real errors diagnosed and fixed (see `development_log.md`) | Each fix re-tested |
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
| Genie-computed numeric values matching independent sources | **151 of 151** (6 of them flagged for interpretation) | State loss ratios, monthly frequency/severity, segment loss ratios, conversion, retention, written-premium growth, the +5% scenario, follow-up values, and the value returned through MCP |
| Selection-logic checks | 2: Q10 follow-up PASS, **Q5 FAIL** | Q5: Genie set its own thresholds (LR < 60%, growth > 70%); under them the correct list is AZ, NC, SC, TN, but it also listed FL (growth 69.6%) |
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
| Same SQL on Databricks | A cross-platform **consistency** check (same logic, different engine and data copy), not an independent method |
| `src/calculate_metrics.py` (Pandas) | Separate implementation from the definitions on the cleaned Parquet files (no SQL) |
| `mcp/tools.py` | The governed tool layer (SQL views + Pandas) |
| Excel workbook | Power Query aggregates raw-grain CSVs and SUMIFS formulas compute every ratio (47 checks, all PASS) |
| Hand-calculated test fixtures | `tests/conftest.py`: a tiny dataset with expected values worked out by hand |

Checks covered: totals, ratios, denominators, reporting periods, duplicates, joins / double counting (fan-out, transactions),
missing values, referential integrity, aggregation grain, numerical precision (DECIMAL vs DOUBLE), and unsupported statistical
conclusions (Q6).

## 5. Independent ChatGPT review (completed 2026-12-09)

**Reviewer:** ChatGPT, run by the repository owner. **Scope:** `docs/ai_usage_log.md`, `docs/methodology.md`,
`reports/portfolio_performance_report.md` and `genie/validation_results.csv` as they stood on 2026-12-09. The reviewer did
**not** execute the repository, inspect all source code, or reproduce the Databricks environment.
**Overall assessment:** Pass with recommended corrections. (This is a document review; it is separate from the owner's
manual validation exercises in section 6, which are still pending.)

Prompt used: section 5a below.

**Calculations the reviewer reconciled:** 24-month loss ratio ($76,822,314 / $110,930,824 = 69.3%); modeled 2025 loss ratio at
+5% ($49,403,469 / ($72,658,460 x 1.05) = 64.8%); written premium growth ($95,902,219 / $54,979,782 - 1 = 74.4%); all five static
scenario loss ratios; portfolio severity.
**Follow-up (R01):** after the scorecard was corrected, the reviewer independently calculated the Louisiana loss ratio from the
newly supplied figures, $15,161,973.90 incurred losses / $10,735,970.14 earned premium = **141.2%**, confirming the reported value.

**Positive findings recorded by the reviewer**
- Metric definitions and the static pricing-scenario formulas are appropriate for the stated purpose.
- Synthetic-data assumptions are kept distinct from real-world findings.
- Two years of catastrophe exposure is correctly treated as insufficient for credible state-level conclusions.
- Loss margin before expenses is correctly distinguished from underwriting profit.
- The project identifies AI narrative errors, unrequested period changes and conclusions from small samples.
- Multiple computational implementations and hand-calculated fixtures make a sound validation architecture.
- Separate SQL and Pandas implementations are stronger independent evidence than running the same SQL on two platforms; identical SQL on DuckDB and Databricks is a consistency check, not an independent method (wording in section 4 updated accordingly).
- The working Claude Code to Databricks-managed Genie MCP integration is a significant technical accomplishment.
- Restricting MCP access to read-only operations shows appropriate security awareness.
- Numerical correctness does not guarantee sound analytical judgment.

**Findings, investigation and resolution**

| ID | Finding | Investigation | Outcome | Correction | Files | Verification | Status |
|---|---|---|---|---|---|---|---|
| R01 | LA loss ratio not recomputable: scorecard lacked incurred losses | Checked report generator and scorecard | Valid | Report generator now prints incurred losses and claim counts per state. LA: $15,161,974 / $10,735,970 = **141.2%** | `src/generate_report.py`, `reports/portfolio_performance_report.md` | Regenerated report; LA row reconciles; reviewer independently recalculated 141.2% from $15,161,973.90 / $10,735,970.14 | Resolved (confirmed by reviewer) |
| R02 | Q05: NC (53.4% LR, 72.8% growth) meets Genie's stated thresholds but the "independent selection" omitted it | Read the unedited response (`genie/responses/q05.json`) and SQL (`generated_queries/q05.sql`: 24-month LR, 2025-vs-2024 growth from `v_state_scorecard`); recomputed both criteria | **Valid in substance.** Genie listed SC, FL, NC, TN, AZ under its own thresholds (LR < 0.60, growth > 0.70); the correct list under those thresholds is **AZ, NC, SC, TN**, so Genie was right to include NC and its only error was FL (growth 0.6962). The validation had compared Genie's list with a *different* criterion (portfolio benchmarks: LR < 0.6925, growth > 0.7443 -> AZ, SC, TN, which excludes NC only because 72.8% < 74.4%) | Q05 check now parses Genie's list from the saved response and applies Genie's own thresholds to independently computed values; the portfolio-benchmark selection is reported separately and labelled as a different criterion. Original evidence untouched | `src/validate_results.py`, `genie/configuration.md`, README, interview prep, recommendations | Validation re-run: Q05 still FAIL (FL), explanation states both selections | Resolved |
| R03 | Summary `checks` column summed to 150 vs 153 Genie values reported | Reconciled `genie/validation_results.csv` against `reports/validation_report.csv` | Valid. The summary counts were hard-coded and omitted 3 rows (Q3 interpretation value, Q5 selection check, the MCP-session value). Reconciling also showed the earlier "152 computed values" was wrong: 2 of the 153 Genie rows are selection-logic checks (Q5, Q10) | Added a `check_type` column (numeric_value / selection_logic / control_total / wrong_method_demo); summary counts are now derived from the report rows | `src/validate_results.py`, both CSVs, all docs citing counts | 170 = 152 numeric (145 PASS, 7 FLAG) + 13 control totals (PASS) + 2 selection (1 PASS, 1 FAIL) + 3 wrong-method demos (EXPECTED_MISMATCH). Genie: 153 rows = **151 computed values, all matching** + 2 selection checks | Resolved |
| R04 | 75 vs 76 automated tests | Re-ran `pytest` | The earlier 75 was correct at the time; 76 after a reusable-SQL test was added. One more test was added for R06 | Docs updated | README, CLAUDE.md, interview prep, status, resume | 77 passed; **78** after a later settings test (profile-name resolution) | Resolved |
| R05 | Clarify claim-count convention | Verified CWP incurred = $0 (611 claims); frequency numerator and severity denominator use the same count; exposure same months | Convention was consistent; documentation was thin | Added convention section with alternatives (17.2 / 19.5 / 16.0 per 100; severity $17,041 vs $15,007) and rationale | `genie/business_definitions.md` | Values computed from cleaned data | Resolved |
| R06 | Clarify retention denominator | Checked code: renewal decisions in `policy_terms`, company non-renewals included | Correct but undocumented; no voluntary measure | Added `voluntary_retention_rate` (88.2% vs 87.5% overall; 146 company non-renewals) and a test | `src/calculate_metrics.py`, `tests/test_metrics.py`, `genie/business_definitions.md` | New test passes | Resolved |
| R07 | Refine GLM interpretation | Computed Pearson chi2/df; refit with zone-clustered standard errors | Pearson chi2/df = **0.985** (no overdispersion; deviance/df 0.59 is low because of small expected counts, not underdispersion). Zone-clustered roof-age CI 1.137-1.224 vs 1.135-1.226 | Notebook 03, methodology and interview prep now report both diagnostics, dependence from shared catastrophe events and repeated exposure, CI limitations, and "not a rating plan" | `notebooks/03_risk_segmentation.ipynb`, `docs/methodology.md`, `docs/interview_preparation.md` | Notebook re-executed | Resolved |
| R08 | Optional elasticity sensitivity | - | Optional | Deferred by owner's priority decision | - | - | Deferred |
| (owner) | 7% severity trend vs 5% rate claim | Recomputed: +5% rate, +7% severity gives 69.3% (above 68.0%); +7% / +7% gives 68.0% | Earlier "offsets most" wording was wrong | Corrected in 5 files; notebook 04 grid confirms | recommendations, exec summary, interview prep, resume, notebook 04 | Grid output checked | Resolved |

Unresolved findings: none (R08 deliberately deferred).

### 5a. Review prompt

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
