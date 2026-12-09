# Development Log

Chronological record of what was built, what went wrong, and how it was fixed. All entries are actual events from the
build session on 2026-12-09 (Claude Code, Opus 5.5, with the repository owner reviewing).

## Environment inspection

| Item | Result |
|---|---|
| Python | 3.13.7 (also 3.12, 3.11 installed); project venv `.venv` on 3.13 |
| Git / GitHub CLI | git 2.47.0; gh 2.106.1 authenticated as `whtate` (keyring), protocol ssh |
| GitHub SSH | Key `id_ed25519` registered on GitHub and **accepted by the server**, but non-interactive `ssh -T` fails: the private key is passphrase-protected and the ssh-agent service is disabled. Push needs either an interactive passphrase or HTTPS through gh. |
| Databricks CLI | v1.30.0; existing CLI profile valid (OAuth via CLI); profile name kept in the git-ignored `.env` |
| Databricks workspace | Free Edition; catalogs `system`, `samples`, `workspace`; 1 SQL warehouse ("Serverless Starter Warehouse", 2X-Small, serverless) |
| Genie | Available (starter "Bakehouse" space existed); CLI `genie` command group and REST API available |
| Databricks-managed MCP | Genie and SQL endpoints both respond (verified with JSON-RPC `initialize` / `tools/list`) |
| Excel | Desktop Excel 16.0 available through COM automation; "Trust access to the VBA project object model" already enabled (not changed) |
| Power BI | Power BI Desktop (Microsoft Store app 2.159) installed |
| Claude Code MCP | Only the claude.ai Docs connector was configured globally; it was left unchanged |

## Errors encountered and resolved

