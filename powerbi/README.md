# Power BI

**Status: not built.** Power BI Desktop (Microsoft Store version) is installed on the build machine, but building and
verifying a `.pbix` needs the desktop GUI, which this automated build could not drive reliably. Nothing here is claimed
as a working Power BI report. What exists:

- `measures.dax`: DAX measures written to the project's metric definitions (ratio of sums, Closed Without Payment excluded, renewal decisions by expiration date). **Not yet loaded or tested.**
- The build guide below (about 30-45 minutes by hand). Once built, check the numbers against `reports/key_figures.json`, then update this file and `docs/implementation_status.md`.

## Build guide

1. `python -m src.export_excel_feed` writes the CSVs to `data/excel_feed/`.
2. **Get data > Text/CSV**: load `monthly_exposure.csv` (rename the table **Exposure**), `claims.csv` (**Claims**), `policy_terms.csv` (**PolicyTerms**), `quotes.csv` (**Quotes**), `policies.csv` (**Policies**) and `customers.csv` (**Customers**). Set date columns to Date, amounts to Decimal, and locale English (United States).
3. Create the dimensions:
   - `States = DISTINCT ( UNION ( VALUES ( Policies[state] ), VALUES ( Quotes[state] ) ) )`
   - `Date = CALENDAR ( DATE ( 2023, 1, 1 ), DATE ( 2026, 12, 31 ) )`, then add Year and Month columns and mark it as a date table.
4. Relationships (single direction, many-to-one):
   - Exposure, Claims and PolicyTerms -> Policies on `policy_id`; Policies -> Customers on `customer_id`
   - Policies -> States and Quotes -> States on `state`
   - Date -> Exposure[reporting_month], Claims[claim_date], Quotes[quote_date] and PolicyTerms[term_effective_date] (all active)
   - Date -> PolicyTerms[term_expiration_date] (**inactive**; used by the retention measures)
   - Do **not** relate Claims to Exposure (fan-out).
5. Paste the measures from `measures.dax`. Create a what-if parameter **Premium Change** (-0.05 to 0.15, step 0.05).
6. Suggested pages: KPI cards; loss ratio by state (bar); monthly loss ratio and frequency (two line charts, not a dual axis); loss ratio by risk segment; quote-to-bind by state and channel; retention by payment plan; scenario page with the what-if slicer.
7. Check (24 months, no filters): loss ratio 69.3%, frequency 17.2 per 100, severity $17,041, quote-to-bind 18.7%, retention 87.5%; 2025 modeled loss ratio at +5% = 64.8%.
