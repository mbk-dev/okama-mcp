"""Chart tools: render okama data as PNG images (MCP image content).

Each tool reuses the cached object builders of its data-returning sibling
(`portfolio._get_portfolio`, `frontier._get_frontier`, ...) and draws with
the thread-safe OO matplotlib helpers from `okama_mcp.rendering`.
"""

from __future__ import annotations

from itertools import combinations
from pathlib import Path
from typing import Any, Literal

import numpy as np
import okama as ok
import pandas as pd
import scipy.stats
from fastmcp import FastMCP
from matplotlib.ticker import PercentFormatter
from fastmcp.utilities.types import Image

from okama_mcp.schemas import BenchmarkMetric, CashflowSpec, FinPlanSpec, FrontierSpec, MCSpec, PortfolioSpec, RiskFreeReturn
from okama_mcp.errors import OkamaMcpError, translates_okama_errors
from okama_mcp.rendering import fig_to_png, make_figure
from okama_mcp.tools.asset_list import _benchmark_frame, _benchmark_list, _build_asset_list, _risk_free_rate
from okama_mcp.tools.frontier import _frontier_points, _get_frontier, _random_points
from okama_mcp.tools.macro import _resolve_plot_symbol
from okama_mcp.tools.finplan import _get_plan
from okama_mcp.tools.monte_carlo import _prepare_dcf, _prepare_mc
from okama_mcp.tools.portfolio import _get_portfolio

_TM_NON_WEIGHT_COLS = {"Risk", "Mean return", "CAGR", "Weights", "iterations", "init_guess"}


def _render(fig: Any, save_path: str | None) -> Image | list[Image | str]:
    """Return the chart as MCP image content; optionally also write it to disk.

    ``save_path`` exists for clients that don't render MCP images in their UI
    (e.g. terminal clients like Claude Code): the tool writes the PNG to the
    given path and reports it, so the user gets an openable file reference.
    """
    png = fig_to_png(fig)
    image = Image(data=png, format="png")
    if save_path is None:
        return image
    path = Path(save_path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)
    return [image, f"Chart saved to {path}"]


def _truncate_at_depletion(values: np.ndarray) -> np.ndarray:
    """Blank a percentile band after the month it first runs out of money.

    Once a band reaches zero it stays there for the rest of the plan, and a flat
    run along the axis tells the reader nothing — a depleted plan looks the same
    as one with no data. Keeping the first zero makes the line land on the axis
    and stop there, which is the fact worth showing.
    """
    out = values.astype(float).copy()
    (zeros,) = np.nonzero(out <= 0.0)
    if zeros.size:
        out[zeros[0] + 1 :] = np.nan
    return out


def _plot_index_values(index: pd.Index) -> pd.Index:
    """PeriodIndex can't be plotted directly — convert to timestamps."""
    return index.to_timestamp() if isinstance(index, pd.PeriodIndex) else index


def _join_symbols(obj: Any, spec: Any) -> str:
    """Comma-joined resolved symbols for chart titles (nesting-safe).

    Prefer the built object's ``.symbols`` (resolved, incl. nested-portfolio
    ``.PF`` labels); fall back to the spec's string tickers only.
    """
    syms = getattr(obj, "symbols", None)
    items = list(syms) if syms is not None else [a for a in spec.assets if isinstance(a, str)]
    return ", ".join(str(s) for s in items)


@translates_okama_errors
def plot_wealth_index(
    portfolio: PortfolioSpec, width: int = 1500, height: int = 900, save_path: str | None = None
) -> Image | list[Image | str]:
    """Line chart of the portfolio wealth index (growth of 1000 units).

    Includes the accumulated-inflation line when the spec has ``inflation: true``.
    ``width``/``height`` set the PNG size in pixels (300-4000) — use them when the
    user asks for a specific size or aspect ratio.
    ``save_path``: optional file path — also write the PNG there and report it
    (for clients that don't render MCP images inline, e.g. terminal clients).
    """
    spec, pf = _get_portfolio(portfolio)
    wi = pf.wealth_index
    fig, ax = make_figure(width, height)
    x = _plot_index_values(wi.index)
    for col in wi.columns:
        ax.plot(x, wi[col].astype(float).values, label=str(col))
    ax.set_title(f"Wealth index — {_join_symbols(pf, spec)} ({spec.ccy})")
    ax.set_ylabel(f"Wealth ({spec.ccy})")
    ax.legend()
    return _render(fig, save_path)


