"""Verify skill manifests and the resource-only fallback through MCP."""
import hashlib

from fastmcp import Client
from fastmcp.skills import SkillsClientExtension

from okama_mcp.server import create_server

NAMES = {"finding-financial-assets", "stress-testing-portfolios", "retirement-planning"}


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
