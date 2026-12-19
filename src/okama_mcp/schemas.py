"""Pydantic v2 input contracts for okama-mcp tools.

Every MCP tool that does non-trivial work accepts a typed spec object instead of
a sprawl of parameters. That gives the LLM a single, well-described shape to
fill in and gives us one place to validate (weights sum to 1, percentiles in
range, cashflow types discriminated, etc.) before we ever touch okama.

The discriminated union ``CashflowSpec`` mirrors the five strategy classes in
``okama.portfolios.cashflow_strategies``: IndexationStrategy, PercentageStrategy,
TimeSeriesStrategy, VanguardDynamicSpending, CutWithdrawalsIfDrawdown.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal, Union

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    model_validator,
)


def get_planner_request_model() -> type[BaseModel] | None:
    """Load the companion's complete schema when its optional package is installed."""
    try:
        from okama_planner import ForecastRequest
    except ModuleNotFoundError as exc:
        if exc.name != "okama_planner":
            raise
        return None
    return ForecastRequest

# ---------------------------------------------------------------------------
# Common literals
# ---------------------------------------------------------------------------

RebalancingPeriod = Literal["month", "quarter", "half-year", "year", "none"]
CashflowFrequency = Literal["month", "quarter", "half-year", "year"]
Distribution = Literal["norm", "lognorm", "t"]
_DIST_PARAM_LENGTHS: dict[str, int] = {"norm": 2, "lognorm": 3, "t": 3}


# ---------------------------------------------------------------------------
# Portfolio
# ---------------------------------------------------------------------------


class RebalanceSpec(BaseModel):
    """Rebalancing strategy, mirrors ``okama.Rebalance``.

    Rebalancing happens at predetermined ``period`` intervals; optionally only
    when an asset weight drifts beyond ``abs_deviation`` / ``rel_deviation``
    thresholds (okama ignores a threshold set to None).
    """

    model_config = ConfigDict(extra="forbid")

    period: RebalancingPeriod = Field(
        default="year",
        description="Rebalancing frequency; 'none' means no calendar events, but deviation thresholds still apply",
    )
    abs_deviation: float | None = Field(
        default=None,
        gt=0,
        le=1,
        description="Max allowed |actual_weight - target_weight| before rebalancing; None to ignore",
    )
    rel_deviation: float | None = Field(
        default=None,
        gt=0,
        description="Max allowed |actual_weight / target_weight - 1| before rebalancing; None to ignore",
    )


class PortfolioCSVSpec(BaseModel):
    """Anonymous portfolio rows supplied inline by the caller."""

    model_config = ConfigDict(extra="forbid")
    csv_text: str = Field(description="UTF-8 CSV up to 64 KiB with symbol,weight header and fractional weights.")


class PortfolioSpec(BaseModel):
    """Specification of an investment portfolio passed to okama.Portfolio."""

    model_config = ConfigDict(extra="forbid")

    assets: list[Union[str, "PortfolioSpec"]] = Field(  # noqa: UP007, UP037 — self-reference
        min_length=1,
        description=(
            "Assets: each entry is a ticker string (e.g. 'GLD.US') OR a nested "
            "portfolio object (same shape as this spec) used as a single component."
        ),
    )
    weights: list[float] | None = Field(
        default=None,
        description="Asset weights, must sum to 1.0. If omitted, okama uses equal weights.",
    )
    ccy: str = Field(default="USD", description="Base currency for portfolio metrics")
    first_date: str | None = Field(default=None, description="ISO YYYY-MM start date (inclusive)")
    last_date: str | None = Field(default=None, description="ISO YYYY-MM end date (inclusive)")
    rebalancing_strategy: RebalanceSpec = Field(
        default_factory=RebalanceSpec,
        description="Rebalancing strategy (period and optional deviation thresholds)",
    )
    inflation: bool = Field(default=True, description="Include inflation series (limits date range by ~1 month)")
    symbol: str | None = Field(default=None, description="Optional portfolio label, e.g. 'gold_re.PF'")

    @model_validator(mode="after")
    def _validate_weights(self) -> PortfolioSpec:
        if self.weights is None:
            return self
        if len(self.weights) != len(self.assets):
            raise ValueError("weights must have the same length as assets")
        if any(w < 0 for w in self.weights):
            raise ValueError("weights must be non-negative")
        total = sum(self.weights)
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"weights must sum to 1.0 (got {total})")
        return self


PortfolioSpec.model_rebuild()


# ---------------------------------------------------------------------------
# Monte Carlo
# ---------------------------------------------------------------------------