@translates_okama_errors
def plot_drawdowns(
    portfolio: PortfolioSpec, width: int = 1500, height: int = 900, save_path: str | None = None
) -> Image | list[Image | str]:
    """Drawdown chart for the portfolio (percentage decline from previous peak).

    ``width``/``height``: PNG size in pixels (300-4000) for custom sizes/aspect ratios.
    ``save_path``: optional file path — also write the PNG there and report it
    (for clients that don't render MCP images inline, e.g. terminal clients).
    """
    spec, pf = _get_portfolio(portfolio)
    dd = pf.drawdowns.astype(float)
    fig, ax = make_figure(width, height)
    x = _plot_index_values(dd.index)
    ax.plot(x, dd.values, color="tab:red")
    ax.fill_between(x, dd.values, 0.0, color="tab:red", alpha=0.25)
    ax.set_title(f"Drawdowns — {_join_symbols(pf, spec)} ({spec.ccy})")
    ax.set_ylabel("Drawdown")
    return _render(fig, save_path)


@translates_okama_errors
def plot_efficient_frontier(
    frontier: FrontierSpec, width: int = 1500, height: int = 900, save_path: str | None = None
) -> Image | list[Image | str]:
    """Efficient-frontier curve (Risk vs Mean return) with individual asset points.

    ``width``/``height``: PNG size in pixels (300-4000) for custom sizes/aspect ratios.
    ``save_path``: optional file path — also write the PNG there and report it
    (for clients that don't render MCP images inline, e.g. terminal clients).
    """
    spec, ef = _get_frontier(frontier)
    points = _frontier_points(ef)
    fig, ax = make_figure(width, height)
    ax.plot(
        points["Risk"].astype(float).values,
        points["Mean return"].astype(float).values,
        marker="o", markersize=3, label="Efficient frontier",
    )
    # Use the latest risk estimate and omit inflation from the asset labels.
    risks = ef.risk_annual.iloc[-1]
    returns = ef.mean_return
    for symbol in ef.symbols:
        if symbol in risks.index and symbol in returns.index:
            ax.scatter(float(risks[symbol]), float(returns[symbol]), zorder=3)
            ax.annotate(symbol, (float(risks[symbol]), float(returns[symbol])),
                        textcoords="offset points", xytext=(6, 4), fontsize=9)
    ax.set_title(f"Efficient frontier — {_join_symbols(ef, spec)} ({spec.ccy})")
    ax.set_xlabel("Risk (annualized std)")
    ax.set_ylabel("Mean return (annualized)")
    ax.legend()
    return _render(fig, save_path)


@translates_okama_errors
def plot_monte_carlo(
    portfolio: PortfolioSpec,
    mc: MCSpec,
    cashflow: CashflowSpec,
    width: int = 1500,
    height: int = 900,
    save_path: str | None = None,
    backtest: bool = False,
) -> Image | list[Image | str]:
    """Monte Carlo forecast fan. Set backtest=True to continue from the historical closing balance.

    ``width``/``height``: PNG size in pixels (300-4000) for custom sizes/aspect ratios.
    ``save_path``: optional file path — also write the PNG there and report it
    (for clients that don't render MCP images inline, e.g. terminal clients).
    """
    pf, mc_spec = _prepare_dcf(portfolio, mc, cashflow)
    fig, ax = make_figure(width, height)
    if backtest:
        history = pf.dcf.wealth_index(discounting="fv", include_negative_values=False)[pf.symbol]
        ax.plot(_plot_index_values(history.index), history, label="Backtest", color="black")
        balance = history.iloc[-1]
        if not np.isfinite(balance) or balance <= 0:
            raise OkamaMcpError("The backtest has no positive ending balance to forecast")
        # This request owns the strategy. Carry forward the balance and annual indexation.
        strategy = pf.dcf.cashflow_parameters
        strategy.initial_investment = float(balance)
        if strategy.NAME == "fixed_amount" and strategy.frequency != "none":
            # Count the opening month too (mbk-dev/okama#238).
            strategy.amount *= (1 + strategy.indexation) ** (len(pf.ror) / 12)
    mc_wealth = pf.dcf.monte_carlo_wealth(discounting="fv", include_negative_values=not backtest)

    x = _plot_index_values(mc_wealth.index)
    percentiles = sorted(mc_spec.percentiles)
    bands = {p: mc_wealth.quantile(p / 100.0, axis=1) for p in percentiles}
    for p, series in bands.items():
        ax.plot(x, series.values, label=f"p{p}")
    if len(percentiles) >= 2:
        ax.fill_between(x, bands[percentiles[0]].values, bands[percentiles[-1]].values,
                        alpha=0.15)
    ax.set_title(
        f"Monte Carlo forecast — {mc_spec.scenarios} scenarios, "
        f"{mc_spec.period_years}y ({mc_spec.distribution})"
    )
    ax.set_ylabel(f"Wealth ({getattr(pf, 'currency', '')})")
    ax.legend()
    return _render(fig, save_path)


