# Genie Analytical Prompts

The 10 evaluation questions were asked verbatim, each in a new Genie conversation (`genie/run_questions.py`).
Genie's SQL is in `generated_queries/qNN.sql`; raw responses in `responses/qNN.json`.

| # | Prompt | Genie behavior |
|---|---|---|
| 1 | Which states have the highest loss ratios? | SQL on `v_monthly_performance`, ratio of sums, RANK() |
| 2 | Which states have the lowest loss ratios? | Same, ascending |
| 3 | What are the monthly trends in claim frequency and severity? | Monthly frequency per 100 house-years and severity |
| 4 | Which risk segments demonstrate unfavorable performance? | Loss ratio by segment, **restricted to 2025 on its own** |
| 5 | Which states have favorable loss ratios and strong premium growth? | Read `v_state_scorecard`; narrative invented thresholds |
| 6 | Which property characteristics are associated with higher claim costs? | 5-way grouping on `v_policy_performance` |
| 7 | How do quote-to-bind conversion rates vary across states? | Ratio by state from `v_quote_conversion` |
| 8 | Which customer segments demonstrate strong retention? | Channel x age band x payment plan from `v_renewal_outcomes` |
| 9 | How would a hypothetical 5% premium increase affect modeled loss ratios, holding all other assumptions constant? | 2025 base, losses / (EP x 1.05) |
| 10 | Which markets warrant further investigation for profitable growth? | **Asked for clarification (no SQL)** |
| 10b | *Follow-up:* "Use states. Favorable means a 24-month loss ratio below the portfolio loss ratio and a non-catastrophe loss ratio below the portfolio non-catastrophe loss ratio; then rank those states by 2025 vs 2024 written premium growth and also show retention rate and quote-to-bind rate." | CTE with portfolio benchmarks; NC, FL |

## Prompting lessons

1. **Name the period.** Q4 shows Genie will choose one if you don't. Ask "over January 2024 - December 2025" or "for 2025".
2. **Define "favorable" and "strong".** Q5 shows Genie will invent thresholds. Q10b shows it computes correctly once criteria are explicit.
3. **Ask one dimension at a time** for characteristic analysis, and ask for claim counts alongside averages (Q6).
4. **Ask for the numerator and denominator** with each ratio; the space instructions request this, which made every value auditable.
5. **Read the result table, not only the narrative.** The Q5 narrative contradicted its own table.

## Prompt used through MCP (Claude Code)

"What is the overall portfolio loss ratio for calendar year 2025? Show incurred losses and earned premium."
Genie returned 0.679941 via the Databricks-managed MCP tool `query_space_<id>` / `poll_response_<id>`; Claude Code then
validated it with the local MCP tool `validate_analytical_result` (PASS). Evidence: `docs/evidence/claude_code_mcp_session.jsonl`.
