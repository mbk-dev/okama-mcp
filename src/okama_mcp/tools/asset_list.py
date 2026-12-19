"""Multi-asset comparison tools: ``compare_assets``, ``get_correlations``.

okama.AssetList is the right primitive when the user wants to *compare* two or
more assets without committing to a portfolio (weights). ``describe()`` gives a
full statistical summary across 1/5/10-year windows and since-inception; the
correlation matrix is a separate tool because users often want only that.
"""

from __future__ import annotations

from typing import Any

import okama as ok
import pandas as pd
from fastmcp import FastMCP
from pydantic import TypeAdapter, ValidationError

from okama_mcp.discovery import reject_macro_symbols
from okama_mcp.errors import OkamaMcpError, PublicInputError, translates_okama_errors
from okama_mcp.schemas import BenchmarkMetric, Distribution, HistoryYears, PortfolioSpec, RiskFreeReturn
from okama_mcp.serialization import dataframe_to_json, value_to_json
from okama_mcp.tools.portfolio import _build_portfolio


def _build_asset_list(
    symbols: list[str],
    ccy: str,
    first_date: str | None,
    last_date: str | None,
    inflation: bool,
    portfolios: list[PortfolioSpec] | None = None,
) -> Any:
    reject_macro_symbols(symbols)
    resolved: list[Any] = list(symbols)
    for raw in portfolios or []:
        try:
            p_spec = PortfolioSpec.model_validate(raw)
        except ValidationError as exc:
            raise OkamaMcpError(f"Invalid portfolio spec: {exc.errors()}") from exc
        resolved.append(_build_portfolio(p_spec))
    if not resolved:
        raise OkamaMcpError("symbols must be a non-empty list of okama tickers")
    return ok.AssetList(
        resolved,
        ccy=ccy,
        first_date=first_date,
        last_date=last_date,
        inflation=inflation,
    )


@translates_okama_errors
def compare_assets(
    symbols: list[str],
    ccy: str = "USD",
    first_date: str | None = None,
    last_date: str | None = None,
    inflation: bool = True,
    portfolios: list[PortfolioSpec] | None = None,
    rf_return: float = 0.0,
    t_return: float = 0.0,
    years: HistoryYears | None = None,
) -> dict[str, Any]:
    """Compare several assets side-by-side.

    Returns okama's ``describe()`` table (CAGR, risk, drawdowns over 1/5/10-year
    windows and since inception) plus the joint date range and the chosen base
    currency. ``rf_return`` and ``t_return`` control the Sharpe and Sortino ratios.

    Parameters
    ----------
    symbols : list[str]
        Two or more okama tickers, e.g. ['GLD.US', 'VNQ.US'].
    ccy : str, default 'USD'
        Base currency for all metrics.
    first_date, last_date : str, optional
        ISO 'YYYY-MM' bounds.
    inflation : bool, default True
        Include the inflation series in ``describe()`` (limits date range by ~1 month).
    portfolios : list[dict], optional
        Optional list of portfolio specs to include as components alongside ``symbols``.
    rf_return : float, default 0.0
        Annual risk-free rate for the Sharpe ratio, as a decimal (0.10 = 10%).
        For historical analysis, a bank deposit index in the same currency
        over the same period can serve as a proxy (e.g. OKID.INDX for RUB).
        Use its annualized arithmetic mean return to match the Sharpe calculation.
        State the chosen rate, source and assumptions.
    """
    al = _build_asset_list(symbols, ccy, first_date, last_date, inflation, portfolios=portfolios)
    desc = al.describe(years=tuple(years)) if years else al.describe()
    sharpe = al.get_sharpe_ratio(rf_return=rf_return)
    sortino = al.get_sortino_ratio(t_return=t_return)
    return {
        "symbols": list(getattr(al, "symbols", symbols)),
        "ccy": getattr(al, "currency", ccy),
        "first_date": value_to_json(getattr(al, "first_date", None)),
        "last_date": value_to_json(getattr(al, "last_date", None)),
        "describe": dataframe_to_json(desc),
        "sharpe_ratio": {str(k): value_to_json(v) for k, v in sharpe.items()},
        "sortino_ratio": {str(k): value_to_json(v) for k, v in sortino.items()},
    }