@translates_okama_errors
def plot_assets(
    symbols: list[str],
    ccy: str,
    first_date: str | None = None,
    last_date: str | None = None,
    inflation: bool = False,
    portfolios: list[PortfolioSpec] | None = None,
    width: int = 1500,
    height: int = 900,
    save_path: str | None = None,
) -> Image | list[Image | str]:
    """Wealth-index comparison chart for individual assets (growth of 1000 each).

    ``width``/``height``: PNG size in pixels (300-4000) for custom sizes/aspect ratios.
    ``save_path``: optional file path — also write the PNG there and report it
    (for clients that don't render MCP images inline, e.g. terminal clients).
    """
    al = _build_asset_list(symbols, ccy, first_date, last_date, inflation, portfolios=portfolios)
    wi = al.wealth_indexes
    fig, ax = make_figure(width, height)
    x = _plot_index_values(wi.index)
    for col in wi.columns:
        ax.plot(x, wi[col].astype(float).values, label=str(col))
    ax.set_title(f"Wealth indexes — {', '.join(symbols)} ({ccy})")
    ax.set_ylabel(f"Wealth ({ccy})")
    ax.legend()
    return _render(fig, save_path)


@translates_okama_errors
def plot_irr_distribution(
    portfolio: PortfolioSpec,
    mc: MCSpec,
    cashflow: CashflowSpec,
    width: int = 1500,
    height: int = 900,
    save_path: str | None = None,
) -> Image | list[Image | str]:
    """Histogram of money-weighted IRR across Monte Carlo scenarios.

    Shows the distribution of the investor's annualized return for the given
    cash-flow plan, with markers at the requested percentiles. Requires
    okama >= 2.2.0. ``width``/``height``: PNG size in pixels (300-4000);
    ``save_path``: optionally also write the PNG to a file and report the path.
    """
    pf, mc_spec = _prepare_dcf(portfolio, mc, cashflow)
    irr = pf.dcf.monte_carlo_irr().astype(float)

    fig, ax = make_figure(width, height)
    ax.hist(irr.values, bins=28, color="tab:blue", alpha=0.8, edgecolor="white")
    ymax = ax.get_ylim()[1]
    for p in sorted(mc_spec.percentiles):
        q = float(irr.quantile(p / 100.0))
        ax.axvline(q, color="#1e293b", linestyle="-" if p == 50 else ":",
                   linewidth=1.5, ymax=0.82)
        ax.annotate(f"p{p}\n{q:.1%}", (q, ymax * 0.84), ha="center", va="bottom",
                    fontsize=10, color="#1e293b")
    ax.set_ylim(0, ymax * 1.02)
    ax.set_title(
        f"IRR distribution — {mc_spec.scenarios} scenarios, "
        f"{mc_spec.period_years}y ({mc_spec.distribution})"
    )
    ax.set_xlabel("Money-weighted return (IRR)")
    ax.set_ylabel("Scenarios")
    ax.xaxis.set_major_formatter(lambda x, _: f"{x:.0%}")
    return _render(fig, save_path)


