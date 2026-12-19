"""Monte Carlo DCF forecast tool.

This is the centrepiece of the retirement-planning use case: given a portfolio,
a Monte Carlo configuration, and a cashflow strategy (withdrawals/contributions
schedule), simulate N future wealth paths and return digestible statistics —
percentile bands of wealth over time, terminal-wealth distribution, and
survival metrics.

By default we omit the full N_months × N_scenarios matrix. For a
typical 25-year × 500-scenario run that's 150_000 floats. We compress to the
percentiles the caller asked for (default 5/50/95) plus scalars.
"""

from __future__ import annotations

from typing import Any, Literal

import okama as ok
import pandas as pd
from fastmcp import FastMCP
from fastmcp.apps import AppConfig
from fastmcp.server.dependencies import get_context
from mcp.types import ElicitRequest, ElicitRequestFormParams, ElicitResult, InputRequiredResult
from mcp_types.version import MODERN_PROTOCOL_VERSIONS
from pydantic import ValidationError

from okama_mcp.errors import OkamaMcpError, PublicInputError, translates_okama_errors
from okama_mcp.schemas import (
    CashflowAdapter,
    CashflowSpec,
    PortfolioSpec,
    CutIfDrawdownCashflow,
    IndexationCashflow,
    MCSpec,
    ScenarioCount,
    SurvivalThreshold,
    PercentageCashflow,
    TimeSeriesCashflow,
    VanguardDynamicCashflow,
)
from okama_mcp.serialization import series_to_json, to_json, value_to_json
from okama_mcp.tools.portfolio import _get_portfolio

_WITHDRAWAL_GOALS = ("maintain_balance_pv", "maintain_balance_fv", "survival_period")


def _validate_mc(spec: MCSpec | dict[str, Any]) -> MCSpec:
    try:
        return MCSpec.model_validate(spec)
    except ValidationError as exc:
        raise OkamaMcpError(f"Invalid MC spec: {exc.errors()}") from exc


def _validate_cashflow(spec: CashflowSpec | dict[str, Any]) -> CashflowSpec:
    try:
        return CashflowAdapter.validate_python(spec)
    except ValidationError as exc:
        raise OkamaMcpError(f"Invalid cashflow spec: {exc.errors()}") from exc


def _build_cashflow_strategy(pf: Any, cashflow: Any) -> Any:
    """Construct the okama cashflow-strategy instance bound to ``pf``."""
    if isinstance(cashflow, IndexationCashflow):
        strat = ok.IndexationStrategy(pf)
        strat.initial_investment = cashflow.initial_investment
        strat.frequency = cashflow.frequency
        strat.amount = cashflow.amount
        strat.indexation = cashflow.indexation
        return strat

    if isinstance(cashflow, PercentageCashflow):
        strat = ok.PercentageStrategy(pf)
        strat.initial_investment = cashflow.initial_investment
        strat.frequency = cashflow.frequency
        strat.percentage = cashflow.percentage
        return strat

    if isinstance(cashflow, TimeSeriesCashflow):
        strat = ok.TimeSeriesStrategy(pf)
        strat.initial_investment = cashflow.initial_investment
        strat.time_series_dic = dict(cashflow.events)
        strat.time_series_discounted_values = cashflow.time_series_discounted_values
        return strat

    if isinstance(cashflow, VanguardDynamicCashflow):
        return ok.VanguardDynamicSpending(
            parent=pf,
            initial_investment=cashflow.initial_investment,
            percentage=cashflow.percentage,
            min_max_annual_withdrawals=(
                tuple(cashflow.min_max_annual_withdrawals)
                if cashflow.min_max_annual_withdrawals is not None
                else None
            ),
            adjust_min_max=cashflow.adjust_min_max,
            floor_ceiling=(
                tuple(cashflow.floor_ceiling)
                if cashflow.floor_ceiling is not None
                else None
            ),
            adjust_floor_ceiling=cashflow.adjust_floor_ceiling,
            indexation=cashflow.indexation,
        )

    if isinstance(cashflow, CutIfDrawdownCashflow):
        return ok.CutWithdrawalsIfDrawdown(
            parent=pf,
            frequency=cashflow.frequency,
            initial_investment=cashflow.initial_investment,
            amount=cashflow.amount,
            indexation=cashflow.indexation,
            crash_threshold_reduction=[tuple(pair) for pair in cashflow.crash_threshold_reduction],
        )

    raise OkamaMcpError(f"Unsupported cashflow type: {type(cashflow).__name__}")


def _percentile_bands(
    mc_wealth: pd.DataFrame, percentiles: list[int]
) -> dict[str, dict[str, Any]]:
    """For each percentile p in [0..100], compute its time series across scenarios."""
    bands: dict[str, dict[str, Any]] = {}
    for p in percentiles:
        series = mc_wealth.quantile(p / 100.0, axis=1)
        bands[str(p)] = series_to_json(series, full=True)
    return bands


