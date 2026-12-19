---
name: financial-planning
description: Use when a household needs a budget forecast involving income, expenses, loans, savings, retirement or competing goals.
---

# Forecast a household plan

Use `planner_forecast` for cash flows that interact. If unavailable, summarize
the inputs for the Planner application. A portfolio simulation alone cannot
answer whether the household can afford several goals.

## Prepare one complete request

Read the current tool schema. Ask for missing material inputs before calculating.
Use neutral labels and a single agreed currency. Omit personal details and
contacts. Ask for amounts already converted to that currency. Do not invent
returns, exchange rates or taxes.

| Decision | Fields to verify |
| --- | --- |
| Timeline | `plan.t0`, `horizon_years`, `retirement_year`, dates and indexation rates |
| Cash available | Opening assets, monthly income and expenses, end rules, buffer and pension assumptions |
| Debt | `plan.liabilities` with principal, annual rate, monthly payment, start month and term in months |
| Goals | Unique IDs, amounts in today's money, base year and timing |
| Simulation | Currency, return basis, distribution, seed and `mc_number` |

For offline input use supplied `return_samples.accumulation` and
`return_samples.withdrawal`, each with `start_month` and monthly decimal
returns. Confirm history dates and any date pins. Send the full
`{"request": ...}` on every call. Preserve the original request and signed
result together for anonymous reporting.

**Example.** A household wants a purchase in July 2028 and retirement income
from 2029 while paying off a loan. Include both goals and the loan in one plan.
If the loan term is missing, ask for it. Check that expenses exclude payments
already in liabilities and clarify which expenses the pension replaces.

## Explain the result

State currency, horizon, assumptions and simulation count. Report
`metrics.probability_of_success`, survival and terminal percentiles separately.
For each goal show its ID, timing, nominal amount, affordability (`p_affordable`)
and survival (`p_alive`) where returned. Explain the shortfall risk even when
the median is positive. Do not infer joint success by multiplying goal rates.
Flag missing results and model limitations. Compare alternatives with separate complete requests.