@translates_okama_errors
def plot_transition_map(
    frontier: FrontierSpec,
    x_axe: str = "risk",
    width: int = 1500,
    height: int = 900,
    save_path: str | None = None,
) -> Image | list[Image | str]:
    """Transition map: asset weights along the Efficient Frontier.

    ``x_axe`` is 'risk' or 'cagr' (the x-axis quantity). Rendered with the
    thread-safe OO matplotlib API from ``ef.ef_points`` (okama's own
    ``plot_transition_map`` uses global pyplot and is not used here).
    ``width``/``height``: PNG size in pixels (300-4000); ``save_path``: optionally
    also write the PNG and report the path.
    """
    if x_axe.lower() not in ("risk", "cagr"):
        raise OkamaMcpError("x_axe must be 'risk' or 'cagr'")
    spec, ef = _get_frontier(frontier)
    points = _frontier_points(ef)
    x_col = "Risk" if x_axe.lower() == "risk" else "CAGR"
    fig, ax = make_figure(width, height)
    x = points[x_col].astype(float).values
    for col in points.columns:
        if col in _TM_NON_WEIGHT_COLS:
            continue
        ax.plot(x, points[col].astype(float).values, label=str(col))
    ax.set_xlim(float(points[x_col].min()), float(points[x_col].max()))
    ax.set_xlabel("Risk (volatility)" if x_col == "Risk" else "CAGR")
    ax.set_ylabel("Weights of assets")
    ax.set_title(f"Transition map — {_join_symbols(ef, spec)} ({spec.ccy})")
    ax.legend(loc="upper left")
    return _render(fig, save_path)


@translates_okama_errors
def plot_qq(
    portfolio: PortfolioSpec,
    mc: MCSpec,
    width: int = 1500,
    height: int = 900,
    save_path: str | None = None,
) -> Image | list[Image | str]:
    """Q-Q plot of historical returns against the fitted MC distribution.

    The reference distribution is set by ``mc.distribution`` ('norm'/'lognorm'/'t')
    with parameters fitted from history (or overridden via ``distribution_parameters``).
    ``save_path``: also write the PNG there (for clients without inline images).
    """
    pf, mc_spec = _prepare_mc(portfolio, mc)
    ror = pf.dcf.mc.ror.astype(float)
    # Full fitted parameters (shape + loc + scale) so the plot honors any custom
    # distribution_parameters loc/scale, consistent with plot_hist_fit. The tuple
    # shape matches each distribution: norm=(mu, sigma); lognorm=(shape, loc, scale);
    # t=(df, loc, scale) — exactly what scipy's probplot sparams expects.
    params = pf.dcf.mc.get_parameters_for_distribution()
    fig, ax = make_figure(width, height)
    scipy.stats.probplot(ror.values, dist=mc_spec.distribution, sparams=tuple(params), plot=ax)
    ax.set_title(f"Q-Q plot vs {mc_spec.distribution} — {getattr(pf, 'symbol', 'portfolio')}")
    return _render(fig, save_path)


@translates_okama_errors
def plot_hist_fit(
    portfolio: PortfolioSpec,
    mc: MCSpec,
    bins: int | None = None,
    width: int = 1500,
    height: int = 900,
    save_path: str | None = None,
) -> Image | list[Image | str]:
    """Histogram of historical returns with the fitted distribution PDF overlaid.

    The fitted curve is the ``mc.distribution`` density using parameters from
    history (or ``distribution_parameters``). ``bins``: histogram bin count.
    ``save_path``: also write the PNG there (for clients without inline images).
    """
    pf, mc_spec = _prepare_mc(portfolio, mc)
    ror = pf.dcf.mc.ror.astype(float)
    params = pf.dcf.mc.get_parameters_for_distribution()
    fig, ax = make_figure(width, height)
    ax.hist(ror.values, bins=bins if bins is not None else "auto", density=True, alpha=0.5,
            label="historical returns")
    x = np.linspace(float(ror.min()), float(ror.max()), 200)
    if mc_spec.distribution == "norm":
        pdf = scipy.stats.norm.pdf(x, loc=params[0], scale=params[1])
    elif mc_spec.distribution == "lognorm":
        pdf = scipy.stats.lognorm.pdf(x, params[0], loc=params[1], scale=params[2])
    else:  # t
        pdf = scipy.stats.t.pdf(x, df=params[0], loc=params[1], scale=params[2])
    ax.plot(x, pdf, color="tab:red", label=f"{mc_spec.distribution} fit")
    ax.set_title(f"Return distribution fit ({mc_spec.distribution}) — {getattr(pf, 'symbol', 'portfolio')}")
    ax.set_xlabel("Monthly return")
    ax.legend()
    return _render(fig, save_path)


