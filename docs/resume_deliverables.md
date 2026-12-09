# Resume Deliverables

Every claim below is backed by a tested artifact in this repository (see the README "What is verified" table).
Not built, so not listed: Power BI report, severity model.

## Project title

**Homeowners Insurance Pricing & Risk Analytics (AI-Assisted, Independently Validated)**

## One-line description (resume project heading)

Synthetic homeowners pricing & risk analytics in Python, SQL and Databricks, with Databricks Genie answers independently
validated across 170 checks against SQL, Pandas, MCP tools and an Excel model.

## Short description (2-3 sentences, for applications or portfolio)

Built an end-to-end homeowners insurance analytics project on a synthetic 25k-policy book: data generation and quality
checks, a constrained SQL database, a Databricks Delta pipeline, an AI/BI dashboard, an Excel model (Power Query,
PivotTables, VBA), and loss ratio, frequency, severity, conversion and retention analysis. Configured Databricks Genie
and connected it to Claude Code through MCP, then audited its answers: all 152 computed values were correct, but one
narrative conclusion was wrong and three answers had interpretation flaws. Tested with 76 automated tests and 170
cross-source validation checks.

## Resume bullets (choose 3-4)

- Built an end-to-end homeowners insurance analytics project on a 25k-policy, 5k-claim synthetic book (10 states, 24 months), computing loss ratio, frequency, severity, conversion and retention with Python/Pandas and SQL (DuckDB, Databricks SQL).
- Engineered a Databricks pipeline (Unity Catalog, Delta tables, PySpark, serverless Jobs) with automated data-quality and control-total validation (48 local and 38 in-cloud checks).
- Configured Databricks Genie with formal metric definitions, join rules and benchmarks; independently validated 10 AI-generated analyses across 170 cross-source checks. Numbers were correct, but I caught 1 narrative error and 3 interpretation flaws (scope drift, invented thresholds, non-credible samples).
- Built a read-only MCP server (13 governed metric tools) and connected Claude Code to Databricks' managed Genie MCP with OAuth, so an AI agent's answer could be validated in the same workflow.
- Identified catastrophe-driven loss ratios (LA 141%, MS 112%) with adverse-selection signals, and roof age as a key frequency driver (Poisson GLM: +18% per 10 years, 95% CI 14-23%), and translated them into hedged, prioritized recommendations.
- Built an Excel workbook (Power Query over 325k exposure rows, PivotTables, VBA automation) and a Databricks AI/BI dashboard; the Excel results matched SQL and Python on all 47 cross-checks.
- Modeled premium-change scenarios with documented assumptions and exclusions, showing that a 7% severity trend more than offsets a 5% rate increase.

## Skills line

Python (pandas, NumPy, statsmodels, matplotlib), SQL (window functions, CTEs, constraints), DuckDB, Databricks (Unity Catalog,
Delta, PySpark, SQL warehouse, Jobs, Genie, managed MCP), Model Context Protocol, Claude Code, Jupyter, pytest, Git/GitHub.
Excel (Power Query, PivotTables, VBA), Databricks AI/BI dashboards. *(Power BI: not built - do not list.)*

## LinkedIn / portfolio summary (short)

> I built a homeowners pricing-and-risk analytics project to practice the workflow of a modern pricing analyst: SQL and
> Python metrics, a Databricks pipeline, and AI tools (Databricks Genie and Claude Code via MCP). Then I tested whether the
> AI's answers were right. Genie's numbers matched my independent calculations every time, but its interpretations didn't
> always hold up: it invented thresholds, changed the period without saying so, and drew conclusions from one-claim samples.
> Validating the framing, not just the math, is the skill I want to bring to a pricing team. (Synthetic data.)

## Interview elevator pitch (30 seconds)

"I built a synthetic homeowners book and analyzed it the way a pricing team would: loss ratio, frequency and severity by
state and risk characteristic, conversion and retention, and simple rate scenarios. I set up Databricks Genie to answer
business questions and then audited every answer against my own SQL and Python. The math was right; the judgment
wasn't always. That's the part I focus on."
