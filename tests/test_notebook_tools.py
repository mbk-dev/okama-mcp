"""Regression checks for notebook examples exposed through MCP."""

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from okama_mcp.server import create_server
from okama_mcp.tools import asset_list, frontier, plots, portfolio

MONTHS = pd.period_range("2020-01", periods=3, freq="M")
FRAME = pd.DataFrame({"A.US": [0.4, 0.5, 0.6], "B.US": [0.6, 0.5, 0.4]}, index=MONTHS)
SPEC = {"assets": ["A.US", "B.US"], "weights": [0.5, 0.5]}
PNG = b"\x89PNG"


def test_portfolio_histories() -> None:
    pf = MagicMock(weights_ts=FRAME, weights=[0.5, 0.5], symbols=list(FRAME))
    pf.rebalancing_events = pd.Series(["abs", "calendar"], index=MONTHS[1:])
    pf.dividends = FRAME["A.US"]
    pf.dividend_yield = FRAME["B.US"]
    pf.percentile_cagr.return_value = pd.DataFrame({10: [-0.01], 90: [0.12]})
    with patch.object(portfolio, "_build_portfolio", return_value=pf):
        portfolio.clear_cache()
        try:
            events = portfolio.get_rebalancing_events(SPEC)
            assert events["by_type"] == {"abs": 1, "calendar": 1}
            assert events["events"]["index"] == ["2020-02-29", "2020-03-31"]
            assert portfolio.get_portfolio_weights_history(SPEC)["max_abs_deviation"]["B.US"] == 0.1
            assert portfolio.get_portfolio_dividends(SPEC)["dividend_yield"]["values"][0] == 0.6
            assert portfolio.get_historical_cagr_percentiles(SPEC, 1, [10, 90])["percentiles"]["data"] == [[-0.01, 0.12]]
            pf.percentile_cagr.assert_called_once_with(years=1, percentiles=[10, 90])
            assert plots.plot_portfolio_weights(SPEC).data.startswith(PNG)
        finally:
            portfolio.clear_cache()


def test_benchmark_series_and_charts() -> None:
    with patch.object(asset_list.ok, "AssetList") as build:
        al = build.return_value
        al.index_beta.return_value = FRAME
        al.tracking_difference.return_value = FRAME / 10
        result = asset_list.get_benchmark_history("X.US", list(FRAME), metric="tracking_difference", rolling_window=24)
        assert build.call_args.args[0] == ["X.US", "A.US", "B.US"]
        al.tracking_difference.assert_called_once_with(rolling_window=24)
        assert result["series"]["data"][0] == [0.04, 0.06]
        assert plots.plot_benchmark_history("X.US", list(FRAME), metric="beta").data.startswith(PNG)
        al.symbols = list(FRAME)
        al.risk_annual = FRAME
        al.get_cagr.return_value = FRAME
        assert plots.plot_risk_return(list(FRAME)).data.startswith(PNG)


@pytest.mark.asyncio
async def test_notebook_registry() -> None:
    names = {t.name for t in await create_server().list_tools()}
    assert {"get_rebalancing_events", "get_portfolio_weights_history", "plot_portfolio_weights",
            "get_benchmark_history", "plot_benchmark_history", "get_portfolio_dividends",
            "get_historical_cagr_percentiles", "plot_risk_return"} <= names


@pytest.mark.parametrize("model", ["single", "multi"])
def test_frontier_models(model: str) -> None:
    spec = {"assets": ["A.US", "B.US", "C.US"], "model": model, "n_points": 3}
    points = pd.DataFrame({"Risk": [0.04, 0.1], "CAGR": [0.02, 0.08], "Mean return": [0.03, 0.09]})
    ef = MagicMock(symbols=spec["assets"], ef_points=points, mdp_points=points, gmv_annualized=(0.04, 0.03),
                   gmv_annual_values=(0.05, 0.04), gmv_monthly_weights=[0.1, 0.2, 0.7],
                   gmv_annual_weights=[0.2, 0.3, 0.5], gmv_monthly=(0.01, 0.002),
                   first_date=pd.Timestamp("2010-01-01"), last_date=pd.Timestamp("2024-12-31"))
    ef.get_monte_carlo.return_value = points
    ef.get_tangency_portfolio.return_value = {"Risk": 0.1, "Rate_of_return": 0.08}
    ef.global_max_return_portfolio = {"Weights": [0, 1, 0], "Risk": 0.2, "CAGR": 0.13, "Risk_monthly": 0.06}
    ef.optimize_return.return_value = {"Weights": [1, 0, 0], "Risk_monthly": 0.05, "Mean_return_monthly": 0.01}
    ef.minimize_risk.return_value = {"Risk": 0.1, "CAGR": 0.08, "Mean return": 0.09,
                                     "A.US": 0.4, "B.US": 0.3, "C.US": 0.3}
    ctor = "EfficientFrontierSingle" if model == "single" else "EfficientFrontier"
    frontier.clear_cache()
    with patch.object(frontier.ok, ctor, return_value=ef) as build:
        try:
            out = frontier.get_min_risk_for_return(spec, 0.08)
            assert out["weights"]["A.US"] == 0.4
            ef.minimize_risk.assert_called_once_with(0.08)
            assert ("rebalancing_strategy" in build.call_args.kwargs) == (model == "multi")
            ef.get_most_diversified_portfolio.return_value = {**ef.minimize_risk.return_value,
                                                              "Diversification ratio": 1.5}
            assert set(frontier.get_most_diversified_portfolio(spec)["weights"]) == set(spec["assets"])
            maximum = frontier.get_max_return_portfolio(spec)
            assert maximum["weights"]["A.US"] == (1 if model == "single" else 0)
            assert frontier.get_min_variance_portfolio(spec)["weights"]["C.US"] == (0.7 if model == "single" else 0.5)
            assert frontier.get_diversified_frontier(spec)["points"]["data"][1][1] == 0.08
            assert frontier.get_random_portfolios(spec, n=2)["points"]["data"][0][0] == 0.04
            for chart in (plots.plot_random_portfolios, plots.plot_pair_frontiers, plots.plot_capital_market_line):
                assert chart(spec).data.startswith(PNG)
            expected = "mean_return" if model == "single" else "cagr"
            assert ef.get_tangency_portfolio.call_args.kwargs["rate_of_return"] == expected
        finally:
            frontier.clear_cache()


