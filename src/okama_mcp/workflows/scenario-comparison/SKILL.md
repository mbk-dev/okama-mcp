---
name: scenario-comparison
description: Use when comparing household assumptions, retirement ages, goal dates or shared versus per-goal portfolios.
---

# Identify what changes

Inspect available tools and their input schemas. Keep labels anonymous. Ask for
any missing assumption and agree on the baseline, variant and comparison unit.

| Question | Method |
| --- | --- |
| Change retirement, income, debt, spending or goal timing | Two independent `planner_forecast` calls |
| Isolate shared versus goal portfolios | One `planner_compare_modes` call with matched inputs |

## Changed assumptions

For retirement at 60 versus 65, confirm the corresponding calendar years
without requesting a birth date. For example, use 2029 and 2034 in a common
2026–2037 horizon. Copy the entire request, change `plan.retirement_year`
and check income end rules and retirement-linked expenses. Send each complete
request separately. Reuse history, currency, simulation count and seed where
possible. Explain all differences, including automatic changes in income duration.
If several inputs changed, attribute the outcome to the whole scenario.

## Controlled portfolio comparison

Supply complete `baseline` (single) and `variant` (per_goal) requests with
identical household plan, goals, currency, joint history, seed and `mc_number`.
Use explicit segment allocations with matching opening totals. Hold strategies
and allocation fixed to isolate the mode. Check returned `policy` and
`risk_structure` before interpreting differences. If strategies differ, explain
the confounding change. Correct mismatched inputs with the user before retrying.
If the comparison tool is absent, refer to Planner or describe the trade-offs.
Two forecasts cannot establish a controlled mode effect.

## Present the trade-off

Show each case and the variant minus baseline delta for success, terminal
percentiles and each goal by ID. Use percentage points for probability
changes. Label the currency and horizon. Highlight unmet amounts and lower
funding probabilities even when terminal wealth rises. Keep each signed
forecast paired with its exact input for any subsequent anonymous export.