| # | Symptom | Root cause | Fix | Verified by |
|---|---|---|---|---|
| 1 | Retention came out at exactly 100% in the first generator run | `np.where(cond, "Cancelled", "Pending")` creates a fixed-width `<U9` string array; assigning `"Customer Non-Renewed"` into it was **silently truncated** to 9 characters, so no term matched the non-renewal labels | Cast to `object` dtype before assignment | Retention became 87.5%; label set checked by CHECK constraint in DuckDB |
| 2 | First calibration: 12 catastrophe events in 24 months, with state results dominated by whether one hurricane happened (FL loss ratio 26%) | Low event rate with high intensity | Redistributed the same expected catastrophe load into more frequent, smaller events (incl. tropical storms). No seed was cherry-picked; volumes were re-tuned with documented constants | 46 events; loss ratio 69% |
| 3 | Exposure rows 359k vs 300k target | Initial in-force book too large relative to new business | Initial book 9,300 -> 6,200 and conversion target 16% -> 19% (policies stay ~25k) | 325,625 rows |
| 4 | `ModuleNotFoundError: databricks.sdk` from `python -m databricks.setup` | The project folder `databricks/` (with `__init__.py`) shadowed the SDK namespace package | Removed `__init__.py`; run as a script, `python databricks/setup.py`, with the project root appended (not prepended) to `sys.path` | Job ran |
| 5 | `UnicodeEncodeError` printing DuckDB results | Windows console cp1252 cannot render DuckDB's box-drawing characters | `PYTHONIOENCODING=utf-8` / print via pandas | - |
| 6 | MCP SDK import `mcp.server.fastmcp` failed | MCP Python SDK 2.x renamed `FastMCP` to `MCPServer` (`from mcp.server import MCPServer`) | Used the 2.x API after inspecting the installed package | `tests/test_mcp.py` protocol test |
| 7 | In Claude Code, the Databricks Genie MCP server showed `needs-auth` | Debug log: `headersHelper ... did not return a valid value` after 34 ms. The relative interpreter path did not resolve in the helper's shell, so Claude Code fell back to OAuth discovery | `mcp/configure_claude.py` now writes absolute, quoted paths | Debug log: "Successfully retrieved 1 headers ... Successfully connected"; second session transcript |
| 8 | Validation crashed: `str - float` | One Genie result column (Q6 severity) contained NULLs for zero-claim cells, so the "all values numeric" conversion skipped the column | Treat a column as numeric if every non-null value parses | 170 checks run |
| 9 | Notebook 03 failed: `PatsyError: 'module' object is not callable` | `from src import config as C` shadowed patsy's `C()` categorical function in the GLM formula | Renamed the alias to `CFG` | All 4 notebooks execute |
| 10 | Follow-up feature for Genie Q10 produced a syntax error | Shell heredoc turned `\n` escapes into real newlines inside a Python string | Rewrote the block with the editor | Follow-up captured |
| 11 | Documentation said the claims x exposure fan-out inflates losses "~10x" | Estimate written before checking | Replaced with the measured value (17.2x) from the validation report | `pitfall_claims_exposure_fanout` row |
| 12 | Captured evidence contained the local Windows username, Databricks numeric user id and session ids | API responses and Claude Code transcripts include metadata | `src/redact.py` scrubs only those metadata fields; Genie capture now redacts automatically | grep scan before commit |
| 13 | Recommendations said geographic score "75+ runs at 101%" | Written from memory; actual bands top out at 70+ | Replaced with measured 89.4% (70+) vs 62.3% (<30) | `perf_by_geo_risk.csv` |
| 14 | Methodology and interview prep listed Excel as a validation source | Excel workbook not yet built (Phase 2); validation report has 0 Excel checks | Reworded as planned | `validation_report.csv` excel column |
| 15 | Scatter chart title said "profitable growth candidates" | Loss ratio before expenses is not profitability | Retitled "faster growth, lower loss ratio" | regenerated PNG |
| 16 | Power Query: `Parquet.Document matches no exports` | This Excel build has no Parquet connector | `src/export_excel_feed.py` converts the cleaned Parquet to CSV (no aggregation) | Queries load |
| 17 | Power Query: `Formula.Firewall ... rebuild this data combination` | A query both read a file and referenced other queries | One `raw*` query per file; combining queries reference only queries | Workbook builds |
| 18 | Saved workbook contained the local folder path (`x15ac:absPath` in workbook.xml) | Excel records the save location | Build strips the element post-save; the data folder is a parameter set by the macro at refresh time | Unzip + grep scan; workbook reopens and RunAll reproduces identical values |
| 19 | Worksheets created in reverse order | pywin32 ignored the `After=` keyword in `Worksheets.Add` | Pass it positionally | Sheet order checked on reopen |
| 20 | Dashboard verifier: ``COUNT(`*`)`` unresolved | Dashboard field syntax is not plain SQL | Verifier translates it to `COUNT(*)`; the dashboard itself was unaffected | 13 widget queries return validated values |
| 21 | Docs claimed "152 of 152 Genie values" | Counted rows with a Genie value without separating selection-logic checks; the summary CSV used hard-coded counts | `check_type` column; counts derived from rows: 151 computed values + 2 selection checks (found via review R03) | Re-run validation; counts reconcile |
| 22 | Validation crashed: `'function' object has no attribute '__mro__'` | New helper inserted between `@dataclass` and `class Check` | Moved the decorator back | Validation runs |
| 23 | Q05 check compared Genie's list with a different criterion (portfolio benchmarks) than the one Genie stated | Design flaw in the check (review R02) | Check applies Genie's own thresholds to independent values; benchmark selection reported separately | NC correctly shown as included; FL is the only error |

## Notable decisions

- **Policy grain:** one row per policy contract plus a `policy_terms` table. 25k policies with ~300k policy-month exposure rows is only consistent with contracts that renew.
- **IBNR modeled implicitly:** unreported claims are absent, so the analysis has to deal with immature recent months.
- **Raw-layer DQ defects** let the cleaning step demonstrate real detection; the manifest is used only by tests.
- **Evaluation questions are Genie benchmarks, not example SQL** (see `genie/configuration.md`).
- **Managed SQL MCP not connected:** it allows writes; least privilege.
- **Job schedule paused:** Free Edition quotas; the job is run on demand by `databricks/setup.py`.
- **Charts:** validated reference palette; bars start at zero (a first draft of the pricing chart did not and was changed to percent change vs current).
