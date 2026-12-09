# Business Metric Definitions

These definitions are the single standard used by the SQL views, the Pandas engine, the MCP tools, the
Genie instructions, and the Excel workbook. **All ratios are ratios of sums** (`SUM(numerator) / SUM(denominator)`
over the same period and dimension). Averaging monthly, state or policy ratios is incorrect.

Reporting window: **2024-01-01 to 2025-12-31** (24 calendar months). Valuation (evaluation) date for claims: **2025-12-31**.
Division by zero returns NULL / NaN (never 0, never an error).

| Metric | Definition | Numerator | Denominator | Period basis | Unit |
|---|---|---|---|---|---|
| Earned premium (EP) | Premium earned while coverage was in force | `SUM(monthly_exposure.earned_premium)` | - | `reporting_month` | USD |
| Written premium (WP) | Full-term premium of terms that start in the period | `SUM(policy_terms.written_premium)` | - | `term_effective_date` | USD |
| Earned exposure (EE) | Insured time; one home insured for a full year = 1.0 | `SUM(monthly_exposure.earned_exposure)` | - | `reporting_month` | house-years |
| Paid losses | Loss payments to the valuation date, net of deductible | `SUM(claims.paid_loss)` | - | `claim_date` (accident date) | USD |
| Outstanding reserves | Case reserves on open claims at the valuation date | `SUM(claims.outstanding_reserves)` | - | `claim_date` | USD |
| Incurred losses | Paid + outstanding case reserves (no IBNR) | `SUM(claims.incurred_loss)` | - | `claim_date` | USD |
| Claim count | Reported claims, **excluding `Closed Without Payment`** | `COUNT(claims)` where status <> CWP | - | `claim_date` | claims |
| **Loss ratio** | Losses per dollar of earned premium | incurred losses | earned premium | same period, accident basis | % |
| Non-catastrophe loss ratio | Loss ratio excluding catastrophe-coded claims | incurred - cat incurred | earned premium | same | % |
| **Claim frequency** | Claims per unit of exposure | claim count | earned exposure | same | claims per house-year (x100 = per 100 house-years) |
| **Claim severity** | Average cost per counted claim | incurred losses | claim count | same | USD per claim |
| Loss cost (pure premium) | Losses per unit of exposure | incurred losses | earned exposure | same | USD per house-year |
| **Quote-to-bind conversion** | Share of quotes that became policies | quotes with `conversion_status = 'Bound'` | all quotes | `quote_date` | % |
| Voluntary retention rate | Retention among customer decisions only | terms with `renewal_outcome = 'Renewed'` | terms with outcome in (Renewed, Customer Non-Renewed) | `term_expiration_date` | % |
| **Retention rate** | Share of renewal decisions that renewed | terms with `renewal_outcome = 'Renewed'` | terms with outcome in (Renewed, Customer Non-Renewed, Company Non-Renewed) | `term_expiration_date` | % |
| Policies in force (PIF) | Policies active at month end | `COUNT(monthly_exposure)` where `policy_status = 'Active'` | - | month | policies |
| **Policy growth** | Change in PIF | PIF at Dec-2025 | PIF at Dec-2024 | year-end | % (minus 1) |
| **Premium growth** | Change in written premium | WP 2025 | WP 2024 | calendar year | % (minus 1) |
| New policies | Policies first written in the period | `COUNT(policies)` by `original_inception_date` | - | inception date | policies |

## Inclusion rules and common errors these definitions prevent

| Rule | Why it matters |
|---|---|
| Earned premium comes **only** from `monthly_exposure` | `policies.annual_premium` is the latest term's *written* annual premium; using it as EP overstates premium for partial-year policies and ignores renewals. |
| Losses are assigned by **accident date** (`claim_date`) | Mixing report date and accident date misaligns losses with the premium that paid for the coverage. |
| Never join `claims` to `monthly_exposure` and then sum | Each claim repeats once per exposure month (fan-out). In this data that join inflates incurred losses 17.2x ($1.32B vs $76.8M). Aggregate separately, then join (`v_monthly_performance`). |
| Never join `claim_transactions` to `claims` and sum claim-level amounts | Each claim has 2-5 transactions; claim amounts would be multiplied. |
| Exclude `Closed Without Payment` from claim counts | CWP claims (below deductible / denied) carry no loss; counting them understates severity and overstates frequency. |
| Retention uses `policy_terms`, not `policies.renewal_status` | `policies` holds one row per policy (latest state); it cannot give the number of renewal decisions in a period. Mid-term cancellations and pending terms are not renewal decisions. |
| Frequency uses exposure, not policy counts | A policy in force for 1 month is 1/12 of a house-year; counting policies overstates the denominator for new and cancelled business. |
| Latest months are immature | Claims reported after 2025-12-31 are missing (IBNR) and open reserves will develop; flag Nov-Dec 2025. |

## Claim-count convention (frequency and severity)

The same claim count is used as the **frequency numerator** and the **severity denominator**: reported claims with an
accident date in the period, **excluding `Closed Without Payment`** (open claims with case reserves are included).
Incurred losses include every claim; Closed Without Payment claims carry $0 incurred, so excluding them changes counts
only. Exposure is earned house-years for the same months. All values are valued at 2025-12-31 (claims not yet reported
are absent: no IBNR).

Why: frequency x severity should equal loss cost (incurred / exposure) for the same claim set. Counting zero-payment claims
raises frequency and lowers severity by the same factor and blurs the severity trend. Other conventions are common in
practice and give different levels, so the convention must always be stated (24 months, this data):

| Convention | Claims | Frequency per 100 house-years | Severity |
|---|---|---|---|
| **Project: reported, excluding Closed Without Payment** | 4,508 | **17.2** | **$17,041** |
| All reported claims (incl. Closed Without Payment) | 5,119 | 19.5 | $15,007 |
| Claims with a payment to date | 4,214 | 16.0 | - |

## Retention convention

Retention is measured on **renewal decisions in `policy_terms`** (terms expiring in the period), never on policy counts.
The headline **retention rate includes company non-renewals in the denominator**: it is the share of the book reaching
a renewal decision that renewed (87.5%). **Voluntary retention** excludes company non-renewals and reflects customer choice
only (88.2%; 146 company non-renewals in 24 months). Mid-term cancellations and pending terms are not renewal decisions and
are excluded from both.

## Pricing scenario convention

For a hypothetical premium change *r* with all else constant: modeled loss ratio = incurred losses / (earned premium x (1 + r)).
This is a static, simplified calculation (no customer response, expenses, reinsurance, catastrophe modeling or regulation) and is not
an actuarial rate indication. "Premium minus losses" is reported as *loss margin before expenses*, never as profit.