@translates_okama_errors
def get_correlations(
    symbols: list[str],
    ccy: str = "USD",
    first_date: str | None = None,
    last_date: str | None = None,
    inflation: bool = True,
    portfolios: list[PortfolioSpec] | None = None,
) -> dict[str, Any]:
    """Return the correlation matrix of monthly returns for the given assets.

    The inflation series, if present, is dropped before computing correlations —
    correlations between returns and inflation are rarely actionable, and
    including it pollutes the matrix with a single near-constant series.

    Parameters
    ----------
    portfolios : list[dict], optional
        Optional list of portfolio specs to include as components alongside ``symbols``.
    """
    al = _build_asset_list(symbols, ccy, first_date, last_date, inflation, portfolios=portfolios)
    ror = al.assets_ror

    inflation_label = getattr(al, "inflation", None)
    if inflation_label and inflation_label in ror.columns:
        ror = ror.drop(columns=[inflation_label])

    corr = ror.corr()
    return {
        "symbols": list(getattr(al, "symbols", symbols)),
        "ccy": getattr(al, "currency", ccy),
        "correlations": dataframe_to_json(corr),
    }


@translates_okama_errors
def get_rolling_risk(
    symbols: list[str],
    ccy: str,
    window_months: int = 12,
    first_date: str | None = None,
    last_date: str | None = None,
    portfolios: list[PortfolioSpec] | None = None,
) -> dict[str, Any]:
    """Rolling annualized risk (std of monthly returns) for each asset.

    Parameters
    ----------
    portfolios : list[dict], optional
        Optional list of portfolio specs to include as components alongside ``symbols``.
    """
    if window_months < 1:
        raise OkamaMcpError("window_months must be a positive number of months")
    al = _build_asset_list(symbols, ccy, first_date, last_date, inflation=False, portfolios=portfolios)
    df = al.get_rolling_risk_annual(window=window_months)
    return {
        "currency": ccy,
        "window_months": window_months,
        "rolling_risk_annual": dataframe_to_json(df),
    }


@translates_okama_errors
def get_dividend_info(
    symbols: list[str],
    ccy: str,
    first_date: str | None = None,
    last_date: str | None = None,
    include_history: bool = False,
) -> dict[str, Any]:
    """Dividend summary per asset: current LTM yield, 5-year mean yield,
    and the current streaks of dividend-paying / dividend-growing years."""
    al = _build_asset_list(symbols, ccy, first_date, last_date, inflation=False)
    ltm = al.dividend_yield.iloc[-1]
    mean5 = al.get_dividend_mean_yield(period=5)
    paying = al.dividend_paying_years.iloc[-1]
    growing = al.dividend_growing_years.iloc[-1]

    def _series_dict(s: Any) -> dict[str, Any]:
        return {str(k): value_to_json(v) for k, v in s.items()}

    return {
        "currency": ccy,
        **({"dividend_yield": dataframe_to_json(al.dividend_yield)} if include_history else {}),
        "ltm_dividend_yield": _series_dict(ltm),
        "mean_yield_5y": _series_dict(mean5),
        "paying_years_streak": {str(k): int(v) for k, v in paying.items()},
        "growing_years_streak": {str(k): int(v) for k, v in growing.items()},
    }


def _benchmark_list(
    benchmark: str,
    symbols: list[str],
    ccy: str,
    first_date: str | None,
    last_date: str | None,
    portfolios: list[PortfolioSpec] | None,
    rolling_window: int | None,
) -> Any:
    if not benchmark:
        raise PublicInputError("benchmark must be a non-empty okama ticker")
    if not symbols and not portfolios:
        raise PublicInputError("Provide at least one symbol or portfolio to compare")
    if rolling_window is not None and rolling_window < 12:
        raise PublicInputError("rolling_window must be at least 12 months")
    return _build_asset_list(
        [benchmark, *symbols], ccy, first_date, last_date, inflation=False, portfolios=portfolios
    )


def _risk_free_rate(rf_return: RiskFreeReturn) -> float | pd.Series:
    try:
        rate = TypeAdapter(RiskFreeReturn).validate_python(rf_return)
    except ValidationError as exc:
        raise PublicInputError("Use a finite rate > -1 or a nonempty YYYY-MM mapping of such rates") from exc
    if isinstance(rate, dict):
        return pd.Series(list(rate.values()), index=pd.PeriodIndex(list(rate), freq="M"))
    return rate