def test_asset_statistics() -> None:
    with patch.object(asset_list.ok, "AssetList") as build:
        al = build.return_value
        al.assets_ror = FRAME
        al.drawdowns = -FRAME
        al.skewness_rolling.return_value = FRAME
        al.kurtosis_rolling.return_value = -FRAME
        al.jarque_bera = al.kstest.return_value = FRAME
        names = list(FRAME)
        assert asset_list.get_covariance_matrix(names)["covariance"]["data"][0] == [0.01, -0.01]
        assert asset_list.get_assets_drawdowns(names)["max_drawdown"]["B.US"] == -0.6
        moments = asset_list.get_assets_return_moments(names, rolling_window=36)
        al.skewness_rolling.assert_called_once_with(window=36)
        assert moments["kurtosis"]["data"][0][0] == -0.4
        fit = asset_list.get_assets_distribution_fit(names, distribution="lognorm")
        al.kstest.assert_called_once_with(distr="lognorm")
        assert fit["jarque_bera"]["columns"] == names


def test_optional_portfolio_and_asset_history() -> None:
    pf = MagicMock(wealth_index_with_assets=FRAME, semideviation_annual=0.15, table=FRAME, risk_annual=FRAME["A.US"],
                   assets_first_dates={}, assets_last_dates={}, newest_asset="A.US")
    pf.get_cagr.return_value = pf.get_cumulative_return.return_value = FRAME
    pf.annual_return_ts.return_value = FRAME["B.US"]
    pf.describe.return_value = FRAME
    from okama_mcp.schemas import PortfolioSpec
    with patch.object(portfolio, "_get_portfolio", return_value=(PortfolioSpec(**SPEC), pf)):
        assert portfolio.get_portfolio_wealth_index(SPEC, include_assets=True)["wealth_index"]["columns"] == list(FRAME)
        data = portfolio.analyze_portfolio(SPEC, years=[2, 4], include_details=True)
        assert data["details"]["semideviation_annual"] == 0.15
        pf.describe.assert_called_once_with(years=(2, 4))
    with patch.object(asset_list.ok, "AssetList") as build:
        al = build.return_value
        al.assets_ror = al.wealth_indexes = al.dividend_yield = FRAME
        al.get_cagr.return_value = al.get_cumulative_return.return_value = al.annual_return_ts = FRAME
        al.mean_return = al.get_monthly_geometric_mean_return.return_value = FRAME["B.US"]
        out = asset_list.get_asset_returns(list(FRAME), inflation=False, include_history=True)
        assert out["history"]["monthly_returns"]["data"][1] == [0.5, 0.5]
        al.get_cumulative_return.assert_called_once_with(real=False)


def test_macro_overrides() -> None:
    from okama_mcp.tools import macro
    with patch.object(macro.ok, "Inflation") as build:
        infl = build.return_value
        infl.values_monthly = infl.annual_inflation_ts = FRAME["A.US"]
        infl.describe.return_value = FRAME
        macro.get_inflation(monthly_overrides={"2020-03": 0.02}, years=[3], include_describe=True)
        infl.set_values_monthly.assert_called_once_with(date="2020-03", value=0.02)
        infl.describe.assert_called_once_with(years=(3,))


def test_skip_infeasible_pairs() -> None:
    from okama_mcp.schemas import FrontierSpec
    from okama_mcp.errors import OkamaMcpError
    spec = FrontierSpec(assets=["A.US", "B.US", "C.US"], bounds=[[0, 0.4], [0, 0.4], [0, 0.8]])
    ef = MagicMock(symbols=spec.assets, first_date=pd.Timestamp("2019-01"), last_date=pd.Timestamp("2020-12"))
    ef.ef_points = pd.DataFrame({"Risk": [0.05], "CAGR": [0.04]})
    with patch.object(plots, "_get_frontier", return_value=(spec, ef)) as get:
        plots.plot_pair_frontiers(spec)
        assert [call.args[0].assets for call in get.call_args_list[1:]] == [["A.US", "C.US"], ["B.US", "C.US"]]
        spec.bounds = [[0, 0.4]] * 3
        with pytest.raises(OkamaMcpError, match="feasible"):
            plots.plot_pair_frontiers(spec)


def test_backtest_payment_indexation() -> None:
    pf = MagicMock(symbol="P.PF", first_date=pd.Timestamp("2020-01"), last_date=pd.Timestamp("2020-12"))
    pf.ror = pd.Series([0.0] * 12, index=pd.period_range("2020-01", periods=12, freq="M"))
    pf.dcf.wealth_index.return_value = pd.DataFrame({"P.PF": [1000] * 12}, index=pf.ror.index)
    flow = pf.dcf.cashflow_parameters
    flow.NAME, flow.frequency, flow.periods_per_year = "fixed_amount", "month", 12
    flow.amount, flow.indexation = 100, 0.12
    pf.dcf.monte_carlo_wealth.return_value = FRAME
    spec = MagicMock(percentiles=[50])
    with patch.object(plots, "_prepare_dcf", return_value=(pf, spec)):
        plots.plot_monte_carlo(SPEC, {}, {}, backtest=True)
    assert flow.amount == pytest.approx(112.0)
