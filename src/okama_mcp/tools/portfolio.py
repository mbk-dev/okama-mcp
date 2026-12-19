"""Portfolio backtest tools: analyze_portfolio, drawdowns, var/cvar, wealth_index.

Each tool accepts the same ``PortfolioSpec`` dict so the LLM passes a single
self-contained portfolio definition with every call. Constructed
``okama.Portfolio`` objects for read-only analysis are cached by the canonical hash of the spec — a
typical AI conversation calls four or five tools against the same portfolio in
a row, and the constructor is expensive (HTTP + pandas).
"""

from __future__ import annotations

import csv
import io
import re
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

import okama as ok
from fastmcp import FastMCP
from pydantic import ValidationError

from okama_mcp.cache import SpecCache, make_key
from okama_mcp.discovery import proxy_warnings, reject_macro_symbols
from okama_mcp.errors import OkamaMcpError, PublicInputError, translates_okama_errors
from okama_mcp.schemas import HistoryYears, Percentiles, PortfolioCSVSpec, PortfolioSpec
import pandas as pd

from okama_mcp.serialization import (
    dataframe_to_json,
    series_to_json,
    to_json,
    value_to_json,
)


def _scalar_last(value: Any) -> Any:
    """Reduce a pandas Series to its final value; pass scalars through.

    ``Portfolio.risk_annual`` and similar expanding-window properties return a
    Series. The "headline" annual figure is its last entry.
    """
    if isinstance(value, pd.Series):
        return value.iloc[-1] if len(value) else None
    return value

# Module-level cache shared across all portfolio tools.
_portfolio_cache: SpecCache = SpecCache(max_size=64, ttl_seconds=3600.0)


def clear_cache() -> None:
    """Drop all cached Portfolio objects (used by tests)."""
    _portfolio_cache.clear()


def _validate(spec: PortfolioSpec | dict[str, Any]) -> PortfolioSpec:
    try:
        return PortfolioSpec.model_validate(spec)
    except ValidationError as exc:
        raise OkamaMcpError(f"Invalid portfolio spec: {exc.errors()}") from exc


def _asset_symbols(assets: list[Any]) -> list[str]:
    symbols = []
    for asset in assets:
        if isinstance(asset, PortfolioSpec):
            symbols.extend(_asset_symbols(asset.assets))
        else:
            symbols.append(asset)
    return symbols


def _resolve_assets(assets: list[Any]) -> list[Any]:
    """Map a spec assets list to okama-ready elements.

    A ticker string passes through unchanged; a nested ``PortfolioSpec`` is built
    into an ``okama.Portfolio`` object, which okama accepts as an asset-like
    component (it has ``.symbol`` and ``.ror``).
    """
    reject_macro_symbols(item for item in assets if isinstance(item, str))
    resolved: list[Any] = []
    for item in assets:
        if isinstance(item, PortfolioSpec):
            resolved.append(_build_portfolio(item))
        else:
            resolved.append(item)
    return resolved


def _build_portfolio(spec: PortfolioSpec) -> Any:
    rebalance = ok.Rebalance(
        period=spec.rebalancing_strategy.period,
        abs_deviation=spec.rebalancing_strategy.abs_deviation,
        rel_deviation=spec.rebalancing_strategy.rel_deviation,
    )
    return ok.Portfolio(
        assets=_resolve_assets(spec.assets),
        weights=list(spec.weights) if spec.weights is not None else None,
        ccy=spec.ccy,
        first_date=spec.first_date,
        last_date=spec.last_date,
        inflation=spec.inflation,
        rebalancing_strategy=rebalance,
        symbol=spec.symbol,
    )


def _get_portfolio(
    spec_dict: PortfolioSpec | dict[str, Any],
    *,
    use_cache: bool = True,
) -> tuple[PortfolioSpec, Any]:
    """Validate the spec and build a fresh portfolio when the caller mutates its settings."""
    spec = _validate(spec_dict)
    if not use_cache:
        return spec, _build_portfolio(spec)
    key = make_key(spec.model_dump())
    pf = _portfolio_cache.get_or_compute(key, lambda: _build_portfolio(spec))
    return spec, pf