def _last_row(df: pd.DataFrame) -> dict[str, Any]:
    if df.empty:
        return {}
    return {str(k): value_to_json(v) for k, v in df.iloc[-1].items()}


@translates_okama_errors
def get_index_alpha(
    benchmark: str,
    symbols: list[str],
    ccy: str = "USD",
    first_date: str | None = None,
    last_date: str | None = None,
    portfolios: list[PortfolioSpec] | None = None,
    rolling_window: int | None = None,
    rf_return: RiskFreeReturn = 0.0,
) -> dict[str, Any]:
    """Return latest values and monthly history of annualized Jensen's alpha against the benchmark.

    Use an expanding window by default or rolling_window >= 12 months.
    rf_return is an effective annual rate (0.04 for 4%) or a YYYY-MM mapping
    of monthly decimal returns in ccy. Missing months are never zero-filled.
    """
    rate = _risk_free_rate(rf_return)
    al = _benchmark_list(benchmark, symbols, ccy, first_date, last_date, portfolios, rolling_window)
    frame = al.index_alpha(rolling_window=rolling_window, rf_return=rate)
    return {
        "benchmark": benchmark,
        "ccy": al.currency,
        "rolling_window": rolling_window,
        "latest": _last_row(frame),
        "series": dataframe_to_json(frame),
    }


@translates_okama_errors
def get_information_ratio(
    benchmark: str,
    symbols: list[str],
    ccy: str = "USD",
    first_date: str | None = None,
    last_date: str | None = None,
    portfolios: list[PortfolioSpec] | None = None,
    rolling_window: int | None = None,
) -> dict[str, Any]:
    """Return latest values and monthly history of annualized information ratios against the benchmark.

    Use an expanding window by default or rolling_window >= 12 months.
    """
    al = _benchmark_list(benchmark, symbols, ccy, first_date, last_date, portfolios, rolling_window)
    frame = al.index_information_ratio(rolling_window=rolling_window)
    return {
        "benchmark": benchmark,
        "ccy": al.currency,
        "rolling_window": rolling_window,
        "latest": _last_row(frame),
        "series": dataframe_to_json(frame),
    }


@translates_okama_errors
def get_benchmark_metrics(
    benchmark: str,
    symbols: list[str],
    ccy: str = "USD",
    first_date: str | None = None,
    last_date: str | None = None,
    portfolios: list[PortfolioSpec] | None = None,
    rolling_window: int | None = None,
    rf_return: RiskFreeReturn = 0.0,
) -> dict[str, Any]:
    """Metrics of each asset relative to a benchmark/index.

    Builds an AssetList with ``benchmark`` first (okama treats the first symbol as
    the index), then ``symbols`` and any nested ``portfolios``. Returns the latest
    value per asset of: beta, correlation with the index, annualized tracking
    difference, tracking error, Jensen's alpha and information ratio.
    rf_return affects alpha only. Pass an effective annual decimal rate or
    a YYYY-MM mapping of monthly decimal returns in ccy.
    ``rolling_window`` (months, >= 12) switches
    okama to a moving window; the response still reports the most recent row.
    """
    rate = _risk_free_rate(rf_return)
    al = _benchmark_list(benchmark, symbols, ccy, first_date, last_date, portfolios, rolling_window)
    return {
        "benchmark": benchmark,
        "ccy": getattr(al, "currency", ccy),
        "rolling_window": rolling_window,
        "alpha": _last_row(al.index_alpha(rolling_window=rolling_window, rf_return=rate)),
        "information_ratio": _last_row(al.index_information_ratio(rolling_window=rolling_window)),
        "beta": _last_row(al.index_beta(rolling_window=rolling_window)),
        "correlation": _last_row(al.index_corr(rolling_window=rolling_window)),
        "tracking_difference_annualized": _last_row(
            al.tracking_difference_annualized(rolling_window=rolling_window)
        ),
        "tracking_error": _last_row(al.tracking_error(rolling_window=rolling_window)),
    }


