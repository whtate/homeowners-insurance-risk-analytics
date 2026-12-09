# Business Recommendations

**Synthetic data.** These are analyst recommendations for *further investigation*, written as they would be for a
pricing team. They are not actuarial rate recommendations. Each item separates what was **observed** (a computed fact),
what is **hypothesized** (one explanation consistent with it), and what is **recommended** (the next analytical step).

Because the generator contains some of these mechanisms (see `methodology.md`), finding them shows the analysis can detect
them. It is not evidence about any real market.

---

## 1. Catastrophe-exposed states: LA, MS, AL

**Observed**
- 24-month loss ratios: LA 141.2%, MS 112.1%, AL 85.6% vs portfolio 69.3%.
- Non-catastrophe loss ratios: LA 35.0%, MS 31.4%, AL 30.2%, all at or below the portfolio's 35.3%.
- Catastrophe losses are 75%, 72% and 65% of incurred losses in these states.
- Year-to-year volatility is high: AL 33% (2024) to 113% (2025); MS 133% to 102%.

**Hypothesis:** the catastrophe load in the rate (or the exposure concentration) is inadequate. Alternatively, these two
years were simply worse than average. Two years cannot distinguish between those explanations.

**Recommendation**
- Compare the catastrophe experience with modeled average annual loss by state and zone. This is the standard approach, since experience alone is not credible for catastrophes.
- Review coastal-zone concentration (geographic risk score 70+ runs at an 89.4% loss ratio vs 62.3% below 30) and the hurricane deductible structure.
- Do not draw base-rate conclusions from the non-catastrophe loss ratio alone.

## 2. Conversion and retention signals of adverse selection

**Observed**
- LA and MS have the highest quote-to-bind rates (23.6%, 22.9%; portfolio 18.7%) and the highest loss ratios.
- LA has the lowest retention (76.9%) and the most company non-renewals (32).
- Across states, Spearman correlation between conversion and loss ratio is positive (notebook 02; n = 10, weak evidence).

**Hypothesis:** quotes priced below competitors convert more often, and in these states they are also under-priced for the risk.

**Recommendation:** monitor conversion by state and tier against loss ratio. Investigate competitor rate levels. Treat
rapid unplanned growth in a high-loss-ratio state as an early-warning indicator.

## 3. Rating-plan relativities: roof age and tier

**Observed**
- Loss ratio by roof age: 62% (0-5 years), 65%, 66%, 78%, 89% (21+ years).
- Poisson GLM controlling for state, construction, deductible, property age and geography: **1.18x claim frequency per 10 years of roof age** (95% CI 1.14-1.23). Also 1.12x per 10 points of geographic risk score, and masonry and superior construction 14-25% lower than frame.
- Loss ratio by underwriting tier rises from Preferred (61.6%) to High Risk (79.9%).

**Hypothesis:** the rating plan under-weights roof age, and territory differentiation is capped too tightly. (In the
generator this is true by construction: roof age is under-rated and the geographic factor is capped.)

**Recommendation:** have actuarial staff review roof-age and territory relativities using a full frequency-severity GLM
with appropriate credibility. Consider roof-age-based underwriting rules for roofs over 20 years.

## 4. Growth candidates

**Observed:** using an explicit screen (24-month loss ratio *and* non-catastrophe loss ratio below the portfolio's):

| State | LR | Non-cat LR | WP growth | Retention | Quote-to-bind |
|---|---|---|---|---|---|
| NC | 53.4% | 35.2% | +72.8% | 91.5% | 15.2% |
| FL | 50.1% | 23.3% | +69.6% | 85.4% | 18.5% |

Under a different screen (loss ratio below the portfolio's 69.3% *and* premium growth above the portfolio's +74.4%), AZ, SC and TN qualify, but non-catastrophe loss
ratios above the portfolio's (41-49%). For them, the attritional (non-catastrophe) experience is the concern.

**Recommendation:** NC and FL warrant further study for controlled growth. That study should cover catastrophe-model
capacity (FL in particular), rate adequacy and competitor position. The conclusion is sensitive to the screen chosen; the
same data with different thresholds gives a different list (see Genie Q5 vs Q10 in `genie/configuration.md`).

## 5. Retention

**Observed:** escrow 90.3%, annual 86.3%, monthly installments 82.9%; the Agent channel converts best (23.4% vs 16.2% online).

**Recommendation:** investigate monthly-pay retention (billing friction or price sensitivity), and measure retention
after rate changes once renewal-level rate data is available.

## 6. Pricing scenarios

**Observed (2025, static):** -5% gives a 71.6% loss ratio; current 68.0%; +5% gives 64.8%; +10% gives 61.8%; +15% gives 59.1%.
With *illustrative* elasticities, total premium changes by less than 1% for any increase, because volume falls.

**Recommendation:** any rate action needs a proper indication: trend, development, expense and catastrophe loads,
credibility, and regulatory filing. The scenario tool only shows the mechanical sensitivity, plus the point that a 7%
severity trend more than offsets a 5% increase (modeled 69.3% vs 68.0% today); about 7% is needed just to hold the loss ratio flat.

## 7. Data and reporting

- Add IBNR / development factors. Nov-Dec 2025 understate losses.
- Keep metric definitions centralized (`genie/business_definitions.md`). The validation showed that most AI risk sits in interpretation, so curated views with documented definitions should be the only source for AI tools.
- Require stated periods, thresholds and sample sizes in any AI-generated answer before it is used.