def _weights_dict(pf: Any, spec: PortfolioSpec) -> dict[str, float]:
    # Avoid `or` chains — Portfolio.weights may be a numpy array, whose truth
    # value is ambiguous. Pick the first non-None source explicitly.
    pf_weights = getattr(pf, "weights", None)
    if pf_weights is not None:
        weights = list(pf_weights)
    elif spec.weights is not None:
        weights = list(spec.weights)
    else:
        n = len(spec.assets)
        weights = [1.0 / n] * n
    # Labels come from the resolved symbols (a nested portfolio contributes its
    # .PF symbol); spec.assets may contain nested specs that are not valid keys.
    syms = getattr(pf, "symbols", None)
    labels = list(syms) if syms is not None else [a for a in spec.assets if isinstance(a, str)]
    return {str(symbol): value_to_json(w) for symbol, w in zip(labels, weights, strict=False)}


def _scalar_cagr(pf: Any) -> float | None:
    """Extract the headline CAGR (inception) from ``Portfolio.get_cagr()``.

    ``get_cagr()`` returns a DataFrame; the first column is the portfolio's own
    CAGR and other columns may include inflation. We take the portfolio column.
    """
    try:
        df = pf.get_cagr()
    except Exception:  # noqa: BLE001 — fall through to None for robustness
        return None
    try:
        portfolio_symbol = getattr(pf, "symbol", None)
        if portfolio_symbol and portfolio_symbol in df.columns:
            return value_to_json(float(df[portfolio_symbol].iloc[-1]))
        return value_to_json(float(df.iloc[-1, 0]))
    except Exception:  # noqa: BLE001
        return None


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


@translates_okama_errors
def analyze_portfolio(
    portfolio: PortfolioSpec,
    rf_return: float = 0.0,
    t_return: float = 0.0,
    years: HistoryYears | None = None,
    include_details: bool = False,
    return_type: Literal["cagr", "arithmetic_mean"] = "cagr",
) -> dict[str, Any]:
    """Backtest summary for a portfolio: CAGR, risk, drawdowns, describe table.

    include_details adds composition, component dates, semideviation and historical risk/return series.
    years sets the describe periods. return_type selects the calendar-year return calculation.
    ``t_return`` is the target return for the Sortino ratio. ``portfolio`` must match
    :class:`PortfolioSpec` (``assets`` entries may be tickers or nested portfolio objects).

    Parameters
    ----------
    rf_return : float, default 0.0
        Annual risk-free rate for the Sharpe ratio, as a decimal (0.10 = 10%).
        For historical analysis, a bank deposit index in the same currency
        over the same period can serve as a proxy (e.g. OKID.INDX for RUB).
        Use its annualized arithmetic mean return to match the Sharpe calculation.
        State the chosen rate, source and assumptions.
    """
    spec, pf = _get_portfolio(portfolio)
    result = {
        **proxy_warnings(_asset_symbols(spec.assets)),
        "spec": spec.model_dump(),
        "weights": _weights_dict(pf, spec),
        "ccy": getattr(pf, "currency", spec.ccy),
        "first_date": value_to_json(getattr(pf, "first_date", None)),
        "last_date": value_to_json(getattr(pf, "last_date", None)),
        "period_years": value_to_json(getattr(pf, "period_length", None)),
        "metrics": {
            "cagr": _scalar_cagr(pf),
            "mean_return_annual": value_to_json(
                _scalar_last(getattr(pf, "mean_return_annual", None))
            ),
            "risk_annual": value_to_json(_scalar_last(getattr(pf, "risk_annual", None))),
            "sharpe_ratio": value_to_json(float(pf.get_sharpe_ratio(rf_return=rf_return))),
            "sortino_ratio": value_to_json(float(pf.get_sortino_ratio(t_return=t_return))),
        },
        "describe": dataframe_to_json(pf.describe(years=tuple(years)) if years else pf.describe()),
    }
    if include_details:
        result["details"] = to_json({
            "table": pf.table, "assets_first_dates": pf.assets_first_dates,
            "assets_last_dates": pf.assets_last_dates, "newest_asset": pf.newest_asset,
            "semideviation_annual": pf.semideviation_annual, "risk_annual": pf.risk_annual,
            "cagr": pf.get_cagr(), "cumulative_return": pf.get_cumulative_return(),
            "annual_returns": pf.annual_return_ts(return_type=return_type),
        })
    return result


