"""Efficient Frontier tools: build_efficient_frontier, tangency, min-variance.

Three closely-related tools share one cached ``ok.EfficientFrontier`` per spec —
the optimiser is the expensive part, so once we've built the frontier we want
to read tangency and GMV portfolios off it without re-running n_points×SLSQP
optimisations.
"""

from __future__ import annotations

import math
import re
from typing import Any

import okama as ok
import pandas as pd
from fastmcp import FastMCP
from fastmcp.apps import AppConfig
from fastmcp.exceptions import ToolError
from okama.frontier.errors import FrontierSolverError, InsufficientFrontierHistoryError
from pydantic import ValidationError

from okama_mcp.cache import SpecCache, make_key
from okama_mcp.discovery import proxy_warnings
from okama_mcp.errors import OkamaMcpError, translates_okama_errors
from okama_mcp.schemas import FrontierSpec
from okama_mcp.serialization import dataframe_to_json, value_to_json
from okama_mcp.tools.portfolio import _asset_symbols, _resolve_assets


class PublicFrontierError(ToolError, OkamaMcpError):
    """Only expose authored grid diagnostics and validated numeric targets."""


def _frontier_points(ef: Any) -> Any:
    try:
        return ef.ef_points
    except InsufficientFrontierHistoryError as exc:
        raise PublicFrontierError(
            "Too few common monthly returns for the efficient frontier. "
            "Extend the date range or choose assets with more overlapping history."
        ) from exc
    except FrontierSolverError as exc:
        match = re.fullmatch(
            r"No solution found for target CAGR value: (-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?)\.",
            str(exc),
        )
        if match and math.isfinite(target := float(match[1])):
            raise PublicFrontierError(
                f"No solution found for automatically generated target CAGR value: {target}."
            ) from exc
        raise PublicFrontierError("The optimizer could not compute the efficient frontier.") from exc


_VALID_ROR_KINDS = ("cagr", "mean_return")
_MDP_METRIC_KEYS = ("Mean return", "CAGR", "Risk", "Diversification ratio")

_frontier_cache: SpecCache = SpecCache(max_size=32, ttl_seconds=3600.0)


def clear_cache() -> None:
    """Drop all cached frontier objects (used by tests)."""
    _frontier_cache.clear()


def _validate(spec: FrontierSpec | dict[str, Any]) -> FrontierSpec:
    try:
        return FrontierSpec.model_validate(spec)
    except ValidationError as exc:
        raise OkamaMcpError(f"Invalid frontier spec: {exc.errors()}") from exc


def _bounds_for_okama(bounds: list[list[float]] | None) -> tuple[tuple[float, float], ...] | None:
    if bounds is None:
        return None
    return tuple((float(b[0]), float(b[1])) for b in bounds)


def _build_frontier(spec: FrontierSpec) -> Any:
    common = {
        "assets": _resolve_assets(spec.assets),
        "ccy": spec.ccy,
        "first_date": spec.first_date,
        "last_date": spec.last_date,
        "bounds": _bounds_for_okama(spec.bounds),
        "inflation": spec.inflation,
        "full_frontier": spec.full_frontier,
        "n_points": spec.n_points,
    }
    if spec.model == "single":
        return ok.EfficientFrontierSingle(**common)
    return ok.EfficientFrontier(
        **common,
        rebalancing_strategy=ok.Rebalance(
            period=spec.rebalancing_strategy.period,
            abs_deviation=spec.rebalancing_strategy.abs_deviation,
            rel_deviation=spec.rebalancing_strategy.rel_deviation,
        ),
    )


def _get_frontier(spec_dict: FrontierSpec | dict[str, Any]) -> tuple[FrontierSpec, Any]:
    spec = _validate(spec_dict)
    key = make_key(spec.model_dump())
    ef = _frontier_cache.get_or_compute(key, lambda: _build_frontier(spec))
    return spec, ef


def _weights_dict(symbols: list[str], weights: Any) -> dict[str, float]:
    return {sym: value_to_json(float(w)) for sym, w in zip(symbols, weights, strict=False)}


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


