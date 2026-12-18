"""Client-visible errors when okama computes the frontier grid."""

from unittest.mock import patch

import pytest
from fastmcp import Client
from okama.frontier.errors import FrontierSolverError, InsufficientFrontierHistoryError

from okama_mcp.server import create_server
from okama_mcp.tools import frontier


async def grid_error(tool: str, error: Exception) -> str:
    class FailedFrontier:
        @property
        def ef_points(self) -> None:
            raise error

    frontier.clear_cache()
    try:
        with patch.object(frontier, "_build_frontier", return_value=FailedFrontier()):
            async with Client(create_server()) as client:
                result = await client.call_tool_mcp(tool, {"frontier": {"assets": ["SPY.US", "GLD.US"]}})
    finally:
        frontier.clear_cache()
    assert result.is_error
    return result.content[0].text


@pytest.mark.asyncio
@pytest.mark.parametrize("tool", ["build_efficient_frontier", "plot_efficient_frontier", "plot_transition_map"])
async def test_generated_target_survives_masking(tool: str) -> None:
    error = FrontierSolverError("No solution found for target CAGR value: 0.9428537701947362.")
    message = await grid_error(tool, error)
    assert "automatically generated" in message
    assert "CAGR" in message
    assert "0.9428537701947362" in message


@pytest.mark.asyncio
@pytest.mark.parametrize("suffix", ["", " /private/path"])
async def test_unexpected_grid_error_stays_masked(suffix: str) -> None:
    error = RuntimeError("No solution found for target CAGR value: 0.4." + suffix)
    message = await grid_error("plot_efficient_frontier", error)
    assert "/private" not in message
    assert "CAGR" not in message


@pytest.mark.asyncio
async def test_typed_solver_error_hides_backend_details() -> None:
    message = await grid_error("build_efficient_frontier", FrontierSolverError("/private/path"))
    assert "optimizer" in message
    assert "/private" not in message


@pytest.mark.asyncio
async def test_insufficient_history_is_distinct_from_solver_failure() -> None:
    error = InsufficientFrontierHistoryError(12, 5, None, None)
    message = await grid_error("plot_transition_map", error)
    assert "common monthly returns" in message
    assert "optimizer" not in message
