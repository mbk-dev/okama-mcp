# Notebook coverage implementation plan
> Use superpowers:executing-plans in this worktree.

**Goal:** Cover the three approved groups from the notebook audit.
**Architecture:** Share existing builders, JSON conversion, chart rendering and registration. Keep single- and multi-period parameter semantics explicit.
**Tech Stack:** okama 4.1.1, pandas, FastMCP, matplotlib.
**Spec:** ../specs/2026-12-18-notebook-coverage.md

## Global constraints
No session state. Preserve old defaults. Normalize all pandas results.
## Review focus
Missing events, benchmark order, frontier units and bounds, historical versus simulated percentiles and DCF thresholds.

### Task 1 — Portfolio and benchmark history
- [x] Add failing tests in tests/test_notebook_tools.py for weights, events, dividends, historical CAGR, benchmark histories and charts.
- [x] Add eight tools using portfolio and asset list builders. Run uv run pytest -q tests/test_notebook_tools.py.

### Task 2 — Optimization
- [x] Test model selection, target risk, maximum return, random portfolios, diversification, pair and capital market charts.
- [x] Extend schemas.py, frontier.py and plots.py. Repeat focused tests and exercise both solvers.

### Task 3 — Analytics
- [x] Test covariance, drawdowns, moments, distributions and DCF scenario controls.
- [x] Extend asset analytics and simulation tools. Update README.md and release checks. Run uv run pytest -q and uv run ruff check .

## Verification notes

Use okama 4.1.2 or later for the [maximum CAGR solver fix](https://github.com/mbk-dev/okama/issues/229).
Planner 0.5.2 includes the [offline history fix](https://github.com/mbk-dev/okama-planner/issues/2).
The backtest chart counts all historical months for annual indexation. See the
[upstream payment discontinuity](https://github.com/mbk-dev/okama/issues/238).
The single-period capital market line uses annual mean return, and each pair of bounds
must allow a total weight of one. The notebook regression tests exercise all three cases.
