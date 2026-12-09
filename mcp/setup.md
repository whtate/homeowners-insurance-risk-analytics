# MCP Setup

Two **different** MCP integrations are used. They are not equivalent and are documented separately.

| | `databricks-genie` | `insurance-analytics` |
|---|---|---|
| Type | **Databricks-managed** MCP server (remote, HTTP) | **Local** MCP server written for this project (stdio) |
| Endpoint | `https://<workspace>/api/2.0/mcp/genie/<space_id>` | `mcp/server.py` (Python MCP SDK 2.3, `MCPServer`) |
| Tools | `query_space_<id>`, `poll_response_<id>` (natural-language questions to the Genie space) | 13 approved analytical tools (below) |
| Data | Delta tables/views in `workspace.hoins_risk_analytics` | Local DuckDB (`data/insurance.duckdb`) + Pandas engine |
| Auth | OAuth token from the existing Databricks CLI profile, injected per connection by `mcp/databricks_auth_header.py` (Claude Code `headersHelper`) | none needed (local, read-only file) |
| Purpose | Ask Genie from Claude Code | Governed metrics + **independent validation** of Genie output |

## Availability check (Free Edition)

Both Databricks-managed endpoints answered JSON-RPC `initialize` and `tools/list` in this Free Edition workspace:
- `/api/2.0/mcp/genie/<space_id>`: `query_space_*`, `poll_response_*`
- `/api/2.0/mcp/sql`: `execute_sql` (and polling tools). Its description states it supports `INSERT`, `UPDATE`, `CREATE TABLE`, `ALTER TABLE`.

**Decision:** the managed SQL endpoint is **not** registered with Claude Code. Allowing an AI agent to run arbitrary
write-capable SQL violates the project's least-privilege rule. Approved, read-only metric access goes through the local server instead.

## Local server security model (`mcp/tools.py`)

- DuckDB opened with `read_only=True` on every call (writes are rejected by the engine; tested).
- No free-form SQL tool. Queries are fixed templates; identifiers come from allow-lists; values are bound parameters.
- Input validation: months `YYYY-MM` within 2024-01..2025-12, state codes, dimensions, numeric bounds for scenarios.
- All tools annotated `readOnlyHint=true, destructiveHint=false`.
- No credentials, network or file-system access beyond the project database and reports.

Tools: `list_metric_definitions`, `get_portfolio_summary`, `get_state_performance`, `get_risk_segment_performance`,
`get_loss_ratio`, `get_claim_frequency`, `get_claim_severity`, `get_characteristic_performance`, `get_conversion_rates`,
`get_retention_rates`, `compare_pricing_scenarios`, `validate_analytical_result`, `get_data_quality_report`.

## Configure Claude Code

```powershell
# prerequisites: pipeline run (data/insurance.duckdb exists), Genie space created (genie/space_id.txt)
.\.venv\Scripts\python.exe mcp\configure_claude.py      # writes .mcp.json (git-ignored; contains workspace URL)
claude                                                  # approve the project MCP servers when prompted, then /mcp
```

`configuration.example.json` shows the structure with placeholders. The generated file uses absolute paths: with a
relative path the `headersHelper` failed ("did not return a valid value") because its shell did not start in the project
directory (see `docs/development_log.md`).

## Evidence of successful calls

`docs/evidence/claude_code_mcp_session.jsonl` is the stream-JSON transcript of a headless Claude Code run:

```powershell
claude -p "<prompt>" --mcp-config .mcp.json --strict-mcp-config `
  --allowedTools "mcp__insurance-analytics" "mcp__databricks-genie" --output-format stream-json --verbose
```

Sequence recorded: both servers `connected` -> `mcp__databricks-genie__query_space_*` -> `poll_response_*` (Genie SQL +
result: 2025 loss ratio 0.679941) -> `mcp__insurance-analytics__validate_analytical_result` (independent Pandas value
0.6799410, relative difference 7e-8, **PASS**) -> `get_state_performance`. The first attempt
(`..._attempt1_genie_auth_failed.jsonl`) shows the Genie server in `needs-auth` state before the fix.

Automated protocol test: `tests/test_mcp.py::test_mcp_protocol_lists_and_calls_tools` starts the server over stdio with the
MCP client SDK, lists tools, checks read-only annotations, calls a tool, and confirms invalid input returns an error.