@translates_okama_errors
def plot_macro(
    symbols: list[str],
    first_date: str | None = None,
    last_date: str | None = None,
    frequency: str = "monthly",
    title: str | None = None,
    width: int = 1500,
    height: int = 900,
    save_path: str | None = None,
) -> Image | list[Image | str]:
    """Line chart of one or more macro series (inflation, rate, CAPE10).

    Each symbol routes by its namespace suffix: ``.INFL`` (inflation), ``.RATE``
    (central-bank / money-market rate), ``.RATIO`` (indicator, e.g.
    ``USA_CAPE10.RATIO``). A bare code is treated as a CAPE10 country code
    (``USA`` -> ``USA_CAPE10.RATIO``). Overlay several symbols on one axis
    (e.g. ``["USA_CAPE10.RATIO", "EUR_CAPE10.RATIO"]``). ``frequency='daily'``
    is valid only for ``.RATE`` symbols. ``width``/``height``: PNG size in pixels
    (300-4000); ``save_path``: optionally also write the PNG and report the path.
    """
    if not symbols:
        raise OkamaMcpError("symbols must be a non-empty list of macro tickers")
    if frequency not in ("monthly", "daily"):
        raise OkamaMcpError("frequency must be 'monthly' or 'daily'")

    classes = {"INFL": ok.Inflation, "RATE": ok.Rate, "RATIO": ok.Indicator}
    fig, ax = make_figure(width, height)
    resolved: list[str] = []
    for raw in symbols:
        symbol, namespace = _resolve_plot_symbol(raw)
        if frequency == "daily" and namespace != "RATE":
            raise OkamaMcpError(
                f"frequency='daily' is only available for .RATE symbols, not {symbol!r}"
            )
        obj = classes[namespace](symbol=symbol, first_date=first_date, last_date=last_date)
        series = obj.values_daily if frequency == "daily" else obj.values_monthly
        x = _plot_index_values(series.index)
        ax.plot(x, series.astype(float).values, label=symbol)
        resolved.append(symbol)
    ax.set_title(title or ", ".join(resolved))
    ax.set_ylabel("Value")
    ax.legend()
    return _render(fig, save_path)