@translates_okama_errors
def get_portfolio_drawdowns(portfolio: PortfolioSpec) -> dict[str, Any]:
    """Drawdown time series for a portfolio plus headline max-drawdown stats.

    Drawdown is the percentage decline from a previous peak in the wealth index.
    """
    spec, pf = _get_portfolio(portfolio)
    dd_series = pf.drawdowns
    recovery = getattr(pf, "recovery_period", None)

    max_dd = value_to_json(float(dd_series.min())) if len(dd_series) else None
    max_recovery = (
        value_to_json(int(recovery.max())) if recovery is not None and len(recovery) else None
    )

    out: dict[str, Any] = {
        **proxy_warnings(_asset_symbols(spec.assets)),
        "max_drawdown": max_dd,
        "max_recovery_months": max_recovery,
        "drawdowns": series_to_json(dd_series),
    }
    if recovery is not None:
        out["recovery_period"] = series_to_json(recovery)
    return out


@translates_okama_errors
def get_portfolio_var_cvar(
    portfolio: PortfolioSpec,
    time_frame: int = 12,
    level: int = 1,
) -> dict[str, Any]:
    """Historical Value at Risk and Conditional VaR for the portfolio.

    Parameters
    ----------
    time_frame : int, default 12
        Rolling window in months over which losses are measured.
    level : int, default 1
        Confidence level in percent (1 = 1% tail). Must be in [0, 100].
    """
    if level < 0 or level > 100:
        raise OkamaMcpError(f"level must be in [0, 100], got {level}")
    if time_frame < 1:
        raise OkamaMcpError(f"time_frame must be >= 1 month, got {time_frame}")

    spec, pf = _get_portfolio(portfolio)
    var = pf.get_var_historic(time_frame=time_frame, level=level)
    cvar = pf.get_cvar_historic(time_frame=time_frame, level=level)
    return {
        **proxy_warnings(_asset_symbols(spec.assets)),
        "var": value_to_json(var),
        "cvar": value_to_json(cvar),
        "time_frame_months": time_frame,
        "level_percent": level,
    }


@translates_okama_errors
def get_portfolio_wealth_index(
    portfolio: PortfolioSpec,
    full: bool = False,
    include_assets: bool = False,
) -> dict[str, Any]:
    """Wealth-index time series for the portfolio (cumulative growth of 1000).

    okama returns a DataFrame: the portfolio column plus an accumulated-inflation
    column when the spec has ``inflation: true``.
    """
    spec, pf = _get_portfolio(portfolio)
    wi = pf.wealth_index_with_assets if include_assets else pf.wealth_index
    return {
        **proxy_warnings(_asset_symbols(spec.assets)),
        "currency": getattr(pf, "currency", None),
        "wealth_index": dataframe_to_json(wi, full=full),
    }


@translates_okama_errors
def get_rolling_cagr(
    portfolio: PortfolioSpec,
    window_months: int = 12,
    real: bool = False,
) -> dict[str, Any]:
    """Rolling CAGR time series for the portfolio.

    ``window_months`` is the rolling window size (≥ 12 recommended by okama);
    ``real=True`` computes inflation-adjusted (real) CAGR — requires the spec
    to have ``inflation: true``.
    """
    if window_months < 1:
        raise OkamaMcpError("window_months must be a positive number of months")
    spec, pf = _get_portfolio(portfolio)
    df = pf.get_rolling_cagr(window=window_months, real=real)
    return {
        **proxy_warnings(_asset_symbols(spec.assets)),
        "window_months": window_months,
        "real": real,
        "rolling_cagr": dataframe_to_json(df),
    }


@translates_okama_errors
def get_cagr_probability(
    portfolio: PortfolioSpec,
    years: int = 1,
    cagr_target: float = 0.0,
) -> dict[str, Any]:
    """Percentile rank of a CAGR target in the portfolio's historical distribution.

    Answers "what share of historical ``years``-long periods ended with CAGR
    below ``cagr_target``" — e.g. with ``cagr_target=0`` this is the historical
    probability (in percent) of losing money over ``years`` years.
    """
    if years < 1:
        raise OkamaMcpError("years must be a positive integer")
    spec, pf = _get_portfolio(portfolio)
    rank = float(pf.percentile_inverse_cagr(years=years, score=cagr_target))
    return {
        **proxy_warnings(_asset_symbols(spec.assets)),
        "years": years,
        "cagr_target": cagr_target,
        "percentile_rank": rank,
        "interpretation": (
            f"{rank:g}% of historical {years}-year periods had CAGR below "
            f"{cagr_target:.2%}"
        ),
    }


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


