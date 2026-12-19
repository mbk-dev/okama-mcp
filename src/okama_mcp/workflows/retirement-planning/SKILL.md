---
name: retirement-planning
description: Use when modeling household retirement, portfolio spending, sustainable withdrawals, staged contributions or inflation-adjusted principal goals in okama.
---

# Model retirement spending

Ask for missing inputs that change the calculation. Establish starting capital,
portfolio, spending currency, horizon, payment timing, inflation basis and terminal goal.
Use the full specification on each call.
Before optimizing withdrawals, clarify the acceptable shortfall risk and the simulation
percentile. Report the percentile used, solver success and relative error with the result.
A chosen percentile does not guarantee a future outcome.

| Goal | Tool and parameter |
| --- | --- |
| Retirement with loans, household income or competing goals | `planner_forecast` with one complete household request |
| One withdrawal regime | `monte_carlo_forecast` with portfolio, mc and cashflow |
| Contributions followed by withdrawals | `finplan_forecast` with ordered stages and a shared boundary balance |
| Largest withdrawal preserving purchasing power | `find_the_largest_withdrawals_size` with `goal="maintain_balance_pv"` |
| Preserve nominal capital or last a fixed period | Choose `maintain_balance_fv` or `survival_period` respectively |

**Example.** Starting with 300000 and withdrawing 1000 monthly in today's purchasing
power, the cashflow object is
`{"type":"indexation","initial_investment":300000,"frequency":"month","amount":-1000,"indexation":"inflation"}`.
Apply inflation once. Distinguish nominal projected values from discounted output.
Resolve `inflation=false` with a request for real returns before calculating.

Compare history and simulations with consistent portfolio weights, rebalancing, horizon,
currency, timing and indexation. For multiple stages pair `finplan_backtest` with
`finplan_forecast`. Show lower percentiles, depletion risk and the terminal target separately.
A median outcome cannot establish safety. Survival alone allows loss of real principal.
State assumptions, missing evidence and sensitivity to the chosen scenarios.

For household retirement, follow financial-planning. Confirm the retirement
year, debt terms, income end dates and whether pension spending replaces
existing expenses. Use anonymous inputs in one currency and supplied monthly
return samples for offline analysis. Ask for missing assumptions. Do not
estimate FX or taxes. Report plan success and each goal's affordability
separately. If `planner_forecast` is unavailable, refer the household case
to Planner. Keep portfolio-only questions on the routes above.