@translates_okama_errors
def plot_finplan_forecast(
    plan: FinPlanSpec,
    width: int = 1500,
    height: int = 900,
    save_path: str | None = None,
) -> Image | list[Image | str]:
    """Financial-plan forecast fan: percentile bands of wealth with stage boundaries.

    Each dashed vertical line is a stage transition — where the portfolio and
    the cash-flow regime change — and the labels along the top name the stages.
    Without them a multi-stage chart gives no hint of where the plan changes
    gear, which is the whole point of a plan.

    ``width``/``height``: PNG size in pixels (300-4000) for custom sizes/aspect ratios.
    ``save_path``: optional file path — also write the PNG there and report it
    (for clients that don't render MCP images inline, e.g. terminal clients).
    """
    spec, plan_obj = _get_plan(plan)
    wealth = plan_obj.monte_carlo_wealth(discounting="fv", include_negative_values=False)

    fig, ax = make_figure(width, height)
    x = _plot_index_values(wealth.index)
    percentiles = sorted(spec.percentiles)
    bands = {p: _truncate_at_depletion(wealth.quantile(p / 100.0, axis=1).values) for p in percentiles}
    for p, values in bands.items():
        ax.plot(x, values, label=f"p{p}")
    if len(percentiles) >= 2:
        # A depleted lower band is a floor of zero, not a hole: keep filling
        # against it, and stop the fill where the upper band itself runs out.
        lower = np.nan_to_num(bands[percentiles[0]], nan=0.0)
        upper = bands[percentiles[-1]]
        ax.fill_between(x, lower, np.nan_to_num(upper, nan=0.0), where=~np.isnan(upper), alpha=0.15)

    # Stage boundaries and labels. monte_carlo_wealth prepends the opening
    # balance one month before t0, so the month at index `month_offset + 1` is
    # the first month of the next stage.
    month_offset = 0
    top = ax.get_ylim()[1]
    for number, stage in enumerate(plan_obj.stages, start=1):
        stage_start = month_offset
        month_offset += stage.period_months
        if number < len(plan_obj.stages):
            ax.axvline(x[month_offset + 1], color="grey", linestyle="--", linewidth=1)
        ax.text(
            x[(stage_start + month_offset) // 2],
            top,
            stage.name or f"stage {number}",
            ha="center",
            va="top",
        )

    ax.set_title(f"{spec.name} — {spec.scenarios} scenarios, {len(spec.stages)} stages")
    # FinPlan itself carries no currency: it enforces that every stage portfolio
    # shares one, so the first stage's portfolio is the authority.
    ax.set_ylabel(f"Wealth ({plan_obj.stages[0].portfolio.currency})")
    ax.legend()
    return _render(fig, save_path)



def _plot_active(
    frame: pd.DataFrame,
    benchmark: str,
    rolling_window: int | None,
    metric: str,
    width: int,
    height: int,
    save_path: str | None,
) -> Image | list[Image | str]:
    if frame.dropna(how="all").empty:
        raise OkamaMcpError("No valid estimates to plot for this period and window")
    fig, ax = make_figure(width, height)
    dates = frame.index.to_timestamp(how="end").normalize()
    ax.axhline(0, color="grey", linewidth=0.9)
    for name, values in frame.items():
        ax.plot(dates, values, label=str(name), marker=".", markersize=3)
    if metric == "alpha" or metric.startswith("tracking_"):
        ax.yaxis.set_major_formatter(PercentFormatter(1))
    metric = "Jensen's alpha" if metric == "alpha" else metric.replace("_", " ").capitalize()
    window = f"{rolling_window}-month rolling" if rolling_window else "expanding"
    ax.set(title=f"{metric} vs {benchmark} ({window})", ylabel=metric, xlabel="Window end")
    ax.legend()
    fig.tight_layout()
    return _render(fig, save_path)


@translates_okama_errors
def plot_index_alpha(
    benchmark: str,
    symbols: list[str],
    ccy: str = "USD",
    first_date: str | None = None,
    last_date: str | None = None,
    portfolios: list[PortfolioSpec] | None = None,
    rolling_window: int | None = None,
    rf_return: RiskFreeReturn = 0.0,
    width: int = 1500,
    height: int = 900,
    save_path: str | None = None,
) -> Image | list[Image | str]:
    """Plot annualized Jensen's alpha against the benchmark.

    Use an expanding window by default or rolling_window >= 12 months.
    rf_return is an effective annual rate (0.04 for 4%) or a YYYY-MM mapping
    of monthly decimal returns in ccy. Missing months are never zero-filled.
    Optionally save the PNG to save_path.
    """
    rate = _risk_free_rate(rf_return)
    al = _benchmark_list(benchmark, symbols, ccy, first_date, last_date, portfolios, rolling_window)
    frame = al.index_alpha(rolling_window=rolling_window, rf_return=rate)
    return _plot_active(frame, benchmark, rolling_window, "alpha", width, height, save_path)


@translates_okama_errors
def plot_information_ratio(
    benchmark: str,
    symbols: list[str],
    ccy: str = "USD",
    first_date: str | None = None,
    last_date: str | None = None,
    portfolios: list[PortfolioSpec] | None = None,
    rolling_window: int | None = None,
    width: int = 1500,
    height: int = 900,
    save_path: str | None = None,
) -> Image | list[Image | str]:
    """Plot annualized information ratios against the benchmark.

    Use an expanding window by default or rolling_window >= 12 months.
    Optionally save the PNG to save_path.
    """
    al = _benchmark_list(benchmark, symbols, ccy, first_date, last_date, portfolios, rolling_window)
    frame = al.index_information_ratio(rolling_window=rolling_window)
    return _plot_active(frame, benchmark, rolling_window, "information_ratio", width, height, save_path)


@translates_okama_errors
def plot_portfolio_weights(
    portfolio: PortfolioSpec,
    width: int = 1500,
    height: int = 900,
    save_path: str | None = None,
) -> Image | list[Image | str]:
    """Plot monthly portfolio weights with vertical lines on rebalancing dates."""
    _, pf = _get_portfolio(portfolio)
    weights = pf.weights_ts
    fig, ax = make_figure(width, height)
    for date in _plot_index_values(pf.rebalancing_events.index):
        ax.axvline(date, linewidth=0.6, color="grey", alpha=0.35)
    for name, values in weights.items():
        ax.plot(_plot_index_values(weights.index), values, label=str(name))
    ax.yaxis.set_major_formatter(PercentFormatter(1))
    ax.set(title="Portfolio weights and rebalancing dates", ylabel="Weight")
    ax.legend()
    fig.tight_layout()
    return _render(fig, save_path)


@translates_okama_errors
def plot_benchmark_history(
    benchmark: str,
    symbols: list[str],
    metric: BenchmarkMetric = "beta",
    rolling_window: int | None = None,
    ccy: str = "USD",
    first_date: str | None = None,
    last_date: str | None = None,
    portfolios: list[PortfolioSpec] | None = None,
    width: int = 1500,
    height: int = 900,
    save_path: str | None = None,
) -> Image | list[Image | str]:
    """Plot a benchmark metric over time, expanding or rolling (at least 12 months)."""
    al = _benchmark_list(benchmark, symbols, ccy, first_date, last_date, portfolios, rolling_window)
    frame = _benchmark_frame(al, metric, rolling_window)
    return _plot_active(frame, benchmark, rolling_window, metric, width, height, save_path)


@translates_okama_errors
def plot_risk_return(
    symbols: list[str],
    kind: Literal["cagr", "mean"] = "cagr",
    ccy: str = "USD",
    first_date: str | None = None,
    last_date: str | None = None,
    portfolios: list[PortfolioSpec] | None = None,
    width: int = 1500,
    height: int = 900,
    save_path: str | None = None,
) -> Image | list[Image | str]:
    """Scatter annualized risk against CAGR or annual mean return for assets and portfolios."""
    al = _build_asset_list(symbols, ccy, first_date, last_date, inflation=False, portfolios=portfolios)
    risks = al.risk_annual.iloc[-1]
    returns = al.get_cagr().iloc[-1] if kind == "cagr" else al.mean_return
    fig, ax = make_figure(width, height)
    for symbol in al.symbols:
        point = risks[symbol], returns[symbol]
        ax.scatter(*point)
        ax.annotate(symbol, point, xytext=(4, 4), textcoords="offset points")
    ax.set(xlabel="Annualized risk", ylabel="CAGR" if kind == "cagr" else "Annual mean return",
           title=f"Risk and return ({ccy})")
    ax.xaxis.set_major_formatter(PercentFormatter(1))
    ax.yaxis.set_major_formatter(PercentFormatter(1))
    fig.tight_layout()
    return _render(fig, save_path)


def _frontier_chart(width: int, height: int, title: str, ylabel: str = "CAGR") -> tuple[Any, Any]:
    fig, ax = make_figure(width, height)
    ax.set(title=title, xlabel="Annualized risk", ylabel=ylabel)
    ax.xaxis.set_major_formatter(PercentFormatter(1))
    ax.yaxis.set_major_formatter(PercentFormatter(1))
    return fig, ax


@translates_okama_errors
def plot_random_portfolios(
    frontier: FrontierSpec, n: int = 1000, width: int = 1500, height: int = 900, save_path: str | None = None,
) -> Image | list[Image | str]:
    """Scatter random portfolios against the efficient frontier. Single-period sample CAGR is approximate."""
    spec, ef = _get_frontier(frontier)
    points = _random_points(spec, ef, n)
    curve = ef.ef_points
    fig, ax = _frontier_chart(width, height, f"Random portfolios ({spec.ccy})")
    ax.scatter(points["Risk"], points["CAGR"], s=10, alpha=0.4, label=f"{n} portfolios")
    ax.plot(curve["Risk"], curve["CAGR"], color="tab:orange", label="Efficient frontier")
    ax.legend()
    return _render(fig, save_path)


@translates_okama_errors
def plot_pair_frontiers(
    frontier: FrontierSpec, width: int = 1500, height: int = 900, save_path: str | None = None,
) -> Image | list[Image | str]:
    """Compare pairwise frontiers over the common history using the selected model and pair bounds."""
    spec, ef = _get_frontier(frontier)
    y = "CAGR" if spec.model == "multi" else "Mean return"
    fig, ax = _frontier_chart(width, height, f"Pairwise efficient frontiers ({spec.ccy})", y)
    skipped = 0
    for i, j in combinations(range(len(spec.assets)), 2):
        bounds = [spec.bounds[i], spec.bounds[j]] if spec.bounds else None
        if bounds and not bounds[0][0] + bounds[1][0] <= 1 <= bounds[0][1] + bounds[1][1]:
            skipped += 1
            continue
        pair = spec.model_copy(update={
            "assets": [spec.assets[i], spec.assets[j]],
            "bounds": bounds,
            "first_date": ef.first_date.strftime("%Y-%m"), "last_date": ef.last_date.strftime("%Y-%m"),
        })
        _, pair_ef = _get_frontier(pair)
        points = pair_ef.ef_points
        ax.plot(points["Risk"], points[y], label=f"{ef.symbols[i]} / {ef.symbols[j]}")
    if not ax.lines:
        raise OkamaMcpError("No feasible asset pairs under the specified weight bounds")
    if skipped:
        ax.set_title(f"{ax.get_title()} · {skipped} infeasible pairs omitted")
    ax.legend()
    return _render(fig, save_path)


@translates_okama_errors
def plot_capital_market_line(
    frontier: FrontierSpec, rf_return: float = 0.0, width: int = 1500, height: int = 900, save_path: str | None = None,
) -> Image | list[Image | str]:
    """Plot the capital market line using annual mean return for single-period or CAGR for multi-period."""
    spec, ef = _get_frontier(frontier)
    curve = ef.ef_points
    single = spec.model == "single"
    y = "Mean return" if single else "CAGR"
    tangency = ef.get_tangency_portfolio(rf_return=rf_return, rate_of_return="mean_return" if single else "cagr")
    fig, ax = _frontier_chart(width, height, f"Capital market line ({spec.ccy})", y)
    ax.plot(curve["Risk"], curve[y], label="Efficient frontier")
    ax.plot([0, tangency["Risk"]], [rf_return, tangency["Rate_of_return"]], "o--", label="Capital market line")
    ax.legend()
    return _render(fig, save_path)


def register(mcp: FastMCP) -> None:
    """Register chart tools with the FastMCP server."""
    mcp.tool(plot_wealth_index, annotations={"readOnlyHint": False})
    mcp.tool(plot_drawdowns, annotations={"readOnlyHint": False})
    mcp.tool(plot_efficient_frontier, annotations={"readOnlyHint": False})
    mcp.tool(plot_transition_map, annotations={"readOnlyHint": False})
    mcp.tool(plot_monte_carlo, annotations={"readOnlyHint": False})
    mcp.tool(plot_assets, annotations={"readOnlyHint": False})
    mcp.tool(plot_index_alpha, annotations={"readOnlyHint": False})
    mcp.tool(plot_information_ratio, annotations={"readOnlyHint": False})
    mcp.tool(plot_irr_distribution, annotations={"readOnlyHint": False})
    mcp.tool(plot_qq, annotations={"readOnlyHint": False})
    mcp.tool(plot_hist_fit, annotations={"readOnlyHint": False})
    mcp.tool(plot_macro, annotations={"readOnlyHint": False})
    mcp.tool(plot_finplan_forecast, annotations={"readOnlyHint": False})
    mcp.tool(plot_portfolio_weights, annotations={"readOnlyHint": False})
    mcp.tool(plot_benchmark_history, annotations={"readOnlyHint": False})
    mcp.tool(plot_risk_return, annotations={"readOnlyHint": False})
    mcp.tool(plot_random_portfolios, annotations={"readOnlyHint": False})
    mcp.tool(plot_pair_frontiers, annotations={"readOnlyHint": False})
    mcp.tool(plot_capital_market_line, annotations={"readOnlyHint": False})