def _terminal_stats(mc_wealth: pd.DataFrame) -> dict[str, Any]:
    final_row = mc_wealth.iloc[-1].dropna()
    if final_row.empty:
        return {"min": None, "max": None, "mean": None, "median": None, "count": 0}
    return {
        "count": int(final_row.size),
        "min": value_to_json(float(final_row.min())),
        "max": value_to_json(float(final_row.max())),
        "mean": value_to_json(float(final_row.mean())),
        "median": value_to_json(float(final_row.median())),
        "p5": value_to_json(float(final_row.quantile(0.05))),
        "p50": value_to_json(float(final_row.quantile(0.50))),
        "p95": value_to_json(float(final_row.quantile(0.95))),
    }


def _survival_stats(mc_wealth: pd.DataFrame, survival: pd.Series) -> dict[str, Any]:
    final_row = mc_wealth.iloc[-1]
    total = int(final_row.size)
    above_zero = int((final_row > 0).sum())
    above_zero_pct = round(100.0 * above_zero / total, 4) if total else None

    survival = pd.Series(survival).dropna()
    return {
        "scenarios_above_zero_pct": above_zero_pct,
        "min_survival_years": value_to_json(float(survival.min())) if len(survival) else None,
        "median_survival_years": value_to_json(float(survival.median())) if len(survival) else None,
        "max_survival_years": value_to_json(float(survival.max())) if len(survival) else None,
        "p5_survival_years": value_to_json(float(survival.quantile(0.05))) if len(survival) else None,
    }


def _mc_index_iso(mc_wealth: pd.DataFrame) -> list[str]:
    idx = mc_wealth.index
    if isinstance(idx, pd.PeriodIndex):
        return [ts.strftime("%Y-%m-%d") for ts in idx.to_timestamp(how="end").normalize()]
    if isinstance(idx, pd.DatetimeIndex):
        return [ts.strftime("%Y-%m-%d") for ts in idx]
    return [str(v) for v in idx]


def _apply_mc_parameters(pf: Any, mc_spec: MCSpec) -> None:
    """Push MCSpec onto the portfolio's DCF Monte Carlo config."""
    pf.dcf.set_mc_parameters(
        distribution=mc_spec.distribution,
        distribution_parameters=(
            tuple(mc_spec.distribution_parameters)
            if mc_spec.distribution_parameters is not None
            else None
        ),
        period=mc_spec.period_years,
        mc_number=mc_spec.scenarios,
        seed=mc_spec.random_seed,
    )


def _prepare_dcf(
    portfolio: PortfolioSpec,
    mc: MCSpec,
    cashflow: CashflowSpec,
    discount_rate: float | None = None,
) -> tuple[Any, MCSpec]:
    """Validate specs and return (Portfolio configured for MC + cashflow, MCSpec)."""
    mc_spec = _validate_mc(mc)
    cashflow_spec = _validate_cashflow(cashflow)
    _, pf = _get_portfolio(portfolio, use_cache=False)
    _apply_mc_parameters(pf, mc_spec)
    if discount_rate is not None:
        pf.dcf.discount_rate = discount_rate
    strategy = _build_cashflow_strategy(pf, cashflow_spec)
    pf.dcf.cashflow_parameters = strategy
    return pf, mc_spec


def _prepare_mc(portfolio: PortfolioSpec, mc: MCSpec) -> tuple[Any, MCSpec]:
    """Build the portfolio and configure MC parameters WITHOUT a cashflow.

    For distribution-diagnostics tools that only read ``pf.dcf.mc``.
    """
    mc_spec = _validate_mc(mc)
    _, pf = _get_portfolio(portfolio, use_cache=False)
    _apply_mc_parameters(pf, mc_spec)
    return pf, mc_spec


def _prepare_cashflow(
    portfolio: PortfolioSpec,
    cashflow: CashflowSpec,
    discount_rate: float | None = None,
) -> tuple[Any, Any]:
    """Build the portfolio + cashflow strategy WITHOUT MC parameters.

    For historical DCF tools (wealth index, cash flow, survival) that don't simulate.
    """
    cashflow_spec = _validate_cashflow(cashflow)
    _, pf = _get_portfolio(portfolio, use_cache=False)
    if discount_rate is not None:
        pf.dcf.discount_rate = discount_rate
    strategy = _build_cashflow_strategy(pf, cashflow_spec)
    pf.dcf.cashflow_parameters = strategy
    return pf, cashflow_spec


# ---------------------------------------------------------------------------
# Tools
# ---------------------------------------------------------------------------


