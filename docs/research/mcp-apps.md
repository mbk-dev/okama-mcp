# Interactive chart acceptance

The optional [MCP Apps](https://modelcontextprotocol.io/extensions/apps/overview) resource
`ui://okama/charts.html` uses the [okama.io frontier](https://okama.io/efficient-frontier)
as its reference. The 2026-12-19 comparison used the live palette and the okama-web
chart definitions in `theme.ts`, `frontierOption.ts` and `fanOption.ts`. The SVG uses
the same system font, grid, blue 2.5 px line and band opacity by percentile range.
The miniature chart uses a single outer interval and a flat fill. It does not load
ECharts or any external script, font or image. Existing Matplotlib PNG tools are independent.

## Recorded checks

Python 3.14, FastMCP 4.2.10, Node 24.19.0, AppBridge 2.2.0 and jsdom 31.3.0.
A locally built wheel returned SPY.US for a symbol search. Five tool responses
used synthetic portfolios and public market history. The replay takes the HTML
from the server and sends inputs and captured results through the official AppBridge
with an in-memory transport and a simulated DOM. It checks the following cases.

- Select the second and third frontier points. Risk, annual mean and both weights
  match the respective rows in the tool response.
- Change initial capital from 1,000 to 2,000 using seed 42. The terminal medians
  match the separate calculations. Negative capital blocks submission. A host
  without server tool capability gets a read-only forecast.
- Change the first of two one-year stages to two years. An inverted historical
  date interval blocks the request. After correction the full submitted plan
  matches the second capture and every boundary date and percentile matches
  the returned table. No local financial calculation is used.
- A FastMCP client without an Apps renderer received all three PNGs on stdio and
  HTTP with MCP 2025-11-25 and 2026-07-28. Each catalog contained 77 tools and
  excluded the local client registry and report export.

The SVG plots were rasterized separately at widths of 320 and 660 px. This
does not verify the surrounding form layout or sandbox in a desktop chat client.
No desktop host is certified by this replay.

## Reproduce from the project root

The optional Node tools are isolated in the ignored test directory. The Python
capture requires market data access. The replay compares matching captures,
so it does not assume historical values stay constant across runs.

```bash
mkdir -p tmp/host
npm install --prefix tmp/host --ignore-scripts @modelcontextprotocol/ext-apps@2.2.0 jsdom@31.3.0
uv build --wheel -o tmp/apps-wheel
uv pip install --target tmp/app-pkg --no-deps --reinstall tmp/apps-wheel/*.whl
PYTHONPATH="$PWD/tmp/app-pkg" OKAMA_N_JOBS=1 OPENBLAS_NUM_THREADS=1 uv run python tests/capture_chart_app.py
cp tests/chart_app.mjs tmp/host/
(cd tmp/host && node chart_app.mjs view.html)
```

For an interactive smoke test, connect a host supporting MCP Apps via
`uv run --no-sync okama-mcp stdio`. Use the first object in each of
`ef.json`, `mc.json` and `fp.json` as tool arguments. Repeat the interactions
above and check the result against the second object in the corresponding file.
