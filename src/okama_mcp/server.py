"""FastMCP server instance for okama-mcp.

Tools are registered by importing modules from `okama_mcp.tools`. Phase 0 ships an
empty registry; subsequent phases add search, asset, portfolio, Monte Carlo,
frontier and macro tools.
"""

from __future__ import annotations

import os
from pathlib import Path

# Force matplotlib's headless backend before importing okama. okama imports
# matplotlib eagerly, and on a headless server (HTTP transport on secondvds)
# the default backend can raise at import time.
os.environ.setdefault("MPLBACKEND", "Agg")

from fastmcp import FastMCP  # noqa: E402
from fastmcp.skills import Skill  # noqa: E402
from fastmcp.skills.extension import SkillsExtension  # noqa: E402
from fastmcp.skills.provider import SkillCatalogProvider  # noqa: E402

_WORKFLOWS = {
    "financial-reporting": {"planner_export_report"},
    "client-management": {"client_data_mode_get", "client_data_mode_set", "client_get", "client_list"},
    "scenario-comparison": {"planner_forecast"},
    "financial-planning": {"planner_forecast"},
    "finding-financial-assets": {"search_assets"},
    "stress-testing-portfolios": {"get_portfolio_drawdowns"},
    "retirement-planning": {"monte_carlo_forecast", "finplan_forecast"},
}


class WorkflowCatalog(SkillCatalogProvider):
    """Resolve the same allowlist for discovery and reads after local registration."""

    def __init__(self, server: FastMCP) -> None:
        super().__init__()
        self.server = server
        root = Path(__file__).with_name("workflows")
        self.guides = {
            name: Skill.from_files({"SKILL.md": (root / name / "SKILL.md").read_bytes()})
            for name in _WORKFLOWS
        }

    async def load_skills(self) -> dict[str, Skill]:
        tools = {tool.name for tool in await self.server.list_tools()}
        return {name: self.guides[name] for name, required in _WORKFLOWS.items() if required <= tools}


class StaticSkillsExtension(SkillsExtension):
    """Explicitly declare static files for MCPFS clients that require the optional key."""

    def settings(self) -> dict[str, bool]:
        return {"directoryRead": False}


def create_server(language: str = "en") -> FastMCP:
    """Construct an isolated public registry before attaching optional local tools."""
    from okama_mcp.tools import register_all

    server = FastMCP(
        name="okama-mcp",
        mask_error_details=True,
        instructions=(
            "Investment-analysis tools backed by the okama Python library. "
            "Start with list_namespaces to see asset versus macro capabilities and supported tools. "
            "RATE, INFL and RATIO contain macro series, not portfolio assets: use get_central_bank_rate, "
            "get_inflation or get_indicator respectively. A deposit-rate series such as RUS_RUB.RATE "
            "is different from an investment-return index such as OKID.INDX; do not substitute them. Prefer total return indices for performance; check alternatives before finalizing. Search by ticker and Russian and English concepts before inferring absence. "
            "Use search_assets to discover ticker symbols, filter asset types, or find the "
            "oldest history in a namespace (e.g. 'GLD.US', 'VNQ.US'); "
            "follow next_offset while has_more is true to browse the full filtered catalog. "
            "Tool input schemas expose nested fields, constraints and defaults. "
            "Then build portfolios, run backtests, Monte Carlo forecasts and efficient "
            "frontier optimisation. Use the plot_* tools to render charts (wealth index, "
            "drawdowns, efficient frontier, Monte Carlo, asset comparison) as PNG images — "
            "prefer them over re-computing charts locally; pass save_path to also write "
            "the image to a file for clients that don't render MCP images inline. "
            "Financial tools are stateless — pass the full portfolio "
            "specification with every call."
        ),
    )

    register_all(server, language=language)
    @server.resource("ui://okama/charts.html")
    def charts() -> str:
        """Interactive portfolio frontier and forecast charts."""
        return Path(__file__).with_name("charts.html").read_text(encoding="utf-8")

    server.add_provider(WorkflowCatalog(server))
    server.add_extension(StaticSkillsExtension())
    return server


mcp: FastMCP = create_server()
