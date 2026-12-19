"""Check the optional view through the same MCP catalog used by ordinary clients."""

import pytest
from fastmcp import Client

from okama_mcp.server import create_server


@pytest.mark.asyncio
async def test_chart_resource() -> None:
    async with Client(create_server()) as client:
        tools = {tool.name: tool for tool in await client.list_tools()}
        for name in ("build_efficient_frontier", "monte_carlo_forecast", "finplan_forecast"):
            assert (tools[name].meta or {}).get("ui", {}).get("resourceUri") == "ui://okama/charts.html"
        for name in ("plot_efficient_frontier", "plot_monte_carlo", "plot_finplan_forecast"):
            assert "ui" not in (tools[name].meta or {})
        (resource,) = await client.read_resource("ui://okama/charts.html")
        assert resource.mime_type == "text/html;profile=mcp-app"
        assert "ui/initialize" in resource.text
        assert "<script src=" not in resource.text
