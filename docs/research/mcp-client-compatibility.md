# MCP transport and client compatibility

2026-12-19 · Linux, Python 3.14, FastMCP 4.2.10, MCP SDK 2.3.0.
The starting point was 619e6ab. Only the base registry was enabled.

## Discovery

Run `OKAMA_N_JOBS=1 uv run pytest -q -m integration tests/test_mcp_discovery_integration.py -k 'wire_catalog or literal_tool'`.
Both stdio and loopback Streamable HTTP negotiated 2026-07-28 via automatic discovery and
2025-11-25 via the legacy handshake. Two consecutive lists preserved order for all 76 tools
in each configuration. The modern catalog advertised private scope and zero milliseconds
of freshness. A host should revalidate before reuse. No local client or report tools appeared.

## Full catalog and deferred lookup

The control uses the complete FastMCP catalog. The deferred client is
[OpenAI MCPFS revision 48b359f](https://github.com/openai/mcpfs/tree/48b359f59fb58b7d679594d42dadaa205fd2e62c).
It lists metadata at mount time and lets the agent open a selected schema with `--help`.
Its local search matches literal substrings, including spaces and punctuation.
Replay each phrase with `"$mount_dir/search" --tools "search assets"`, substituting the phrase.

| Intent phrase | Existing full-catalog tool | Original MCPFS matches | Updated MCPFS match |
| --- | --- | --- | --- |
| search assets | search_assets | none | search_assets |
| central bank rate | get_central_bank_rate | none | get_central_bank_rate |
| single-stage forecast | monte_carlo_forecast | see note | monte_carlo_forecast |
| multi-stage forecast | finplan_forecast | see note | finplan_forecast |

The original broad query "monte carlo forecast" returned both forecast tools and a chart.
Separate the two intents while retaining the broad query. The initial live run used the broad
query only. These are deterministic lookup checks, not model accuracy or context savings.

## Linux FUSE

Build with `cargo build --locked -p mcpfs-fusefs` in the pinned checkout. Add its
`target/debug` directory to PATH. Follow the [README](../../README.md#mcpfs-on-linux)
and run the following before unmounting.

```bash
args='{"portfolio":{"assets":[{"assets":["SPY.US"],"inflation":false},"GLD.US"],"weights":[0.6,0.4],"ccy":"USD","first_date":"2015-01","last_date":"2020-12","inflation":false}}'
"$mount_dir/tools/analyze_portfolio" "$args" | jq -e '.metrics.cagr | numbers'
"$mount_dir/tools/plot_wealth_index" "$args" | jq -r '.[0].data' | base64 -d >tmp/wealth.png
file tmp/wealth.png
```

Observed 76 executable tools, portfolio help with input schema, a numeric CAGR and a 1500 × 900 PNG.
Unmount with fusermount3 and wait for the driver. Immediately killing the driver after unmount
produced a broken pipe on one run. Graceful shutdown completed cleanly on repeat.
The tested driver starts cancellation after five seconds without a response. A timeout does
not establish that a write was cancelled. Prefer direct MCP for lengthy work and avoid
attaching a personal database to a mount.

## Static workflow discovery

The unmodified MCPFS revision above panicked at vfs/src/mcp.rs:700 when a server advertised
the Skills extension with empty settings. FastMCP permits a static catalog to omit the optional
directoryRead field. Declaring it explicitly as false allows the driver to mount the server.
After mounting, compare each `skills/<name>/SKILL.md` with the matching file in
`src/okama_mcp/workflows`. All three matched byte for byte. No driver changes were needed.
