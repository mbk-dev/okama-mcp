"""Check side-effect hints as received by MCP clients."""
from pathlib import Path

import pytest
from fastmcp import Client
from okama_planner.storage import PlannerStore

from okama_mcp.server import create_server
from okama_mcp.tools import clients, planner_reports


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "ru"])
async def test_tool_hints_cover_optional_writes_and_planner_mutations(tmp_path: Path, language: str) -> None:
    server = create_server(language=language)
    database = tmp_path / "synthetic.sqlite3"
    with PlannerStore.initialize(database):
        pass
    clients.register(server, database, language=language)
    planner_reports.register(server, tmp_path, language=language)
    async with Client(server) as client:
        tools = await client.list_tools()
    writes = {
        "client_data_mode_set", "client_create", "client_update", "client_delete",
        "client_set_tax_residency", "client_save_plan", "client_meeting_save",
        "client_meeting_delete", "planner_export_report",
    }
    assert writes | {"client_get", "search_assets", "plot_drawdowns"} <= {tool.name for tool in tools}
    for tool in tools:
        can_write = tool.name in writes or "save_path" in tool.input_schema["properties"]
        assert tool.annotations is not None, tool.name
        assert tool.annotations.read_only_hint is (not can_write), tool.name
