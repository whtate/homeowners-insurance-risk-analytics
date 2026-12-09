# Resume Deliverables

Every claim below is backed by a tested artifact in this repository (see the README "What is verified" table).
This is a **personal, AI-assisted portfolio project on synthetic data**, not insurance employment. Claude Code wrote most
of the code under my direction; I specified, reviewed and validated it. Not built, so not listed: Power BI report,
severity model.

## 1. One-line project description

Homeowners insurance pricing & risk analytics on a synthetic 25k-policy book (Python, SQL, Databricks), with Databricks
Genie's answers independently validated against SQL, Pandas and Excel.

## 2. Two-line resume bullet

Built an AI-assisted homeowners pricing analytics project (25k policies, 5k claims, 325k exposure records; Python, SQL,
Databricks) and audited Databricks Genie's answers: 151/151 computed values correct, but 4 judgment errors caught.

## 3. Three bullets for a one-page resume

**Homeowners Insurance Risk Analytics** (personal project, synthetic data) | Python, SQL, Databricks, Genie, MCP, Excel
- Analyzed loss ratio, claim frequency and severity, quote-to-bind conversion and retention across 10 states and 24 months (24,914 policies, 5,119 claims, 325,625 exposure records) using Python/Pandas, DuckDB and Databricks SQL; a Poisson GLM linked roof age to +18% claim frequency per 10 years.
- Configured Databricks Genie and connected Claude Code to it through Databricks-managed MCP plus a 13-tool read-only MCP server; across 170 validation checks, Genie's 151 computed values were all correct, but I caught a wrong selection, an unrequested period change, a missing data-maturity caveat and conclusions drawn from one-claim samples.
- Built a Unity Catalog / Delta Lake / PySpark pipeline on serverless Jobs, an AI/BI dashboard, and an Excel model (Power Query, PivotTables, VBA) that matched SQL and Python on 47/47 checks; 48 data-quality checks and 78 automated tests pass.

## 4. Technical skills (used in this project)

Python (pandas, NumPy, statsmodels, matplotlib, Jupyter) · SQL (DuckDB, Databricks SQL; CTEs, window functions, constraints) ·
Databricks (Unity Catalog, Delta Lake, PySpark, serverless Jobs, AI/BI dashboards, Genie) · Model Context Protocol ·
Claude Code · Excel (Power Query, PivotTables, SUMIFS, VBA) · pytest · Git/GitHub

## 5. GitHub repository description (350 characters max)

Synthetic homeowners insurance pricing & risk analytics: loss ratio, frequency, severity, conversion and retention in Python, SQL and Databricks, with Databricks Genie answers (via Claude Code + MCP) independently validated against SQL, Pandas and Excel across 170 checks.

## 6. AI-assisted analytical experience (short explanation)

I used AI in two roles. As a **development tool**, Claude Code wrote most of the code from my specification while I
reviewed outputs and required evidence: tests, independent implementations and a reproducibility check. As an
**analytical tool under evaluation**, I configured Databricks Genie with formal metric definitions and checked every
answer against my own SQL, Python and Excel calculations. Genie's arithmetic was right every time. Its judgment was
not: it invented thresholds, changed the period without saying so, skipped a data-maturity caveat, and drew conclusions
from one-claim samples. An independent review (ChatGPT) of my documentation found further issues, which I investigated
and fixed or explained. My takeaway: AI speeds up the calculation work, and the analyst's value is in definitions,
scope and skepticism.

## 7. 30-second interview explanation

"I built a synthetic homeowners book of about 25,000 policies and analyzed it the way a pricing team would: loss ratio,
frequency and severity by state and risk characteristic, conversion, retention and simple rate scenarios. Then I set up
Databricks Genie to answer the same business questions and audited every answer against my own SQL, Python and Excel.
All 151 numbers it computed were right, but four answers had judgment problems, like inventing thresholds or quietly
changing the time period. Catching that is the part of the job I think matters most."

## 8. Two-minute technical explanation

"The data is synthetic but structured like a real book: policies with annual terms, monthly earned exposure, quotes,
claims with payments and reserves valued at year-end, and random catastrophe events. The rating plan deliberately
under-prices some risks. The raw data has injected defects, and the cleaning step has to find them; 48 checks verify the
result.

Everything is loaded into DuckDB with enforced keys and into Databricks: Unity Catalog, Delta tables built with PySpark,
and a serverless job that validates control totals in the cloud. The metrics follow strict definitions: ratios of sums,
earned premium from exposure, and claims excluding closed-without-payment. Losses and premium are aggregated separately,
because joining claims to monthly exposure inflates losses about 17 times.

The main findings: LA and MS run above 100% loss ratios, but their non-catastrophe loss ratios are normal, so the issue
is catastrophe load. Those states also convert quotes best, which suggests adverse selection. A Poisson GLM shows roof
age adds about 18% claim frequency per decade after controlling for state and construction.

For AI, I configured Genie through its API and connected Claude Code to it through Databricks' managed MCP endpoint,
plus my own read-only MCP server with 13 metric tools. I didn't connect the managed SQL endpoint because it allows writes.
A validation framework compares Genie with base-table SQL, Pandas, Databricks, MCP and an Excel model: 170 checks. All
151 values Genie computed were correct. The failures were judgment: in one answer it made up thresholds and then broke
them. Claude Code wrote most of the code; my part was the specification, the review, and insisting that every claim be
backed by a test or an independent calculation, including when an outside review found mistakes in my own counts."