class MCSpec(BaseModel):
    """Monte Carlo simulation parameters."""

    model_config = ConfigDict(extra="forbid")

    distribution: Distribution = "norm"
    period_years: int = Field(default=25, ge=1, le=200, description="Forecast horizon in years")
    scenarios: int = Field(default=500, ge=1, description="Number of Monte Carlo paths")
    percentiles: list[int] = Field(
        default_factory=lambda: [5, 50, 95],
        description="Percentiles (0..100) reported for the wealth distribution",
    )
    random_seed: int | None = Field(default=None, description="Optional seed for reproducibility")
    distribution_parameters: list[float | None] | None = Field(
        default=None,
        description=(
            "Optional explicit distribution parameters; any None element is fitted "
            "from history via MLE. Lengths by distribution: norm=[mu, sigma]; "
            "lognorm=[shape, loc, scale]; t=[df, loc, scale]."
        ),
    )

    @model_validator(mode="after")
    def _validate_percentiles(self) -> MCSpec:
        if not self.percentiles:
            raise ValueError("percentiles must be non-empty")
        for p in self.percentiles:
            if p < 0 or p > 100:
                raise ValueError(f"percentile {p} must be in [0, 100]")
        return self

    @model_validator(mode="after")
    def _validate_distribution_parameters(self) -> MCSpec:
        if self.distribution_parameters is not None:
            expected = _DIST_PARAM_LENGTHS[self.distribution]
            if len(self.distribution_parameters) != expected:
                raise ValueError(
                    f"distribution_parameters for '{self.distribution}' must have "
                    f"{expected} elements, got {len(self.distribution_parameters)}"
                )
        return self


# ---------------------------------------------------------------------------
# Cash-flow strategies (discriminated union)
# ---------------------------------------------------------------------------


class _CashflowBase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    initial_investment: float = Field(gt=0, description="Initial capital (must be positive)")


class IndexationCashflow(_CashflowBase):
    """okama.IndexationStrategy — fixed amount per period, indexed."""

    type: Literal["indexation"] = "indexation"
    frequency: CashflowFrequency
    amount: float = Field(description="Withdrawal (negative) or contribution (positive) per period")
    indexation: Literal["inflation"] | float = Field(
        default="inflation",
        description="'inflation' to track inflation series, or a fixed annual rate (e.g. 0.03)",
    )


class PercentageCashflow(_CashflowBase):
    """okama.PercentageStrategy — withdraw/contribute % of portfolio per period."""

    type: Literal["percentage"] = "percentage"
    frequency: CashflowFrequency
    percentage: float = Field(
        ge=-1.0,
        le=1.0,
        description="Fraction of portfolio per period: negative withdraws, positive contributes",
    )


class TimeSeriesCashflow(_CashflowBase):
    """okama.TimeSeriesStrategy — user-supplied dated cash flows."""

    type: Literal["time_series"] = "time_series"
    events: dict[str, float] = Field(
        description="Mapping of 'YYYY-MM' to signed cash flow amount",
    )
    time_series_discounted_values: bool = Field(
        default=False,
        description="If true, event values are interpreted as present values (PV) instead of nominal.",
    )


class VanguardDynamicCashflow(_CashflowBase):
    """okama.VanguardDynamicSpending — % withdrawal with year-on-year guard rails."""

    type: Literal["vanguard"] = "vanguard"
    percentage: float = Field(le=0.0, ge=-1.0, description="Annual withdrawal % (must be negative or zero)")
    min_max_annual_withdrawals: tuple[float, float] | None = None
    adjust_min_max: bool = True
    floor_ceiling: tuple[float, float] | list[float] | None = Field(
        default=None,
        description="(floor, ceiling) year-on-year change limits, e.g. (-0.025, 0.05)",
    )
    adjust_floor_ceiling: bool = False
    indexation: Literal["inflation"] | float | None = "inflation"


class CutIfDrawdownCashflow(_CashflowBase):
    """okama.CutWithdrawalsIfDrawdown — cut withdrawals on big drawdowns."""

    type: Literal["cut_if_drawdown"] = "cut_if_drawdown"
    frequency: CashflowFrequency = "year"
    amount: float = Field(description="Base withdrawal (negative) before reduction kicks in")
    indexation: Literal["inflation"] | float | None = "inflation"
    crash_threshold_reduction: list[list[float]] | list[tuple[float, float]] = Field(
        default_factory=lambda: [[0.20, 0.40], [0.50, 1.0]],
        description="[[drawdown_threshold, reduction_fraction], ...] — e.g. [[0.2, 0.4]] cuts 40% if drawdown > 20%",
    )


CashflowSpec = Annotated[
    Union[  # noqa: UP007 — discriminator needs explicit Union
        IndexationCashflow,
        PercentageCashflow,
        TimeSeriesCashflow,
        VanguardDynamicCashflow,
        CutIfDrawdownCashflow,
    ],
    Field(discriminator="type"),
]

