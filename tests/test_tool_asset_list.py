"""Tests for tools/asset_list.py: compare_assets, get_correlations."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from fastmcp import Client

from okama_mcp.errors import OkamaMcpError
from okama_mcp.server import create_server
from okama_mcp.tools import asset_list as al_tool


def _make_asset_list_mock(*, describe_df, ror_df, symbols, ccy="USD",
                         first_date="2010-01-31", last_date="2024-12-31",
                         inflation_attr=None):
    mock = SimpleNamespace()
    mock.symbols = symbols
    mock.currency = ccy
    mock.first_date = pd.Timestamp(first_date)
    mock.last_date = pd.Timestamp(last_date)
    mock.assets_ror = ror_df
    mock.describe = lambda: describe_df
    if inflation_attr:
        mock.inflation = inflation_attr
    mock.get_sharpe_ratio = MagicMock(return_value=pd.Series(dict.fromkeys(symbols, 0.4)))
    mock.get_sortino_ratio = MagicMock(return_value=pd.Series(dict.fromkeys(symbols, 0.5)))
    return mock


class TestCompareAssets:
    def test_returns_describe_table(self) -> None:
        describe = pd.DataFrame(
            {
                "GLD.US": [0.085, 0.18, -0.30],
                "VNQ.US": [0.072, 0.21, -0.55],
                "inflation": [0.025, 0.012, None],
            },
            index=["CAGR (10 years)", "Risk", "Max drawdown"],
        )
        ror = pd.DataFrame(
            {"GLD.US": [0.01, 0.02], "VNQ.US": [0.03, -0.01]},
            index=pd.period_range("2024-01", periods=2, freq="M"),
        )
        mock = _make_asset_list_mock(
            describe_df=describe, ror_df=ror,
            symbols=["GLD.US", "VNQ.US"],
        )
        with patch("okama_mcp.tools.asset_list.ok.AssetList", return_value=mock) as m:
            out = al_tool.compare_assets(["GLD.US", "VNQ.US"], ccy="USD")

        m.assert_called_once_with(
            ["GLD.US", "VNQ.US"],
            ccy="USD",
            first_date=None,
            last_date=None,
            inflation=True,
        )
        assert out["symbols"] == ["GLD.US", "VNQ.US"]
        assert out["ccy"] == "USD"
        assert out["first_date"] == "2010-01-31"
        assert out["last_date"] == "2024-12-31"
        assert out["describe"]["columns"] == ["GLD.US", "VNQ.US", "inflation"]
        assert "CAGR (10 years)" in out["describe"]["index"]

    def test_inflation_off_passed_through(self) -> None:
        mock = _make_asset_list_mock(
            describe_df=pd.DataFrame({"x": [1]}),
            ror_df=pd.DataFrame({"x": [1.0]}),
            symbols=["X.US"],
        )
        with patch("okama_mcp.tools.asset_list.ok.AssetList", return_value=mock) as m:
            al_tool.compare_assets(["X.US"], inflation=False)
        kwargs = m.call_args.kwargs
        assert kwargs["inflation"] is False

    def test_empty_assets_rejected(self) -> None:
        with pytest.raises(OkamaMcpError):
            al_tool.compare_assets([])

    def test_okama_value_error_translated(self) -> None:
        with patch(
            "okama_mcp.tools.asset_list.ok.AssetList",
            side_effect=ValueError("ZZZ is not in the list of assets"),
        ):
            with pytest.raises(OkamaMcpError) as ei:
                al_tool.compare_assets(["ZZZ.US"])
        assert "search_assets" in str(ei.value).lower()


class TestGetCorrelations:
    def test_returns_correlation_matrix(self) -> None:
        idx = pd.period_range("2024-01", periods=12, freq="M")
        # Construct ror DataFrame where corr is computable and predictable.
        ror = pd.DataFrame(
            {
                "A.US": [0.01, 0.02, 0.03, 0.04, 0.05, 0.06, 0.07, 0.08, 0.09, 0.10, 0.11, 0.12],
                "B.US": [-0.01, -0.02, -0.03, -0.04, -0.05, -0.06, -0.07, -0.08, -0.09, -0.10, -0.11, -0.12],
            },
            index=idx,
        )
        mock = _make_asset_list_mock(
            describe_df=pd.DataFrame(), ror_df=ror,
            symbols=["A.US", "B.US"],
        )
        with patch("okama_mcp.tools.asset_list.ok.AssetList", return_value=mock):
            out = al_tool.get_correlations(["A.US", "B.US"])

        assert out["symbols"] == ["A.US", "B.US"]
        # Perfectly anti-correlated by construction
        corr = out["correlations"]
        # Find row/col indices
        col_a = corr["columns"].index("A.US")
        col_b = corr["columns"].index("B.US")
        row_a = corr["index"].index("A.US")
        row_b = corr["index"].index("B.US")
        assert corr["data"][row_a][col_a] == 1.0
        assert corr["data"][row_b][col_b] == 1.0
        assert corr["data"][row_a][col_b] == -1.0

    def test_inflation_excluded_from_correlations(self) -> None:
        """Inflation column is part of ror_df when inflation=True; it should be dropped
        from the correlation matrix because correlating returns with inflation is rarely useful."""
        idx = pd.period_range("2024-01", periods=12, freq="M")
        ror = pd.DataFrame(
            {
                "A.US": list(range(12)),
                "B.US": list(range(12, 24)),
                "USD.INFL": [0.01] * 12,
            },
            index=idx,
        )
        mock = _make_asset_list_mock(
            describe_df=pd.DataFrame(), ror_df=ror,
            symbols=["A.US", "B.US"],
            inflation_attr="USD.INFL",
        )
        with patch("okama_mcp.tools.asset_list.ok.AssetList", return_value=mock):
            out = al_tool.get_correlations(["A.US", "B.US"])

        assert "USD.INFL" not in out["correlations"]["columns"]


class TestRollingRisk:
    def test_returns_dataframe_payload(self) -> None:
        idx = pd.period_range("2021-01", periods=4, freq="M")
        al = SimpleNamespace()
        al.get_rolling_risk_annual = MagicMock(return_value=pd.DataFrame(
            {"SPY.US": [0.15, 0.16, 0.14, 0.15], "BND.US": [0.05, 0.05, 0.06, 0.05]},
            index=idx))
        with patch("okama_mcp.tools.asset_list.ok.AssetList", return_value=al):
            out = al_tool.get_rolling_risk(["SPY.US", "BND.US"], "USD", window_months=24)

        al.get_rolling_risk_annual.assert_called_once_with(window=24)
        assert out["window_months"] == 24
        assert out["rolling_risk_annual"]["columns"] == ["SPY.US", "BND.US"]

    def test_empty_symbols_raises(self) -> None:
        with pytest.raises(OkamaMcpError):
            al_tool.get_rolling_risk([], "USD")


class TestDividendInfo:
    def test_returns_compact_dividend_summary(self) -> None:
        idx = pd.period_range("2024-01", periods=3, freq="M")
        al = SimpleNamespace()
        al.dividend_yield = pd.DataFrame(
            {"SPY.US": [0.013, 0.0125, 0.012], "VNQ.US": [0.039, 0.0385, 0.0385]},
            index=idx)
        al.get_dividend_mean_yield = MagicMock(return_value=pd.Series(
            {"SPY.US": 0.0140, "VNQ.US": 0.0364}))
        years_idx = [2023, 2024]
        al.dividend_paying_years = pd.DataFrame(
            {"SPY.US": [9, 10], "VNQ.US": [9, 10]}, index=years_idx)
        al.dividend_growing_years = pd.DataFrame(
            {"SPY.US": [8, 9], "VNQ.US": [2, 0]}, index=years_idx)
        with patch("okama_mcp.tools.asset_list.ok.AssetList", return_value=al):
            out = al_tool.get_dividend_info(["SPY.US", "VNQ.US"], "USD")

        assert out["ltm_dividend_yield"] == {"SPY.US": 0.012, "VNQ.US": 0.0385}
        assert out["mean_yield_5y"] == {"SPY.US": 0.0140, "VNQ.US": 0.0364}
        assert out["paying_years_streak"] == {"SPY.US": 10, "VNQ.US": 10}
        assert out["growing_years_streak"] == {"SPY.US": 9, "VNQ.US": 0}
        al.get_dividend_mean_yield.assert_called_once_with(period=5)


def test_build_asset_list_appends_nested_portfolio() -> None:
    with patch("okama_mcp.tools.portfolio.ok.Portfolio", return_value="PFOBJ"), \
         patch("okama_mcp.tools.portfolio.ok.Rebalance", return_value="REB"), \
         patch("okama_mcp.tools.asset_list.ok.AssetList", return_value="AL") as almock:
        al_tool._build_asset_list(
            ["GLD.US"], "USD", None, None, False,
            portfolios=[{"assets": ["A.US", "B.US"], "weights": [0.6, 0.4], "symbol": "b.PF"}],
        )
    assert almock.call_args.args[0] == ["GLD.US", "PFOBJ"]


def test_compare_assets_passes_portfolios_through() -> None:
    describe = pd.DataFrame({"GLD.US": [0.08], "b.PF": [0.07]}, index=["CAGR"])
    ror = pd.DataFrame({"GLD.US": [0.01], "b.PF": [0.02]},
                       index=pd.period_range("2024-01", periods=1, freq="M"))
    mock = _make_asset_list_mock(describe_df=describe, ror_df=ror, symbols=["GLD.US", "b.PF"])
    with patch("okama_mcp.tools.portfolio.ok.Portfolio", return_value="PFOBJ"), \
         patch("okama_mcp.tools.portfolio.ok.Rebalance", return_value="REB"), \
         patch("okama_mcp.tools.asset_list.ok.AssetList", return_value=mock) as almock:
        out = al_tool.compare_assets(
            ["GLD.US"], ccy="USD",
            portfolios=[{"assets": ["A.US", "B.US"], "weights": [0.6, 0.4], "symbol": "b.PF"}],
        )
    assert almock.call_args.args[0] == ["GLD.US", "PFOBJ"]
    assert out["symbols"] == ["GLD.US", "b.PF"]


class TestCompareAssetsRiskAdjusted:
    def test_includes_sharpe_and_sortino(self) -> None:
        describe = pd.DataFrame({"GLD.US": [0.08], "VNQ.US": [0.07]}, index=["CAGR"])
        ror = pd.DataFrame({"GLD.US": [0.01], "VNQ.US": [0.02]},
                           index=pd.period_range("2024-01", periods=1, freq="M"))
        mock = _make_asset_list_mock(describe_df=describe, ror_df=ror, symbols=["GLD.US", "VNQ.US"])
        with patch("okama_mcp.tools.asset_list.ok.AssetList", return_value=mock):
            out = al_tool.compare_assets(["GLD.US", "VNQ.US"], ccy="USD")
        assert out["sharpe_ratio"] == {"GLD.US": 0.4, "VNQ.US": 0.4}
        assert out["sortino_ratio"] == {"GLD.US": 0.5, "VNQ.US": 0.5}


class TestBenchmarkMetrics:
    def test_returns_latest_beta_corr_tracking(self) -> None:
        idx = pd.period_range("2024-01", periods=2, freq="M")
        beta = pd.DataFrame({"GLD.US": [0.9, 0.95]}, index=idx)
        corr = pd.DataFrame({"GLD.US": [0.7, 0.72]}, index=idx)
        td = pd.DataFrame({"GLD.US": [0.01, 0.012]}, index=idx)
        te = pd.DataFrame({"GLD.US": [0.05, 0.048]}, index=idx)
        mock = SimpleNamespace()
        mock.symbols = ["SP500TR.INDX", "GLD.US"]
        mock.currency = "USD"
        mock.index_beta = MagicMock(return_value=beta)
        mock.index_corr = MagicMock(return_value=corr)
        mock.tracking_difference_annualized = MagicMock(return_value=td)
        mock.tracking_error = MagicMock(return_value=te)
        mock.index_alpha = MagicMock(return_value=td)
        mock.index_information_ratio = MagicMock(return_value=corr)
        with patch("okama_mcp.tools.asset_list.ok.AssetList", return_value=mock) as m:
            out = al_tool.get_benchmark_metrics("SP500TR.INDX", ["GLD.US"], ccy="USD")
        # benchmark must be first in the AssetList
        assert m.call_args.args[0] == ["SP500TR.INDX", "GLD.US"]
        assert out["benchmark"] == "SP500TR.INDX"
        assert out["beta"] == {"GLD.US": 0.95}
        assert out["correlation"] == {"GLD.US": 0.72}
        assert out["tracking_difference_annualized"] == {"GLD.US": 0.012}
        assert out["tracking_error"] == {"GLD.US": 0.048}
        assert out["alpha"] == {"GLD.US": 0.012}
        assert out["information_ratio"] == {"GLD.US": 0.72}
        mock.index_alpha.assert_called_once_with(rolling_window=None, rf_return=0.0)

    def test_empty_benchmark_rejected(self) -> None:
        with pytest.raises(OkamaMcpError):
            al_tool.get_benchmark_metrics("", ["GLD.US"])


class TestAssetReturns:
    def _mock(self):
        idx = pd.period_range("2015-01", periods=3, freq="M")
        years = pd.period_range("2015", periods=2, freq="Y")
        mock = SimpleNamespace()
        mock.symbols = ["SPY.US", "GLD.US"]
        mock.currency = "USD"
        mock.get_cagr = MagicMock(return_value=pd.DataFrame(
            {"SPY.US": [0.10, 0.11, 0.12], "GLD.US": [0.04, 0.05, 0.06]}, index=idx))
        mock.get_cumulative_return = MagicMock(return_value=pd.DataFrame(
            {"SPY.US": [0.30, 0.33, 0.36], "GLD.US": [0.12, 0.15, 0.18]}, index=idx))
        mock.mean_return = pd.Series({"SPY.US": 0.11, "GLD.US": 0.05})
        mock.real_mean_return = pd.Series({"SPY.US": 0.08, "GLD.US": 0.02})
        mock.get_monthly_geometric_mean_return = MagicMock(
            return_value=pd.Series({"SPY.US": 0.009, "GLD.US": 0.004}))
        mock.annual_return_ts = pd.DataFrame(
            {"SPY.US": [0.12, 0.10], "GLD.US": [0.05, 0.06]}, index=years)
        return mock

    def test_scalar_metrics_use_last_row(self) -> None:
        mock = self._mock()
        with patch("okama_mcp.tools.asset_list.ok.AssetList", return_value=mock):
            out = al_tool.get_asset_returns(["SPY.US", "GLD.US"], ccy="USD")
        assert out["cagr"] == {"SPY.US": 0.12, "GLD.US": 0.06}
        assert out["cumulative_return"] == {"SPY.US": 0.36, "GLD.US": 0.18}
        assert out["mean_return"] == {"SPY.US": 0.11, "GLD.US": 0.05}
        assert out["real_mean_return"] == {"SPY.US": 0.08, "GLD.US": 0.02}
        assert out["monthly_geom_mean"] == {"SPY.US": 0.009, "GLD.US": 0.004}
        assert out["annual_returns"]["columns"] == ["SPY.US", "GLD.US"]

    def test_nominal_returns_without_inflation(self) -> None:
        class NominalAssetList(SimpleNamespace):
            @property
            def real_mean_return(self) -> pd.Series:
                raise AssertionError("Inflation-dependent property must not be accessed")

        mock = self._mock()
        del mock.real_mean_return
        nominal = NominalAssetList(**vars(mock))
        with patch("okama_mcp.tools.asset_list.ok.AssetList", return_value=nominal) as constructor:
            out = al_tool.get_asset_returns(["SPY.US", "GLD.US"], inflation=False)

        assert constructor.call_args.kwargs["inflation"] is False
        assert out["cagr"] == {"SPY.US": 0.12, "GLD.US": 0.06}
        assert out["mean_return"] == {"SPY.US": 0.11, "GLD.US": 0.05}
        assert out["real_mean_return"] is None

    def test_real_returns_require_inflation(self) -> None:
        with patch("okama_mcp.tools.asset_list.ok.AssetList") as constructor:
            with pytest.raises(OkamaMcpError, match="real=True requires inflation=True"):
                al_tool.get_asset_returns(["SPY.US"], inflation=False, real=True)
        constructor.assert_not_called()

    @pytest.mark.asyncio
    async def test_real_returns_requirement_survives_mcp_error_masking(self) -> None:
        with patch("okama_mcp.tools.asset_list.ok.AssetList") as constructor:
            async with Client(create_server()) as client:
                result = await client.call_tool_mcp(
                    "get_asset_returns", {"symbols": ["SPY.US"], "inflation": False, "real": True}
                )
        assert result.is_error
        assert "real=True requires inflation=True" in result.content[0].text
        constructor.assert_not_called()

    @pytest.mark.asyncio
    async def test_unexpected_asset_errors_remain_masked(self) -> None:
        with patch("okama_mcp.tools.asset_list.ok.AssetList", side_effect=RuntimeError("PRIVATE_BACKEND_PATH")):
            async with Client(create_server()) as client:
                result = await client.call_tool_mcp("get_asset_returns", {"symbols": ["SPY.US"]})
        assert result.is_error
        assert "PRIVATE_BACKEND_PATH" not in str(result.content)


class TestRollingReturns:
    def test_returns_rolling_frames(self) -> None:
        idx = pd.period_range("2016-01", periods=2, freq="M")
        rc = pd.DataFrame({"SPY.US": [0.09, 0.10]}, index=idx)
        rcr = pd.DataFrame({"SPY.US": [0.20, 0.22]}, index=idx)
        mock = SimpleNamespace()
        mock.symbols = ["SPY.US"]
        mock.currency = "USD"
        mock.get_rolling_cagr = MagicMock(return_value=rc)
        mock.get_rolling_cumulative_return = MagicMock(return_value=rcr)
        with patch("okama_mcp.tools.asset_list.ok.AssetList", return_value=mock):
            out = al_tool.get_rolling_returns(["SPY.US"], ccy="USD", window_months=12)
        assert out["window_months"] == 12
        assert out["rolling_cagr"]["columns"] == ["SPY.US"]
        assert out["rolling_cumulative_return"]["columns"] == ["SPY.US"]
        mock.get_rolling_cagr.assert_called_once_with(window=12, real=False)
        mock.get_rolling_cumulative_return.assert_called_once_with(window=12, real=False)


class TestServerRegistration:
    @pytest.mark.asyncio
    async def test_phase3_tools_registered(self) -> None:
        from okama_mcp.server import mcp

        tools = await mcp.list_tools()
        names = {t.name for t in tools}
        assert "get_asset_history" in names
        assert "compare_assets" in names
        assert "get_correlations" in names
        assert "get_rolling_risk" in names
        assert "get_dividend_info" in names
        assert "get_benchmark_metrics" in names
        assert {"get_index_alpha", "get_information_ratio"} <= names
        assert "get_asset_returns" in names
        assert "get_rolling_returns" in names


def test_active_history() -> None:
    frame = pd.DataFrame({"A.US": [float("nan"), 0.02]}, index=pd.period_range("2023-01", periods=2, freq="M"))
    with patch.object(al_tool.ok, "AssetList") as build:
        al = build.return_value
        al.index_alpha.return_value = frame
        al.index_information_ratio.return_value = frame * 10
        rates = {"2023-01": 0.001, "2022-11": 0.002}
        result = al_tool.get_index_alpha("B.US", ["A.US"], rolling_window=12, rf_return=rates)
        assert build.call_args.args[0] == ["B.US", "A.US"]
        args = al.index_alpha.call_args.kwargs
        assert args["rolling_window"] == 12
        assert args["rf_return"].to_dict() == {pd.Period(k, freq="M"): v for k, v in rates.items()}
        assert result["latest"] == {"A.US": 0.02}
        assert result["series"]["data"] == [[None], [0.02]]
        al_tool.get_index_alpha("B.US", ["A.US"], rf_return=0.04)
        al.index_alpha.assert_called_with(rolling_window=None, rf_return=0.04)
        ratio = al_tool.get_information_ratio("B.US", ["A.US"], rolling_window=60)
        al.index_information_ratio.assert_called_once_with(rolling_window=60)
        assert ratio["latest"] == {"A.US": 0.2}


@pytest.mark.parametrize("kwargs", [{"rf_return": {"2024-13": 0.01}}, {"rolling_window": 11}])
def test_invalid_alpha_inputs(kwargs: dict) -> None:
    with patch.object(al_tool.ok, "AssetList") as build, pytest.raises(OkamaMcpError):
        al_tool.get_index_alpha("B.US", ["A.US"], **kwargs)
    build.assert_not_called()