@translates_okama_errors
def get_asset_returns(
    symbols: list[str],
    ccy: str = "USD",
    first_date: str | None = None,
    last_date: str | None = None,
    inflation: bool = True,
    portfolios: list[PortfolioSpec] | None = None,
    period: int | None = None,
    real: bool = False,
    include_history: bool = False,
    full: bool = False,
) -> dict[str, Any]:
    """Return metrics for each asset (and any nested ``portfolios``).

    include_history adds nominal monthly returns and wealth plus expanding CAGR and cumulative return.
    Scalar metrics are the latest (since-inception) value: ``cagr`` and
    ``cumulative_return`` are the last row of okama's expanding series;
    ``mean_return``/``real_mean_return``/``monthly_geom_mean`` are annualized
    per-asset values. ``annual_returns`` is the per-calendar-year return table.
    ``real=True`` returns inflation-adjusted CAGR/cumulative return (needs
    ``inflation=True``); ``period`` limits CAGR to the last N years.
    ``real_mean_return`` is None when ``inflation=False``; nominal metrics
    remain available without loading inflation data.
    """
    if real and not inflation:
        raise PublicInputError("real=True requires inflation=True; enable inflation or request nominal returns")
    al = _build_asset_list(symbols, ccy, first_date, last_date, inflation, portfolios=portfolios)

    cagr = al.get_cagr(period=period, real=real)
    cumulative = al.get_cumulative_return(real=real)
    history = {}
    if include_history:
        history = {"history": {
            "monthly_returns": dataframe_to_json(al.assets_ror, full=full),
            "wealth_indexes": dataframe_to_json(al.wealth_indexes, full=full),
            "cagr": dataframe_to_json(cagr, full=full),
            "cumulative_return": dataframe_to_json(cumulative, full=full),
        }}

    def _series(s: Any) -> dict[str, Any]:
        return {str(k): value_to_json(v) for k, v in s.items()}

    return {
        "ccy": getattr(al, "currency", ccy),
        "period": period,
        "real": real,
        **history,
        "cagr": _last_row(cagr),
        "cumulative_return": _last_row(cumulative),
        "mean_return": _series(al.mean_return),
        "real_mean_return": _series(al.real_mean_return) if inflation else None,
        "monthly_geom_mean": _series(al.get_monthly_geometric_mean_return()),
        "annual_returns": dataframe_to_json(al.annual_return_ts),
    }


@translates_okama_errors
def get_rolling_returns(
    symbols: list[str],
    ccy: str = "USD",
    window_months: int = 12,
    real: bool = False,
    first_date: str | None = None,
    last_date: str | None = None,
    portfolios: list[PortfolioSpec] | None = None,
) -> dict[str, Any]:
    """Rolling CAGR and rolling cumulative return for each asset.

    ``window_months`` is the moving-window size (okama recommends >= 12).
    ``real=True`` computes inflation-adjusted values (needs ``inflation`` data).
    """
    if window_months < 1:
        raise OkamaMcpError("window_months must be a positive number of months")
    al = _build_asset_list(symbols, ccy, first_date, last_date, inflation=real, portfolios=portfolios)
    return {
        "ccy": getattr(al, "currency", ccy),
        "window_months": window_months,
        "real": real,
        "rolling_cagr": dataframe_to_json(al.get_rolling_cagr(window=window_months, real=real)),
        "rolling_cumulative_return": dataframe_to_json(
            al.get_rolling_cumulative_return(window=window_months, real=real)
        ),
    }


def _benchmark_frame(al: Any, metric: BenchmarkMetric, rolling_window: int | None) -> pd.DataFrame:
    methods = {"beta": "index_beta", "correlation": "index_corr", "tracking_error": "tracking_error",
               "tracking_difference": "tracking_difference",
               "tracking_difference_annualized": "tracking_difference_annualized"}
    return getattr(al, methods[metric])(rolling_window=rolling_window)


@translates_okama_errors
def get_benchmark_history(
    benchmark: str,
    symbols: list[str],
    metric: BenchmarkMetric = "beta",
    rolling_window: int | None = None,
    ccy: str = "USD",
    first_date: str | None = None,
    last_date: str | None = None,
    portfolios: list[PortfolioSpec] | None = None,
    full: bool = False,
) -> dict[str, Any]:
    """Monthly beta, correlation, tracking difference or error. Expanding by default, rolling from 12 months."""
    al = _benchmark_list(benchmark, symbols, ccy, first_date, last_date, portfolios, rolling_window)
    frame = _benchmark_frame(al, metric, rolling_window)
    return {"metric": metric, "benchmark": benchmark, "ccy": ccy, "rolling_window": rolling_window,
            "latest": _last_row(frame), "series": dataframe_to_json(frame, full=full)}


