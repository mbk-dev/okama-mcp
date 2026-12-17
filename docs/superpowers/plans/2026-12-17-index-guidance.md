# Index Guidance Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox tracking.

**Goal:** Surface a usable next lookup even when a model stops after one ticker.

**Architecture:** Share explicit symbol metadata across discovery and calculations. Expand only recognized queries against the okama catalog.

**Tech Stack:** Python, pandas, FastMCP, pytest.

**Spec:** [Index guidance](../specs/2026-12-17-index-guidance-design.md)

## Global Constraints
No new tools, dependencies, financial calculations or client memory changes. Never silently replace a symbol.

## Review Focus
- A one-row IMOEX result must still lead to MCFTR.
- A global alias must retain issuer matches without duplicate symbols.
- Scoped aliases must respect namespace and type.
- Oldest-first and offset must apply after expansion.
- Similar tickers and verified return indices must avoid spurious warnings.

### Task 1. Discovery
- [x] In tests/test_tool_search.py add test_ticker_guidance and test_proxy_aliases. Assert the following against fixed catalogs, including a missing local name.
  `assert search_assets("IMOEX", limit=1)["results"][0]["total_return_alternatives"]["gross"] == "MCFTR.INDX"`.
  Check both net variants, FIND12M20 guidance, OKID first for вклад, депозит and bank deposit, MCFTR for МосБиржа and Russian equities, retained MOEX.MOEX, unique paged symbols, date priority and empty non-INDX or ETF controls.
- [x] Run `uv run pytest -q tests/test_tool_search.py` and confirm missing guidance and aliases.
- [x] Add `index_guidance(symbol: str) -> dict[str, Any]` and INDX usage in src/okama_mcp/discovery.py. Return series_kind and guidance for known cases only.
- [x] Update src/okama_mcp/tools/search.py to merge matching catalog rows by symbol before filtering, rank aliases after exact matches and annotate page rows. Update src/okama_mcp/server.py to require checking alternatives before asserting absence.
- [x] Repeat the focused command and expect green. Commit discovery and tests.

### Task 2. Calculation warnings
- [x] Add test_proxy_warnings in tests/test_tool_portfolio.py and tests/test_tool_frontier.py. Assert `"MCFTR.INDX" in str(result["warnings"])` for IMOEX, OKID for FIND, unchanged input symbols and no warnings for MCFTR, OKID or unknown lookalikes.
- [x] Run `uv run pytest -q tests/test_tool_{portfolio,frontier}.py` and confirm missing warnings.
- [x] In src/okama_mcp/discovery.py implement `proxy_warnings(symbols: Iterable[str]) -> dict[str, list[str]]` from Task 1 guidance. Include optional warnings once per affected symbol in src/okama_mcp/tools/portfolio.py and src/okama_mcp/tools/frontier.py. Document lookup and warning examples in README.md.
- [x] Repeat focused checks. Run `uv run pytest -q` and `uv run ruff check .` expecting exit zero. Replay issue 31 via local stdio against live data and record observed symbols and warnings. Commit verified changes.

## Verification at 13d0e2b

Fourteen live stdio searches passed. For May 2022 through December 2025 in RUB,
analyze_portfolio and build_efficient_frontier with three frontier points returned
two warnings for IMOEX.INDX and FIND12M20.INDX, none for MCFTR.INDX and OKID.INDX.
All pre-existing fields matched the pre-warning version after normalizing the
generated portfolio name. Six selected live discovery tests passed.

Ruff passed. The default suite passed 436 tests with three pre-existing failures
tracked in [Planner issue 2](https://github.com/mbk-dev/okama-planner/issues/2).
The separate command `uv run --with 'okama==4.0.0' pytest -q` passed all 439
selected tests. The default environment still uses okama 4.1.1.
