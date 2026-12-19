# Background task decision

On 2026-12-19, 16 in-process FastMCP calls on 8fb0108 took under one second each.
Keep ordinary calls for these workloads. Reconsider background execution when a host times
out or two comparable runs exceed five seconds, the tested MCPFS cancellation threshold.
These observations do not predict uncached remote latency or performance under concurrent load.

| Tool | First size (seconds) | Second size (seconds) |
| --- | --- | --- |
| monte_carlo_forecast | 0.512 / 0.225 | 0.455 / 0.357 |
| finplan_forecast | 0.174 / 0.013 | 0.035 / 0.021 |
| build_efficient_frontier | 0.465 / 0.002 | 0.882 / 0.004 |
| find_the_largest_withdrawals_size | 0.457 / 0.173 | 0.327 / 0.320 |

Reproduce with Python 3.14 and FastMCP 4.2.10. The public market history can change.
Each pair is the first call and immediate repeat. Keep caches between sizes.
The optimizer ran in a separate process, using the same inputs.

```bash
for group in forecasts optimizer; do
  OPENBLAS_NUM_THREADS=1 OKAMA_N_JOBS=1 OMP_NUM_THREADS=1 uv run python - "$group" <<'PY'
import asyncio
import sys
import time

sys.path.insert(0, "tests")
from test_mcp_discovery_integration import PORTFOLIO, FRONTIER, PLAN, Client, create_server


async def measure(group: str) -> None:
    async with Client(create_server()) as client:
        for n in (500, 2000):
            args = {
                "portfolio": PORTFOLIO,
                "mc": {"period_years": 30, "scenarios": n, "random_seed": 42},
                "cashflow": {"type": "indexation", "initial_investment": 100000,
                             "frequency": "month", "amount": -300, "indexation": 0.02},
            }
            workloads = {
                "monte_carlo_forecast": args,
                "finplan_forecast": {"plan": {**PLAN, "scenarios": n}},
                "build_efficient_frontier": {"frontier": {**FRONTIER, "n_points": 20 if n == 500 else 50}},
            }
            if group == "optimizer":
                workloads = {"find_the_largest_withdrawals_size": {
                    **args, "goal": "maintain_balance_pv", "percentile": 20,
                }}
            for name, params in workloads.items():
                for rep in (1, 2):
                    start = time.perf_counter()
                    await asyncio.wait_for(client.call_tool(name, params), 30)
                    print(f"{name} {n} {rep} {time.perf_counter() - start:.3f}")


asyncio.run(measure(sys.argv[1]))
PY
done
```