CashflowAdapter: TypeAdapter[Any] = TypeAdapter(CashflowSpec)


# ---------------------------------------------------------------------------
# Efficient Frontier
# ---------------------------------------------------------------------------


class FrontierSpec(BaseModel):
    """Efficient frontier. Single-period uses mean returns, multi-period uses CAGR."""

    model_config = ConfigDict(extra="forbid")

    model: Literal["multi", "single"] = Field(
        default="multi", description="Multi-period with rebalancing, or single-period mean-variance optimization."
    )
    assets: list[str | PortfolioSpec] = Field(
        min_length=2,
        description=(
            "At least two entries; each is a ticker string OR a nested portfolio "
            "object used as a single component."
        ),
    )
    ccy: str = "USD"
    first_date: str | None = None
    last_date: str | None = None
    bounds: list[list[float]] | None = Field(
        default=None,
        description="Per-asset (min, max) weight bounds, e.g. [[0.0, 0.5], [0.1, 0.3]]",
    )
    n_points: int = Field(default=20, ge=2, le=200, description="Resolution of the EF curve")
    rebalancing_strategy: RebalanceSpec = Field(
        default_factory=RebalanceSpec,
        description="Multi-period frontier optimization uses only the calendar period and ignores deviations.",
    )
    inflation: bool = False
    full_frontier: bool = True

    @model_validator(mode="after")
    def _validate_bounds(self) -> FrontierSpec:
        if self.model == "single" and self.rebalancing_strategy != RebalanceSpec():
            raise ValueError("Custom rebalancing is only supported by the multi-period frontier")
        if self.bounds is None:
            return self
        if len(self.bounds) != len(self.assets):
            raise ValueError("bounds length must equal assets length")
        for pair in self.bounds:
            if len(pair) != 2:
                raise ValueError("each bound must be a [min, max] pair")
            lo, hi = pair
            if lo < 0 or hi > 1 or lo > hi:
                raise ValueError(f"bound {pair} must satisfy 0 <= min <= max <= 1")
        return self


# ---------------------------------------------------------------------------
# Financial plan (okama.FinPlan)
# ---------------------------------------------------------------------------


class FinPlanStageSpec(BaseModel):
    """One stage of a financial plan, mirrors ``okama.FinPlanStage``.

    A stage owns its portfolio, its horizon and its own cash-flow regime, so a
    plan can hold a stock-heavy accumulation stage followed by a bond-heavy
    retirement stage with a different withdrawal strategy.
    """

    model_config = ConfigDict(extra="forbid")

    portfolio: PortfolioSpec = Field(description="Portfolio held during this stage")
    period_years: int = Field(ge=1, le=100, description="Stage length in whole years")
    cashflow: CashflowSpec | None = Field(  # type: ignore[valid-type]
        default=None,
        description=(
            "Cash-flow strategy for this stage: one of indexation / percentage / "
            "time_series / vanguard / cut_if_drawdown, discriminated by 'type'. "
            "Omit for a stage with no contributions or withdrawals."
        ),
    )
    name: str | None = Field(
        default=None,
        description="Stage label shown on charts and in stage-boundary tables, e.g. 'retirement'",
    )
    distribution: Distribution = Field(
        default="norm",
        description="Return distribution simulated for this stage",
    )
    distribution_parameters: list[float | None] | None = Field(
        default=None,
        description=(
            "Optional explicit distribution parameters; any None element is fitted "
            "from history via MLE. Lengths by distribution: norm=[mu, sigma]; "
            "lognorm=[shape, loc, scale]; t=[df, loc, scale]."
        ),
    )

    @model_validator(mode="after")
    def _validate_distribution_parameters(self) -> FinPlanStageSpec:
        if self.distribution_parameters is not None:
            expected = _DIST_PARAM_LENGTHS[self.distribution]
            if len(self.distribution_parameters) != expected:
                raise ValueError(
                    f"distribution_parameters for '{self.distribution}' must have "
                    f"{expected} elements, got {len(self.distribution_parameters)}"
                )
        return self


