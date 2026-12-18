# Active performance implementation plan

> **For agentic workers:** Use superpowers:executing-plans or superpowers:subagent-driven-development.

**Goal:** Expose both active performance measures as summary, history and charts.

**Architecture:** Share benchmark-first AssetList construction and rate conversion between data and plot tools. Serialize only at the output boundary.

**Tech Stack:** okama>=4.1.1, FastMCP, pandas, Pydantic, matplotlib.

**Spec:** ../specs/2026-12-17-active-performance.md

## Global constraints

Keep the current benchmark arguments and add rf_return only where alpha is calculated. Use English documentation.

## Review focus

Check benchmark order, missing months, rate units, rolling windows under 12 months and chart units.

### Task 1 — Data and charts

- [x] Extend tests/test_tool_asset_list.py and tests/test_tool_plots.py to check latest values, history, invalid dates and windows, scalar and monthly rates with gaps, registration and PNG rendering.
- [x] Run uv run pytest -q tests/test_tool_{asset_list,plots}.py and confirm missing methods or keys.
- [x] Update pyproject.toml and requirements.txt. Define rate input in src/okama_mcp/schemas.py. In src/okama_mcp/tools/asset_list.py register get_index_alpha and get_information_ratio returning latest and series, and extend get_benchmark_metrics with alpha and information_ratio.
- [x] In src/okama_mcp/tools/plots.py register plot_index_alpha (percent) and plot_information_ratio (unitless) using the full frames and existing PNG renderer. Document calls in README.md.
- [x] Repeat focused tests, then run uv run pytest -q and uv run ruff check . Expect all checks to pass.