@translates_okama_errors
def get_portfolio_irr(
    portfolio: PortfolioSpec,
    cashflow: CashflowSpec,
) -> dict[str, Any]:
    """Historical money-weighted return (IRR) of the portfolio with a cash-flow plan.

    Unlike CAGR (time-weighted), IRR reflects the investor's actual experience with
    the given contributions/withdrawals schedule. Returns null when the cash flow
    has no sign change (IRR undefined). Requires okama >= 2.2.0.

    Parameters
    ----------
    portfolio : dict
        :class:`PortfolioSpec` — assets + weights + dates + base currency.
    cashflow : dict
        :class:`CashflowSpec` — one of indexation / percentage / time_series /
        vanguard / cut_if_drawdown. The ``type`` field discriminates.

    Returns
    -------
    dict with ``irr`` (float or None) and ``cashflow_spec``.
    """
    pf, cashflow_spec = _prepare_cashflow(portfolio, cashflow)
    return {
        "cashflow_spec": cashflow_spec.model_dump(),
        "irr": value_to_json(float(pf.dcf.irr())),
    }


@translates_okama_errors
def monte_carlo_forecast(
    portfolio: PortfolioSpec,
    mc: MCSpec,
    cashflow: CashflowSpec,
    discounting: Literal["fv", "pv"] = "fv",
    discount_rate: float | None = None,
    scenario_count: ScenarioCount = 0,
    threshold: SurvivalThreshold = 0.0,
) -> dict[str, Any]:
    """Monte Carlo forecast for a portfolio with cash flows. Use this single-stage forecast for one cash-flow regime.

    Set discounting to pv for present values. threshold is a fraction of initial capital.
    scenario_count includes the first N wealth paths and IRRs. Set mc.random_seed for reproducibility.

    Parameters
    ----------
    portfolio : dict
        :class:`PortfolioSpec` — assets + weights + dates + base currency.
    mc : dict
        :class:`MCSpec` — distribution ('norm'/'lognorm'/'t'), ``period_years``,
        ``scenarios`` (≥1), reported percentiles, optional ``random_seed``.
    cashflow : dict
        :class:`CashflowSpec` — one of indexation / percentage / time_series /
        vanguard / cut_if_drawdown. The ``type`` field discriminates.

    Returns
    -------
    dict with ``wealth_paths`` (percentile bands over time), ``terminal_wealth``
    (distribution stats of final values), and ``survival`` (% of scenarios with
    positive terminal wealth, plus survival-period quantiles in years).
    """
    pf, mc_spec = _prepare_dcf(portfolio, mc, cashflow, discount_rate)
    mc_wealth = pf.dcf.monte_carlo_wealth(discounting=discounting, include_negative_values=True)
    survival = pf.dcf.monte_carlo_survival_period(threshold=threshold)
    irr_series = pf.dcf.monte_carlo_irr()
    result = {
        "discounting": discounting,
        "threshold": threshold,
        "portfolio_spec": portfolio,
        "mc_spec": mc_spec.model_dump(),
        "cashflow_spec": _validate_cashflow(cashflow).model_dump(),
        "wealth_paths": {
            "index": _mc_index_iso(mc_wealth),
            "percentiles": _percentile_bands(mc_wealth, mc_spec.percentiles),
            "n_scenarios": int(mc_wealth.shape[1]),
            "n_months": int(mc_wealth.shape[0]),
        },
        "terminal_wealth": _terminal_stats(mc_wealth),
        "survival": _survival_stats(mc_wealth, survival),
        "irr": {
            "percentiles": {
                str(p): value_to_json(float(irr_series.quantile(p / 100.0)))
                for p in sorted(mc_spec.percentiles)
            },
            "mean": value_to_json(float(irr_series.mean())),
        },
    }
    if scenario_count:
        result["scenarios"] = {
            "wealth": to_json(mc_wealth.iloc[:, :scenario_count]),
            "irr": to_json(irr_series.iloc[:scenario_count]),
        }
    return result


