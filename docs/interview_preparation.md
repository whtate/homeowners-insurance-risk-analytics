# Interview Preparation

Questions a Pricing & Risk Analyst interviewer is likely to ask about this project, with answers grounded in what
was actually built. Practice saying them in your own words, and do the [manual validation exercises](manual_validation_exercises.md)
first so you can defend the numbers.

## Project overview

**1. Walk me through the project in two minutes.**
I built a synthetic homeowners book (10 Southeast/Sun Belt states, 24 months, about 25k policies and 5k claims) with
realistic mechanics: renewals, monthly earned exposure, random catastrophe events, claim development and an imperfect
rating plan. I loaded it into a constrained relational database and into Databricks Delta tables. I computed the core
pricing metrics in SQL and Pandas, configured Databricks Genie with formal metric definitions, and asked it ten business
questions. Then I validated every Genie answer against independent SQL, Pandas and MCP calculations. Genie's arithmetic was
right in every value I checked, but it made one narrative error and three interpretation errors. Finally I turned the
results into prioritized, hedged recommendations.

**2. Why synthetic data?**
No real policy and claim data is public at this grain. Synthetic data also let me build in known mechanisms (such as
under-rated roof age) and confirm the analysis detects them. The trade-off is that findings describe the simulation, and
I keep generator assumptions separate from findings in the methodology.

**3. What would you do differently with real data?**
Add IBNR and loss development, trend to a common cost level, use catastrophe-model average annual loss instead of
experience for the catastrophe load, apply credibility weighting, and control for mix changes before comparing years.

## Metrics

**4. Define loss ratio. Which premium?**
Incurred losses divided by *earned* premium for the same period. Incurred is paid plus case reserves. Losses are assigned
by accident date and valued at 2025-12-31. Earned premium matches losses to the coverage actually provided; written
premium would overstate the denominator in a growing book.

**5. Why ratio of sums instead of averaging state loss ratios?**
Averaging gives a small state the same weight as TX. In this data the average of state loss ratios is 73.4%, while the true
portfolio loss ratio is 69.3%. My validation report includes that as a deliberate wrong-method check.

**6. How do you compute frequency, and why exposure?**
Claims (excluding closed-without-payment) divided by earned house-years. A policy in force for 3 months is 0.25 exposure.
Counting policies would understate frequency for new and cancelled business. Portfolio frequency is 17.2 per 100 house-years.

**7. Why exclude Closed Without Payment claims?**
They carry no loss, typically because the loss was below the deductible or the claim was denied. Including them inflates
frequency and deflates severity. Including them would count 5,119 claims instead of 4,508.

**8. How did you measure retention?**
At the term level: renewed terms divided by terms that reached a renewal decision (renewed, customer non-renewed, company
non-renewed). Using the policies table's latest status would mix pending and cancelled policies with renewal decisions.

## Data and SQL

**9. Why a separate policy_terms table?**
Policies renew annually with a new premium. Without a term table you can't get written premium by term or measure
renewal outcomes without duplicating policy rows.

**10. What is the fan-out problem? Did you hit it?**
Joining claims to monthly exposure repeats each claim once per exposure month. In this data it inflates incurred losses
17.2x ($1.32B vs $76.8M). The fix is to aggregate losses and premium separately at the same grain, then join. My
`v_monthly_performance` view does that with a FULL OUTER JOIN of two aggregates.

**11. What data-quality issues did you find?**
Duplicate quotes and exposure rows, lowercase state codes, nonstandard claim-type labels, missing construction type and
missing property age. I deduplicated, standardized, labeled missing construction as "Unknown", and left property age
NULL rather than imputing it. 48 post-cleaning checks cover keys, reconciliation (incurred = paid + reserve, transactions
sum to claim totals) and date logic.

**12. Why DuckDB locally and Databricks in the cloud?**
DuckDB enforces PK/FK/CHECK constraints and runs the same view SQL as Databricks SQL, so I could validate the cloud load
against a local source of truth. Databricks provides Unity Catalog, Delta, Genie, dashboards and jobs.

## Analysis

**13. What drives the high loss ratio states?**
Catastrophes. LA, MS and AL have non-catastrophe loss ratios at or below the portfolio's; their excess is 65-75%
catastrophe losses. Two years of catastrophe experience isn't credible, so I recommend comparing with modeled average
annual loss rather than changing base rates.

