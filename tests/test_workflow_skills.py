"""Verify skill manifests and the resource-only fallback through MCP."""
import hashlib
from pathlib import Path

import pytest
from fastmcp import Client, FastMCP
from mcp.shared.exceptions import MCPError

from fastmcp.skills import SkillsClientExtension

from okama_mcp.server import create_server

CORE = {"finding-financial-assets", "stress-testing-portfolios", "retirement-planning"}
NAMES = CORE | {"financial-planning", "scenario-comparison"}


async def test_financial_workflow_manifests() -> None:
    async with Client(create_server(), extensions=[SkillsClientExtension()]) as client:
        assert "io.modelcontextprotocol/skills" in (client.server_capabilities.extensions or {})
        settings = client.server_capabilities.extensions["io.modelcontextprotocol/skills"]
        assert settings.get("directoryRead") is False
        entries = await client.list_skills()
        assert {entry.frontmatter.name for entry in entries} == NAMES
        for entry in entries:
            assert (await client.get_skill_mcp(entry.uri)).skill == entry
            assert isinstance(entry.resources, list)
            assert [item.uri for item in entry.resources] == [entry.uri]
            for item in entry.resources:
                assert item.uri.endswith(".md")
                content = (await client.read_resource(item.uri))[0].text.encode()
                assert item.size == len(content)
                assert item.digest == f"sha256:{hashlib.sha256(content).hexdigest()}"


async def test_skills_can_be_read_without_extension() -> None:
    async with Client(create_server(), mode="legacy") as client:
        resources = {str(resource.uri) for resource in await client.list_resources()}
        for name in NAMES:
            uri = f"skill://{name}/SKILL.md"
            assert uri in resources
            assert (await client.read_resource(uri))[0].text
        assert {uri for uri in resources if uri.startswith("skill://")} == {
            f"skill://{name}/{filename}" for name in NAMES for filename in ("SKILL.md", "_manifest")
        }


@pytest.mark.parametrize(("transport", "database", "reports"), [
    ("http", False, False), ("stdio", False, False), ("stdio", True, False),
    ("stdio", False, True), ("stdio", True, True),
])
async def test_transport_catalog(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, transport: str, database: bool, reports: bool,
) -> None:
    from okama_planner.storage import PlannerStore

    from okama_mcp import server
    from okama_mcp.transport import main

    # Use existing packaged files as stand-ins until the local guides ship.
    monkeypatch.setattr(server, "_WORKFLOWS", {
        "retirement-planning": {"planner_forecast"},
        "finding-financial-assets": {"client_data_mode_get"},
        "stress-testing-portfolios": {"planner_export_report"},
    })
    expected = {"retirement-planning"}
    args = [transport]
    if database:
        path = tmp_path / "synthetic.sqlite3"
        with PlannerStore.initialize(path):
            pass
        args.extend(["--client-db", str(path)])
        expected.add("finding-financial-assets")
    if reports:
        args.extend(["--reports-dir", str(tmp_path)])
        expected.add("stress-testing-portfolios")

    started = []
    monkeypatch.setattr(FastMCP, "run", lambda self, **kwargs: started.append(self))
    assert main(args) == 0
    instance, = started
    async with Client(instance, extensions=[SkillsClientExtension()]) as client:
        entries = await client.list_skills()
        assert {entry.frontmatter.name for entry in entries} == expected
        for entry in entries:
            assert (await client.get_skill_mcp(entry.uri)).skill == entry
        for name in CORE - expected:
            with pytest.raises(MCPError):
                await client.get_skill_mcp(f"skill://{name}/SKILL.md")
    async with Client(instance, mode="legacy") as client:
        resources = {str(item.uri) for item in await client.list_resources()}
        for name in CORE:
            for filename in ("SKILL.md", "_manifest"):
                uri = f"skill://{name}/{filename}"
                assert (uri in resources) == (name in expected)
                if name in expected:
                    assert (await client.read_resource(uri))[0].text
                else:
                    with pytest.raises(MCPError):
                        await client.read_resource(uri)


async def test_missing_planner_keeps_portfolio_guides(monkeypatch: pytest.MonkeyPatch) -> None:
    from okama_mcp.tools import planner

    monkeypatch.setattr(planner, "get_planner_request_model", lambda: None)
    async with Client(create_server(), extensions=[SkillsClientExtension()]) as client:
        assert {entry.frontmatter.name for entry in await client.list_skills()} == CORE
        for name in NAMES - CORE:
            with pytest.raises(MCPError):
                await client.read_resource(f"skill://{name}/SKILL.md")


async def test_alternatives_without_mode_comparison(monkeypatch: pytest.MonkeyPatch) -> None:
    import okama_planner.ai as ai

    monkeypatch.setattr(ai, "compare_portfolio_modes", None)
    async with Client(create_server(), extensions=[SkillsClientExtension()]) as client:
        tools = {tool.name for tool in await client.list_tools()}
        assert "planner_forecast" in tools
        assert "planner_compare_modes" not in tools
        assert {entry.frontmatter.name for entry in await client.list_skills()} == NAMES
