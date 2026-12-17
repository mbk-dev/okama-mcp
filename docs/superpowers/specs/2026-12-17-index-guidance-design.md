# Guide agents to investment return indices

[Issue 31](https://github.com/mbk-dev/okama-mcp/issues/31) covers a model that recognized missing dividends but stopped searching. A ticker-only lookup must give the next call even on a one-row page.

## Approaches
Instructions alone depend on agent recall. A new tool adds a discovery step. Use the existing search, namespace and calculation results together so a direct calculation can recover from a missed search.

## Contract
Keep namespace capability independent from series meaning. Annotate only verified symbols. Distinguish FIND deposit rate levels from OKID investment returns, and IMOEX price changes from gross MCFTR and net MCFTRR (Russian organizations) and MCFTRN (foreign organizations). Include an explicit search call for the alternative. Do not treat a RUB deposit index as identical to a particular term or bank sample.

Support common Russian and English deposit and equity aliases in global and INDX searches. Merge real catalog entries before filtering and paging. Preserve exact identifiers, exact names, oldest-first and unrelated matches. Never silently replace a symbol.

Give nonblocking warnings for these rate and price inputs in portfolio and frontier results. Advise agents to check alternatives before finalizing performance comparisons or asserting absence. Explicit price research remains valid. No new tools, dependencies, financial calculations or client memory changes.

## Acceptance
Replay ticker-only discovery, bilingual search, direct calculations and controls in the issue. Distinguish deterministic MCP evidence from a Claude replay.