@translates_okama_errors
def get_rebalancing_events(portfolio: PortfolioSpec, full: bool = False) -> dict[str, Any]:
    """Return rebalance dates, triggers and counts by trigger over the entire backtest."""
    _, pf = _get_portfolio(portfolio)
    events = pf.rebalancing_events
    return {"count": len(events), "by_type": to_json(events.value_counts().to_dict()),
            "events": to_json(events, full=full)}


@translates_okama_errors
def get_portfolio_weights_history(portfolio: PortfolioSpec, full: bool = False) -> dict[str, Any]:
    """Monthly portfolio weights and maximum absolute drift from targets, in decimal units."""
    _, pf = _get_portfolio(portfolio)
    weights = pf.weights_ts
    targets = pd.Series(pf.weights, index=pf.symbols)
    return {"weights": dataframe_to_json(weights, full=full), "targets": to_json(targets.to_dict()),
            "max_abs_deviation": to_json(weights.sub(targets).abs().max().to_dict())}


@translates_okama_errors
def get_portfolio_dividends(portfolio: PortfolioSpec, full: bool = False) -> dict[str, Any]:
    """Monthly portfolio dividends in the base currency and trailing 12-month decimal yields."""
    spec, pf = _get_portfolio(portfolio)
    return {"ccy": spec.ccy, "dividends": to_json(pf.dividends, full=full),
            "dividend_yield": to_json(pf.dividend_yield, full=full)}


@translates_okama_errors
def get_historical_cagr_percentiles(
    portfolio: PortfolioSpec, years: int, percentiles: Percentiles | None = None,
) -> dict[str, Any]:
    """Historical rolling CAGR percentiles for horizons 1 through years. Defaults to 10, 50, 90."""
    if years < 1:
        raise OkamaMcpError("years must be positive")
    _, pf = _get_portfolio(portfolio)
    frame = pf.percentile_cagr(years=years, percentiles=percentiles or [10, 50, 90])
    return {"percentiles": dataframe_to_json(frame)}


def import_portfolio_csv(source: PortfolioCSVSpec) -> PortfolioSpec:
    """Convert inline anonymous symbol,weight CSV to a portfolio without opening files or looking up tickers."""
    assets: list[str] = []
    weights: list[float] = []
    seen: set[str] = set()
    try:
        if len(source.csv_text.encode("utf-8")) > 65536:
            raise ValueError
        rows = csv.reader(io.StringIO(source.csv_text.removeprefix("\ufeff"), newline=""), strict=True)
        if next(rows, None) != ["symbol", "weight"]:
            raise ValueError
        for ticker, fraction in rows:
            ticker = ticker.strip()
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)+", ticker):
                raise ValueError
            if "_" in fraction:
                raise ValueError
            weight = Decimal(fraction)
            if ticker.upper() in seen or not weight.is_finite() or not 0 <= weight <= 1:
                raise ValueError
            seen.add(ticker.upper())
            assets.append(ticker)
            weights.append(float(weight))
        portfolio = PortfolioSpec(assets=assets, weights=weights)
    except (csv.Error, ValueError, InvalidOperation):
        raise PublicInputError(
            "Supply up to 64 KiB of CSV with header symbol,weight and unique tickers "
            "such as GLD.US with non-negative fractional weights totaling 1."
        ) from None
    reject_macro_symbols(assets)
    return portfolio


def register(mcp: FastMCP) -> None:
    """Register Phase 4 portfolio tools with the FastMCP server."""
    mcp.tool(import_portfolio_csv, annotations={"readOnlyHint": True})
    mcp.tool(analyze_portfolio, annotations={"readOnlyHint": True})
    mcp.tool(get_portfolio_drawdowns, annotations={"readOnlyHint": True})
    mcp.tool(get_portfolio_var_cvar, annotations={"readOnlyHint": True})
    mcp.tool(get_portfolio_wealth_index, annotations={"readOnlyHint": True})
    mcp.tool(get_rolling_cagr, annotations={"readOnlyHint": True})
    mcp.tool(get_cagr_probability, annotations={"readOnlyHint": True})
    mcp.tool(get_rebalancing_events, annotations={"readOnlyHint": True})
    mcp.tool(get_portfolio_weights_history, annotations={"readOnlyHint": True})
    mcp.tool(get_portfolio_dividends, annotations={"readOnlyHint": True})
    mcp.tool(get_historical_cagr_percentiles, annotations={"readOnlyHint": True})