class FinPlanSpec(BaseModel):
    """Specification of a multi-stage financial plan passed to ``okama.FinPlan``.

    Stages run in the listed order and the balance a Monte Carlo scenario
    reaches at the end of one stage is the balance it starts the next one with,
    so a retirement stage is funded by whatever the accumulation stage produced
    in that same scenario.
    """

    model_config = ConfigDict(extra="forbid")

    stages: list[FinPlanStageSpec] = Field(
        min_length=1,
        description="Plan stages in chronological order; each one chains onto the previous balance",
    )
    initial_investment: float = Field(
        default=1000.0,
        gt=0,
        description="Balance the first stage starts with",
    )
    discount_rate: float | None = Field(
        default=None,
        description="Annual rate used for PV discounting; None lets okama use inflation",
    )
    scenarios: int = Field(default=500, ge=1, description="Number of Monte Carlo paths")
    random_seed: int | None = Field(default=None, description="Optional seed for reproducibility")
    percentiles: list[int] = Field(
        default_factory=lambda: [10, 50, 90],
        description="Percentiles (0..100) reported for the wealth distribution",
    )
    name: str = Field(default="plan", description="Plan label shown on charts")

    @model_validator(mode="after")
    def _validate_percentiles(self) -> FinPlanSpec:
        if not self.percentiles:
            raise ValueError("percentiles must be non-empty")
        for p in self.percentiles:
            if p < 0 or p > 100:
                raise ValueError(f"percentile {p} must be in [0, 100]")
        return self


class ClientSafeChanges(BaseModel):
    """Only non-identifying client metadata is writable from AI."""
    model_config = ConfigDict(extra="forbid")
    sex: Literal["male", "female"] | None = None
    birth_year: int | None = Field(default=None, ge=1900, le=2100)
    ips_sent_at: str | None = None


class ClientSafeResidency(BaseModel):
    """Year/country only; free-text residency notes stay local."""
    model_config = ConfigDict(extra="forbid")
    year: int
    country: str = Field(pattern=r"^[A-Za-z]{2}$")


ClientDataMode = Literal["anonymous", "personal_data"]


class ClientDataAccessSettings(BaseModel):
    """Persistent, database-scoped MCP policy; contains no client identities."""
    model_config = ConfigDict(extra="forbid")
    mode: ClientDataMode


class ClientPersonalChanges(BaseModel):
    """Sparse client edits; Planner validates the merged record before saving."""
    model_config = ConfigDict(extra="forbid")
    full_name: str | None = Field(default=None, min_length=1)
    crm_id: str | None = None
    sex: Literal["male", "female"] | None = None
    birth_year: int | None = Field(default=None, strict=True, ge=1, le=9999)
    email: str | None = None
    phone: str | None = None
    telegram: str | None = None
    telegram_id: int | None = Field(default=None, strict=True, ge=1, le=9223372036854775807)
    whatsapp: str | None = None
    max_messenger: str | None = None
    brokers: list[str] | None = None
    primary_channel: Literal["email", "phone", "telegram", "whatsapp", "max"] | None = None
    ips_sent_at: str | None = None
    note: str | None = None


class ClientPersonalDetails(ClientPersonalChanges):
    """Creation requires a name; Planner owns further identity validation."""
    full_name: str = Field(min_length=1)


class ClientPersonalResidency(ClientSafeResidency):
    """Full residency record, writable only with personal data access enabled."""
    note: str | None = None


class PlannerReportScenario(BaseModel):
    """Saved request/result pair; the companion verifies its provenance and horizon."""
    model_config = ConfigDict(extra="forbid")
    label: str
    request: dict[str, Any]
    result: dict[str, Any]


class PlannerReportSpec(BaseModel):
    """Export inside the server-configured local directory."""
    model_config = ConfigDict(extra="forbid")
    scenarios: list[PlannerReportScenario] = Field(min_length=1, max_length=2)
    filename: str
    language: Literal["en", "ru", "zh", "de", "es"] = "en"


class PlannerReportBrand(BaseModel):
    """Local presentation settings; never supplied through public tool inputs."""
    model_config = ConfigDict(extra="forbid")
    company: str = "Example Advisory"
    contact: str = "team@example.invalid"
    color: str = Field(default="244C66", pattern=r"^[0-9a-fA-F]{6}$")
    logo: str | None = None


_Rate = Annotated[float, Field(strict=True, gt=-1, allow_inf_nan=False)]
_Month = Annotated[str, Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")]
RiskFreeReturn = _Rate | Annotated[dict[_Month, _Rate], Field(min_length=1)]
BenchmarkMetric = Literal["beta", "correlation", "tracking_difference", "tracking_difference_annualized", "tracking_error"]
Percentiles = Annotated[list[Annotated[int, Field(ge=0, le=100)]], Field(min_length=1, max_length=101)]
HistoryYears = Annotated[list[Annotated[int, Field(gt=0)]], Field(min_length=1)]
MonthlyRates = dict[_Month, _Rate]
ScenarioCount = Annotated[int, Field(ge=0, description="Number of individual scenarios to include, starting at zero")]
SurvivalThreshold = Annotated[float, Field(ge=0, le=1)]
