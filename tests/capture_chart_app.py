"""Capture public-history outputs for the optional AppBridge replay."""

import asyncio
import json
from pathlib import Path
from test_mcp_discovery_integration import FRONTIER, PLAN, PORTFOLIO

from fastmcp import Client

from okama_mcp.server import create_server


async def capture() -> None:
    directory = Path("tmp/host")
    directory.mkdir(parents=True, exist_ok=True)
    mc = {
        "portfolio": PORTFOLIO,
        "mc": {"period_years": 3, "scenarios": 50, "random_seed": 42},
        "cashflow": PLAN["stages"][1]["cashflow"],
        "discount_rate": 0,
    }
    changed_mc = {**mc, "cashflow": {**mc["cashflow"], "initial_investment": 2000}}
    first, second = PLAN["stages"]
    changed_plan = {**PLAN, "stages": [{**first, "period_years": 2}, second]}
    async with Client(create_server()) as client:
        (resource,) = await client.read_resource("ui://okama/charts.html")
        (directory / "view.html").write_text(resource.text, encoding="utf-8")
        for key, name, args in [
            ("ef", "build_efficient_frontier", {"frontier": {**FRONTIER, "n_points": 12}}),
            ("mc", "monte_carlo_forecast", mc),
            ("mc2", "monte_carlo_forecast", changed_mc),
            ("fp", "finplan_forecast", {"plan": PLAN}),
            ("fp2", "finplan_forecast", {"plan": changed_plan}),
        ]:
            result = (await client.call_tool(name, args)).structured_content
            (directory / f"{key}.json").write_text(json.dumps([args, result], allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(capture())