@translates_okama_errors
def get_covariance_matrix(
    symbols: list[str],
    ccy: str = "USD",
    first_date: str | None = None,
    last_date: str | None = None,
    portfolios: list[PortfolioSpec] | None = None,
) -> dict[str, Any]:
    """Sample covariance of monthly decimal returns in one currency, without annualization."""
    al = _build_asset_list(symbols, ccy, first_date, last_date, inflation=False, portfolios=portfolios)
    return {"ccy": ccy, "covariance": dataframe_to_json(al.assets_ror.cov(), full=True)}


@translates_okama_errors
def get_assets_drawdowns(
    symbols: list[str],
    ccy: str = "USD",
    first_date: str | None = None,
    last_date: str | None = None,
    portfolios: list[PortfolioSpec] | None = None,
    full: bool = False,
) -> dict[str, Any]:
    """Monthly drawdowns and the deepest drawdown per asset or portfolio."""
    al = _build_asset_list(symbols, ccy, first_date, last_date, inflation=False, portfolios=portfolios)
    frame = al.drawdowns
    return {"ccy": ccy, "drawdowns": dataframe_to_json(frame, full=full),
            "max_drawdown": {str(k): value_to_json(v) for k, v in frame.min().items()}}


@translates_okama_errors
def get_assets_return_moments(
    symbols: list[str],
    ccy: str = "USD",
    first_date: str | None = None,
    last_date: str | None = None,
    portfolios: list[PortfolioSpec] | None = None,
    rolling_window: int | None = None,
    full: bool = False,
) -> dict[str, Any]:
    """Compare expanding or rolling skewness and excess kurtosis of monthly returns."""
    al = _build_asset_list(symbols, ccy, first_date, last_date, inflation=False, portfolios=portfolios)
    if rolling_window is None:
        skew, kurt = al.skewness, al.kurtosis
    else:
        skew = al.skewness_rolling(window=rolling_window)
        kurt = al.kurtosis_rolling(window=rolling_window)
    return {"rolling_window": rolling_window, "skewness": dataframe_to_json(skew, full=full),
            "kurtosis": dataframe_to_json(kurt, full=full)}


@translates_okama_errors
def get_assets_distribution_fit(
    symbols: list[str],
    ccy: str = "USD",
    first_date: str | None = None,
    last_date: str | None = None,
    portfolios: list[PortfolioSpec] | None = None,
    distribution: Distribution = "norm",
) -> dict[str, Any]:
    """Jarque-Bera normality and Kolmogorov-Smirnov fit tests on monthly returns for each asset."""
    al = _build_asset_list(symbols, ccy, first_date, last_date, inflation=False, portfolios=portfolios)
    return {"distribution": distribution, "jarque_bera": dataframe_to_json(al.jarque_bera),
            "kstest": dataframe_to_json(al.kstest(distr=distribution))}


def register(mcp: FastMCP) -> None:
    """Register asset-list tools with the FastMCP server."""
    mcp.tool(compare_assets, annotations={"readOnlyHint": True})
    mcp.tool(get_correlations, annotations={"readOnlyHint": True})
    mcp.tool(get_rolling_risk, annotations={"readOnlyHint": True})
    mcp.tool(get_dividend_info, annotations={"readOnlyHint": True})
    mcp.tool(get_benchmark_metrics, annotations={"readOnlyHint": True})
    mcp.tool(get_index_alpha, annotations={"readOnlyHint": True})
    mcp.tool(get_information_ratio, annotations={"readOnlyHint": True})
    mcp.tool(get_asset_returns, annotations={"readOnlyHint": True})
    mcp.tool(get_rolling_returns, annotations={"readOnlyHint": True})
    mcp.tool(get_benchmark_history, annotations={"readOnlyHint": True})
    mcp.tool(get_covariance_matrix, annotations={"readOnlyHint": True})
    mcp.tool(get_assets_drawdowns, annotations={"readOnlyHint": True})
    mcp.tool(get_assets_return_moments, annotations={"readOnlyHint": True})
    mcp.tool(get_assets_distribution_fit, annotations={"readOnlyHint": True})
