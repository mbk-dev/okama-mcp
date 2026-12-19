---
name: finding-financial-assets
description: Use when identifying tickers, selecting benchmarks, searching funds by history or distinguishing macro series from investable assets in okama.
---

# Find financial assets

Match the requested economic exposure before choosing a symbol. Use the server's
`list_namespaces` usage fields to verify support for asset returns. For unknown
capabilities, verify the instrument and history before including it.

| Request | First action |
| --- | --- |
| Rate level, including RUS_RUB.RATE | Read the series with `get_central_bank_rate`. Keep RATE outside portfolios. |
| Inflation or valuation ratio | Use `get_inflation` or `get_indicator`. INFL and RATIO are macro series. |
| Deposit growth | Search for a return index such as OKID.INDX. Verify its methodology and period. Read `cumulative_return` from `get_asset_returns` in the target currency. |
| Earliest fund history | Set `oldest_first=true` on `search_assets`, filter eligible instruments and confirm the first observation. |

Search by ticker, ISIN, English and local terms. For a Russian equity benchmark,
try Russian terms including “полной доходности” and check dividend treatment.
Read every relevant page using `offset=next_offset` while `has_more` remains true.
Keep filters fixed between pages. Report the scope of an unsuccessful search.

**Example.** For a deposit comparison, report the quoted rate separately from
the index return. Ask before substituting an index for a requested holding.
A common mistake is to compound a quoted rate as if it were a monthly return.
