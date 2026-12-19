---
name: stress-testing-portfolios
description: Use when replaying crises, comparing short histories, assessing stale prices or validating proxies for portfolio stress tests.
---

# Stress-test a portfolio

Start with evidence of coverage. For each sleeve inspect `get_asset_history` and
`get_asset_returns`, requesting full data when supported. Record the actual first
and last common observation and gaps. Check suspicious runs of unchanged values
against trading suspensions and missing quotes. If coverage or freshness cannot
be verified, disclose the limit before interpreting drawdown or volatility.

| Situation | Required output |
| --- | --- |
| Unequal history | Compare both portfolios over identical dates, currency and rebalancing rules. Label inception figures separately. |
| Missing episode | Separate actual results from an explicitly named proxy scenario. Confirm proxy substitutions. |
| Overlap | Match sleeves, weights, FX and dividend treatment. Compare the whole overlap **and each calendar year** for tracking gaps. |
| No overlap | Label the scenario unvalidated. Avoid claims about realized fund performance. |

Use `get_portfolio_wealth_index` and `get_portfolio_drawdowns` to inspect the episode,
including recovery. Reconcile differences with sleeve contributions on one compounding
basis. Report any residual. If the tools lack the necessary observations, state which
checks remain incomplete.

**Example.** A fund launched in 2020 cannot have realized a 2008 return.
An index replay for 2008 remains a simulation even if its later CAGR matches the fund.
A full-period match can conceal a large annual divergence.