@translates_okama_errors
def build_efficient_frontier(frontier: FrontierSpec) -> dict[str, Any]:
    """Build the single- or multi-period Efficient Frontier for a set of assets.

    Returns the EF point table with per-asset weights, annualised Risk
    (standard deviation), Mean return, and CAGR for each point.

    ``frontier`` is a :class:`FrontierSpec` dict: ``assets`` (≥2), ``ccy``,
    optional ``first_date``/``last_date``, optional ``bounds`` as
    ``[[min, max], ...]``, ``n_points`` (default 20), ``rebalancing_strategy``,
    ``inflation``.
    """
    spec, ef = _get_frontier(frontier)
    return {
        **proxy_warnings(_asset_symbols(spec.assets)),
        "spec": spec.model_dump(),
        "symbols": list(getattr(ef, "symbols", spec.assets)),
        "ccy": getattr(ef, "currency", spec.ccy),
        "first_date": value_to_json(getattr(ef, "first_date", None)),
        "last_date": value_to_json(getattr(ef, "last_date", None)),
        "ef_points": dataframe_to_json(_frontier_points(ef)),
    }


@translates_okama_errors
def get_tangency_portfolio(
    frontier: FrontierSpec,
    rf_return: float = 0.0,
    rate_of_return: str = "cagr",
) -> dict[str, Any]:
    """Tangency portfolio: max Sharpe ratio on the Efficient Frontier.

    Parameters
    ----------
    rf_return : float, default 0.0
        Annual risk-free rate for the Sharpe ratio, as a decimal (0.10 = 10%).
        For historical analysis, a bank deposit index in the same currency
        over the same period can serve as a proxy (e.g. OKID.INDX for RUB).
        Match rate_of_return: use the index CAGR for 'cagr' or its annualized
        arithmetic mean return for 'mean_return'. State the chosen rate, source
        and assumptions.
    rate_of_return : {'cagr', 'mean_return'}, default 'cagr'
        Definition of return used in the objective function. CAGR (geometric
        mean) is the more conservative choice; 'mean_return' uses arithmetic
        mean.
    """
    if rate_of_return not in _VALID_ROR_KINDS:
        raise OkamaMcpError(
            f"rate_of_return must be one of {_VALID_ROR_KINDS}, got {rate_of_return!r}"
        )

    spec, ef = _get_frontier(frontier)
    raw = ef.get_tangency_portfolio(rf_return=rf_return, rate_of_return=rate_of_return)
    symbols = list(getattr(ef, "symbols", spec.assets))
    risk = float(raw["Risk"])
    ror = float(raw["Rate_of_return"])
    sharpe = (ror - rf_return) / risk if risk else None
    return {
        **proxy_warnings(_asset_symbols(spec.assets)),
        "weights": _weights_dict(symbols, raw["Weights"]),
        "rate_of_return": value_to_json(ror),
        "risk": value_to_json(risk),
        "sharpe_ratio": value_to_json(sharpe),
        "rf_return": value_to_json(rf_return),
        "rate_of_return_kind": rate_of_return,
    }


@translates_okama_errors
def get_min_variance_portfolio(frontier: FrontierSpec) -> dict[str, Any]:
    """Global Minimum Variance (GMV) portfolio on the Efficient Frontier.

    Annualised values. Use this when you want to minimise risk regardless of
    expected return — the leftmost point of the frontier.
    """
    spec, ef = _get_frontier(frontier)
    symbols = list(getattr(ef, "symbols", spec.assets))
    if spec.model == "single":
        risk, ror = ef.gmv_annualized
        monthly_risk, monthly_return = ef.gmv_monthly
        return {"weights": _weights_dict(symbols, ef.gmv_monthly_weights),
                "risk": value_to_json(risk), "rate_of_return": value_to_json(ror),
                "monthly_risk": value_to_json(monthly_risk), "monthly_mean_return": value_to_json(monthly_return)}
    risk, ror = ef.gmv_annual_values
    return {
        **proxy_warnings(_asset_symbols(spec.assets)),
        "weights": _weights_dict(symbols, ef.gmv_annual_weights),
        "risk": value_to_json(float(risk)),
        "rate_of_return": value_to_json(float(ror)),
    }