def _ask_withdrawal_goal(target_years: int) -> str | InputRequiredResult:
    """Ask for one non-sensitive choice on clients with form support."""
    guidance = "Supply goal: maintain_balance_pv, maintain_balance_fv or survival_period."
    try:
        ctx = get_context()
    except RuntimeError:
        raise PublicInputError(guidance) from None
    request = ctx.request_context
    if request is None or request.protocol_version not in MODERN_PROTOCOL_VERSIONS:
        raise PublicInputError(guidance)
    caps = ctx.session.client_capabilities
    elicitation = caps.elicitation if caps else None
    # An empty elicitation declaration implies form support in MCP 2026-07-28.
    if elicitation is None or (elicitation.form is None and elicitation.url is not None):
        raise PublicInputError(guidance)
    if ctx.input_responses is None:
        return InputRequiredResult(input_requests={
            "withdrawal_goal": ElicitRequest(params=ElicitRequestFormParams(
                message=(
                    "Choose the withdrawal goal: preserve purchasing power, preserve nominal capital "
                    f"or fund withdrawals for {target_years} years."
                ),
                requested_schema={
                    "type": "object",
                    "properties": {"goal": {"type": "string", "enum": list(_WITHDRAWAL_GOALS)}},
                    "required": ["goal"],
                },
            )),
        })
    response = ctx.input_responses.get("withdrawal_goal")
    if isinstance(response, ElicitResult) and response.action == "accept" and response.content:
        goal = response.content.get("goal")
        if isinstance(goal, str) and goal in _WITHDRAWAL_GOALS:
            return goal
    raise PublicInputError("Withdrawal calculation stopped. Supply an explicit goal to continue.")


@translates_okama_errors
def find_the_largest_withdrawals_size(
    portfolio: PortfolioSpec,
    mc: MCSpec,
    cashflow: CashflowSpec,
    goal: str | None = None,
    withdrawals_range: tuple[float, float] = (0.0, 1.0),
    target_survival_period: int = 25,
    percentile: int = 20,
    threshold: float = 0.0,
    tolerance_rel: float = 0.1,
    iter_max: int = 20,
    include_solutions: bool = False,
) -> dict[str, Any] | InputRequiredResult:
    """Largest sustainable withdrawal size for a Monte Carlo cash-flow plan.

    Omit ``goal`` to ask via a supported MCP form. Otherwise provide it explicitly.
    ``goal`` is one of: ``maintain_balance_pv`` (keep real purchasing power),
    ``maintain_balance_fv`` (keep nominal value), or ``survival_period`` (last at
    least ``target_survival_period`` years). The ``cashflow`` strategy provides
    the base withdrawal that gets scaled; ``percentile`` is the Monte Carlo
    confidence percentile evaluated (e.g. 20 = pessimistic). Returns the found
    withdrawal in absolute and relative terms plus the solver's relative error.
    """
    if goal is None:
        choice = _ask_withdrawal_goal(target_survival_period)
        if isinstance(choice, InputRequiredResult):
            return choice
        goal = choice
    if goal not in _WITHDRAWAL_GOALS:
        raise OkamaMcpError(f"goal must be one of {_WITHDRAWAL_GOALS}, got {goal!r}")
    pf, mc_spec = _prepare_dcf(portfolio, mc, cashflow)
    result = pf.dcf.find_the_largest_withdrawals_size(
        goal=goal,
        withdrawals_range=tuple(withdrawals_range),
        target_survival_period=target_survival_period,
        percentile=percentile,
        threshold=threshold,
        tolerance_rel=tolerance_rel,
        iter_max=iter_max,
    )
    solutions = getattr(result, "solutions", None)
    return {
        "goal": goal,
        "success": bool(getattr(result, "success", False)),
        "withdrawal_abs": value_to_json(float(result.withdrawal_abs)),
        "withdrawal_rel": value_to_json(float(result.withdrawal_rel)),
        "error_rel": value_to_json(float(result.error_rel)),
        **({"solutions": to_json(solutions)} if include_solutions else {}),
        "n_evaluations": int(len(solutions)) if solutions is not None else None,
        "mc_spec": mc_spec.model_dump(),
        "cashflow_spec": _validate_cashflow(cashflow).model_dump(),
    }


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


@translates_okama_errors
def get_monte_carlo_survival_distribution(
    portfolio: PortfolioSpec,
    mc: MCSpec,
    cashflow: CashflowSpec,
    threshold: SurvivalThreshold = 0.0,
    discount_rate: float | None = None,
    full: bool = False,
) -> dict[str, Any]:
    """Survival years per scenario and requested percentiles. Threshold is a fraction of initial capital."""
    pf, spec = _prepare_dcf(portfolio, mc, cashflow, discount_rate)
    years = pf.dcf.monte_carlo_survival_period(threshold=threshold)
    return {"threshold": threshold, "years": series_to_json(years, full=full),
            "percentiles": {str(p): value_to_json(years.quantile(p / 100)) for p in spec.percentiles}}


def register(mcp: FastMCP) -> None:
    """Register Phase 5 Monte Carlo tools with the FastMCP server."""
    mcp.tool(get_portfolio_irr, annotations={"readOnlyHint": True})
    mcp.tool(monte_carlo_forecast, app=AppConfig(resource_uri="ui://okama/charts.html"), annotations={"readOnlyHint": True})
    mcp.tool(find_the_largest_withdrawals_size, annotations={"readOnlyHint": True})
    mcp.tool(get_monte_carlo_survival_distribution, annotations={"readOnlyHint": True})