**14. How do you know roof age matters and isn't just a proxy for state?**
I fit a Poisson GLM with a log-exposure offset, controlling for state, construction, deductible, property age and
geography. Roof age remained significant: 1.18x frequency per 10 years (95% CI 1.14 to 1.23). Pearson chi-square/df was 0.99, so
there was no overdispersion. Because policies in a rating zone share catastrophe events, I also refit with standard errors
clustered by zone: the interval barely moved (1.14 to 1.22). It is still a descriptive model on two years of data, not a rating plan.

**15. What would a severity model look like?**
A Gamma GLM with log link on claim-level incurred, possibly with catastrophe claims modeled separately, then combined with
frequency into a pure premium.

**16. Interpret the +5% pricing scenario.**
Holding exposure and losses constant, the 2025 loss ratio goes from 68.0% to 64.8% (68.0 / 1.05). That is mechanical. It
ignores customer response, adverse selection, expenses, the time it takes for rate to earn in, and regulatory approval. With a
7% severity trend, a 5% increase is not enough: the modeled loss ratio rises to 69.3%, and about 7% is needed just to stay at 68.0%. I never call premium minus losses "profit"; it's a
loss margin before expenses.

## AI tools and validation

**17. How did you configure Genie?**
Through the API: 13 curated tables and views with Unity Catalog comments, one instruction block with formal metric
definitions and join rules, join specs, three SQL measures, a filter and seven example queries. The 10 evaluation
questions were benchmarks only, *not* examples, so Genie couldn't just replay my SQL.

**18. What did Genie get wrong?**
Its numbers were right in all 151 computed values I checked. The errors were in interpretation. Q5: it set its own thresholds (loss ratio under 60%, growth over 70%), then listed
Florida, which has 69.6% growth. Under its own thresholds the right list was AZ, NC, SC and TN, so Florida was the only error. Q4: it silently restricted the answer to 2025. Q6: it drew conclusions
from cells with one claim. Q3: it omitted the immaturity caveat. So I validate the framing and narrative, not just the arithmetic.

**19. How did you validate Genie independently?**
Six sources: base-table SQL in DuckDB (Genie used views), the same SQL on Databricks, Pandas computed from definitions,
the MCP tools, an Excel workbook (Power Query aggregation + SUMIFS; 47 checks, all PASS), and hand-calculated test fixtures. Tolerances: 1e-6 on ratios, one cent on dollars. 170 checks are
recorded in `reports/validation_report.csv`.

**20. What is MCP and why use it here?**
Model Context Protocol is a standard way to give an AI agent tools. I used two servers. One is Databricks' managed Genie
MCP endpoint, so Claude Code could ask Genie. The other is my own read-only server with 13 governed metric tools, including
one that independently recomputes any metric. I deliberately did not connect Databricks' managed SQL MCP endpoint because
it allows write queries.

**21. How did you keep this secure?**
Authentication used the existing Databricks CLI OAuth profile; no tokens were stored in the repo. The Genie MCP
connection gets a short-lived token at connect time through a header helper. The local MCP server opens the database read-only
and offers no free-form SQL. Captured evidence was redacted for user ids and local paths, and I scanned for secrets before committing.

**22. How much did you rely on Claude Code, and how do you know the code is right?**
Claude Code wrote most of the code under my direction. Correctness rests on 77 automated tests (including a hand-calculated
fixture), 48 data checks, 170 cross-source validation checks, a reproducibility check, and my own manual exercises. The
development log lists 23 real errors found and fixed, including a silent string truncation that made retention exactly 100%.

## Business communication

**23. If a manager asked "should we raise rates in Louisiana?", what would you say?**
"The data shows Louisiana's loss ratio is 141% over two years, but nearly all of the excess is hurricane losses, and two
years isn't enough to price catastrophe risk. Before deciding, I'd compare these losses with the catastrophe model, review
our coastal concentration, and look at why we convert so many Louisiana quotes. Our prices may be below competitors'."

**24. What's the single most important lesson?**
AI made the SQL fast and mostly correct. The value I add is in definitions, scope and skepticism: knowing which period, which
denominator, which threshold, and whether the sample supports the conclusion.
