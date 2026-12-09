"""Local MCP server: input validation, read-only enforcement, cross-implementation agreement, protocol."""
from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
from pathlib import Path

import duckdb
import pytest

from tests.conftest import ROOT, requires_full_data

_spec = importlib.util.spec_from_file_location("insurance_mcp_tools", ROOT / "mcp" / "tools.py")
tools = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tools)


@pytest.mark.parametrize("kwargs", [
    {"start_month": "2023-12"}, {"end_month": "2026-01"}, {"start_month": "2025-13"}, {"start_month": "24-01"},
    {"start_month": "2025-06", "end_month": "2025-01"},
])
def test_invalid_periods_rejected(kwargs):
    with pytest.raises(tools.ToolInputError):
        tools._period(kwargs.get("start_month"), kwargs.get("end_month"))


@pytest.mark.parametrize("dim", ["policy_id", "state; DROP TABLE claims", "1=1", ""])
def test_dimension_allow_list_blocks_injection(dim):
    with pytest.raises(tools.ToolInputError):
        tools.get_loss_ratio(dimension=dim)


def test_state_validation():
    assert tools._state("fl") == "FL"
    with pytest.raises(tools.ToolInputError):
        tools._state("CA")


def test_no_free_form_sql_tool_exposed():
    names = {f.__name__ for f in tools.ALL_TOOLS}
    assert not any("sql" in n or "query" in n or "execute" in n for n in names)


@requires_full_data
def test_database_connection_is_read_only():
    con = duckdb.connect(str(tools.DB_PATH), read_only=True)
    with pytest.raises(duckdb.Error):
        con.execute("DELETE FROM claims")
    con.close()


@requires_full_data
def test_state_tool_matches_pandas_engine():
    from src import calculate_metrics as M
    out = tools.get_state_performance()
    pdf = M.performance_by(M.load_clean(), ["state"]).set_index("state")
    for row in out["rows"]:
        assert row["loss_ratio"] == pytest.approx(pdf.loc[row["state"], "loss_ratio"], rel=1e-9)
        assert row["claim_count"] == pdf.loc[row["state"], "claim_count"]


@requires_full_data
def test_portfolio_summary_matches_pandas_for_2025():
    from datetime import date
    from src import calculate_metrics as M
    out = tools.get_portfolio_summary("2025-01", "2025-12")["metrics"]
    exp = M.portfolio_summary(M.load_clean(), date(2025, 1, 1), date(2025, 12, 31))
    for k in ("earned_premium", "incurred_loss", "loss_ratio", "claim_frequency", "claim_severity",
              "quote_to_bind_rate", "retention_rate", "written_premium"):
        assert out[k] == pytest.approx(exp[k], rel=1e-9), k
    assert out["policies_in_force_end"] == exp["active_policies_at_period_end"]


@requires_full_data
def test_validate_tool_pass_and_fail():
    from src import calculate_metrics as M
    true_lr = M.portfolio_summary(M.load_clean())["loss_ratio"]
    assert tools.validate_analytical_result("loss_ratio", true_lr)["status"] == "PASS"
    bad = tools.validate_analytical_result("loss_ratio", true_lr * 1.05)
    assert bad["status"] == "FAIL" and bad["relative_difference"] == pytest.approx(0.05, rel=1e-6)


@requires_full_data
def test_pricing_tool_static_math():
    out = tools.compare_pricing_scenarios([0.0, 0.05])
    cur, up = out["rows"]
    assert up["modeled_loss_ratio"] == pytest.approx(cur["modeled_loss_ratio"] / 1.05)
    with pytest.raises(tools.ToolInputError):
        tools.compare_pricing_scenarios([5.0])


@requires_full_data
def test_mcp_protocol_lists_and_calls_tools():
    """Start the real server over stdio and call it with the MCP client SDK."""
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    async def run():
        params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "mcp" / "server.py")], cwd=str(ROOT))
        async with stdio_client(params) as (r, w):
            async with ClientSession(r, w) as s:
                await s.initialize()
                listed = await s.list_tools()
                names = {t.name for t in listed.tools}
                ok = await s.call_tool("get_conversion_rates", {"dimension": "state"})
                bad = await s.call_tool("get_retention_rates", {"dimension": "ssn"})
                return names, listed.tools, ok, bad

    names, tool_list, ok, bad = asyncio.run(run())
    assert {"get_portfolio_summary", "validate_analytical_result", "compare_pricing_scenarios"} <= names
    assert all(t.annotations and t.annotations.read_only_hint for t in tool_list)
    payload = json.loads(ok.content[0].text)
    assert len(payload["rows"]) == 10
    assert bad.is_error