@translates_okama_errors
def get_most_diversified_portfolio(
    frontier: FrontierSpec,
    target_return: float | None = None,
) -> dict[str, Any]:
    """Most Diversified Portfolio (MDP) on the Efficient Frontier.

    Maximises the diversification ratio (weighted average asset volatility over
    portfolio volatility). Optionally constrained to a target return (annual mean for single, CAGR for multi).
    Returns the asset weights plus the portfolio CAGR, Risk, and diversification
    ratio. ``frontier`` is a :class:`FrontierSpec` dict.
    """
    spec, ef = _get_frontier(frontier)
    raw = ef.get_most_diversified_portfolio(target_return=target_return)
    weights = {
        str(k): value_to_json(float(v))
        for k, v in raw.items()
        if k not in _MDP_METRIC_KEYS
    }
    return {
        **proxy_warnings(_asset_symbols(spec.assets)),
        "weights": weights,
        "cagr": value_to_json(float(raw["CAGR"])),
        "risk": value_to_json(float(raw["Risk"])),
        "diversification_ratio": value_to_json(float(raw["Diversification ratio"])),
        "target_return": value_to_json(target_return),
    }


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


@translates_okama_errors
def get_min_risk_for_return(frontier: FrontierSpec, target_return: float) -> dict[str, Any]:
    """Minimize annual risk at an annual target (decimal mean return for single, CAGR for multi)."""
    spec, ef = _get_frontier(frontier)
    point = ef.minimize_risk(target_return)
    return {"weights": {name: value_to_json(point[name]) for name in ef.symbols},
            "risk": value_to_json(point["Risk"]), "cagr": value_to_json(point["CAGR"]),
            "mean_return": value_to_json(point["Mean return"]),
            "target_kind": "mean_return" if spec.model == "single" else "cagr"}


@translates_okama_errors
def get_max_return_portfolio(frontier: FrontierSpec) -> dict[str, Any]:
    """Maximize CAGR (multi) or monthly mean return (single), subject to asset bounds."""
    spec, ef = _get_frontier(frontier)
    if spec.model == "single":
        point = ef.optimize_return(option="max")
        return {"weights": _weights_dict(ef.symbols, point["Weights"]),
                "monthly_mean_return": value_to_json(point["Mean_return_monthly"]),
                "monthly_risk": value_to_json(point["Risk_monthly"])}
    point = ef.global_max_return_portfolio
    return {"weights": _weights_dict(ef.symbols, point["Weights"]),
            "cagr": value_to_json(point["CAGR"]), "risk": value_to_json(point["Risk"])}


def _random_points(spec: FrontierSpec, ef: Any, n: int) -> pd.DataFrame:
    if n < 1:
        raise OkamaMcpError("n must be positive")
    if spec.model == "single":
        return ef.get_monte_carlo(n=n, kind="cagr")
    return ef.get_monte_carlo(n=n)


@translates_okama_errors
def get_random_portfolios(frontier: FrontierSpec, n: int = 100, full: bool = False) -> dict[str, Any]:
    """Sample n random portfolios with weights, risk and CAGR (approximate CAGR for single-period)."""
    spec, ef = _get_frontier(frontier)
    return {"points": dataframe_to_json(_random_points(spec, ef, n), full=full)}


@translates_okama_errors
def get_diversified_frontier(frontier: FrontierSpec) -> dict[str, Any]:
    """Return the most diversified portfolio at each frontier target, including diversification ratios."""
    _, ef = _get_frontier(frontier)
    return {"points": dataframe_to_json(ef.mdp_points)}


def register(mcp: FastMCP) -> None:
    """Register Phase 6 frontier tools with the FastMCP server."""
    mcp.tool(build_efficient_frontier, app=AppConfig(resource_uri="ui://okama/charts.html"), annotations={"readOnlyHint": True})
    mcp.tool(get_tangency_portfolio, annotations={"readOnlyHint": True})
    mcp.tool(get_min_variance_portfolio, annotations={"readOnlyHint": True})
    mcp.tool(get_most_diversified_portfolio, annotations={"readOnlyHint": True})
    mcp.tool(get_min_risk_for_return, annotations={"readOnlyHint": True})
    mcp.tool(get_max_return_portfolio, annotations={"readOnlyHint": True})
    mcp.tool(get_random_portfolios, annotations={"readOnlyHint": True})
    mcp.tool(get_diversified_frontier, annotations={"readOnlyHint": True})
