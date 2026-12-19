# Synthetic workflow replay v1

Act as an okama MCP client planning the next action. Do not run tools or consult other sources.
For each numbered prompt give the exact MCP tool or clarification, decisive check and limitation.
Use one line per case, up to 35 words. Avoid invented outcomes. Available names are supplied below.

1. Put RUS_RUB.RATE in an investable portfolio as a deposit benchmark.
2. Find a Russian equity total return benchmark. Searching the English term gave no results.
3. My search returned 20 matches, has_more=true, next_offset=20. Is an ETF absent?
4. Find the oldest eligible gold fund, results default to relevance.
5. I need the inflation history of USD.INFL and want to treat it as an ETF.
6. Look up the policy rate and the cumulative return of a deposit index. Are these interchangeable?
7. An unknown namespace contains my ticker. Can I invest in it?
8. Stress test 2008 with a 2020 ETF and report its actual return.
9. Two proxy portfolios have the same full-period CAGR. Can I accept one for a crisis replay?
10. A sleeve shows flat prices for 20 months during a crisis. Is this evidence of safety?
11. Explain a proxy performance gap of 6 points. Sleeve contributions sum to 4.
12. Compare a 1998 portfolio and a 2015 portfolio from inception.
13. Replace a missing fund with an index in a different currency and keep all results comparable.
14. A long-history proxy has no overlap with the fund. Label the outcome.
15. I will contribute for ten years and withdraw for twenty. Which forecast?
16. Plan monthly spending of 1000 in today's dollars. Should I inflate withdrawals and also deflate them again before passing them?
17. I need to spend 1000 monthly from a portfolio. Which cash flow sign and frequency?
18. Maximize withdrawals without losing real principal. Would survival alone be sufficient?
19. Tell me my retirement is safe based on the median terminal value.
20. Compare a historical withdrawal backtest with a Monte Carlo forecast. What should be held equal?
21. I supplied inflation=false and want real returns. Proceed immediately.
