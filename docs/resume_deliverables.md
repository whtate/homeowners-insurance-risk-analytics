# Resume Deliverables

Only technologies that were actually used successfully in this project are listed. Items marked *(Phase 2)* may be
added only after they are built and verified; check `implementation_status.md` first.

## Project title

**Homeowners Insurance Pricing & Risk Analytics (AI-Assisted, Independently Validated)**

## Resume bullets (choose 3-4)

- Built an end-to-end homeowners insurance analytics project on a 25k-policy, 5k-claim synthetic book (10 states, 24 months), computing loss ratio, frequency, severity, conversion and retention with Python/Pandas and SQL (DuckDB, Databricks SQL).
- Engineered a Databricks pipeline (Unity Catalog, Delta tables, PySpark, serverless Jobs) with automated data-quality and control-total validation (48 local and 38 in-cloud checks).
- Configured Databricks Genie with formal metric definitions, join rules and benchmarks; independently validated 10 AI-generated analyses across 170 cross-source checks. Numbers were correct, but I caught 1 narrative error and 3 interpretation flaws (scope drift, invented thresholds, non-credible samples).
- Built a read-only MCP server (13 governed metric tools) and connected Claude Code to Databricks' managed Genie MCP with OAuth, so an AI agent's answer could be validated in the same workflow.
- Identified catastrophe-driven loss ratios (LA 141%, MS 112%) with adverse-selection signals, and roof age as a key frequency driver (Poisson GLM: +18% per 10 years, 95% CI 14-23%), and translated them into hedged, prioritized recommendations.
- Built an Excel workbook (Power Query over 325k exposure rows, PivotTables, VBA automation) and a Databricks AI/BI dashboard; the Excel results matched SQL and Python on all 47 cross-checks.
- Modeled premium-change scenarios with documented assumptions and exclusions, showing that a 7% severity trend offsets most of a 5% rate increase.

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
