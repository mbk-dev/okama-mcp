"""Exercise the anonymous text fallback through MCP."""
import pytest
from fastmcp import Client

from okama_mcp.schemas import PortfolioSpec
from okama_mcp.server import create_server


@pytest.mark.asyncio
@pytest.mark.parametrize("prefix", ["", "\ufeff"])
async def test_csv_portfolio(prefix: str) -> None:
    async with Client(create_server()) as client:
        result = await client.call_tool("import_portfolio_csv", {
            "source": {"csv_text": prefix + 'symbol,weight\r\n"BRK.B.US",0.6\r\nGLD.US,0.4\r\n'}
        })
    assert result.structured_content == PortfolioSpec(
        assets=["BRK.B.US", "GLD.US"], weights=[0.6, 0.4]
    ).model_dump(mode="json")


@pytest.mark.asyncio
@pytest.mark.parametrize("csv_text", [
    "symbol,weight\nGLD.US,-1e-400\nSPY.US,1", "symbol,weight\nGLD.US,1_0e-1",
    "symbol,weight,client\nGLD.US,1,Private", "symbol,weight\n", "file:///Private.csv",
    "symbol,weight\nGLD.US,1,Private", "symbol,weight\nGLD.US", 'symbol,weight\n"Private,1',
    "symbol,weight\nGLD.US,NaN", "symbol,weight\nGLD.US,inf", "symbol,weight\nGLD.US,0.9",
    "symbol,weight\nGLD.US,-1\nSPY.US,2", "symbol,weight\nGLD.US,0.5\ngld.us,0.5",
    "symbol,weight\n=Private.US,1", "symbol,weight\nGLD.US,1" + " " * 65536,
])
async def test_invalid_csv(csv_text: str) -> None:
    async with Client(create_server()) as client:
        result = await client.call_tool("import_portfolio_csv", {"source": {"csv_text": csv_text}},
                                        raise_on_error=False)
    assert result.is_error
    assert "symbol,weight" in str(result.content)
    assert "Private" not in str(result.content)
