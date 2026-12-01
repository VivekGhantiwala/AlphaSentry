"""Typed public risk/context payloads; never broker-account records."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class RiskPlan(BaseModel):
    kind: Literal["cash", "future", "option"]
    as_of: str
    horizon_sessions: Literal[1, 5, 21]
    entry: float
    entry_is_reference: bool
    stop_loss: float
    targets: list[float] = Field(min_length=3, max_length=3)
    targets_are_scenarios: bool
    atr: float
    atr_multiplier: float
    method: str
    risk_per_unit: float
    estimated_cost_per_unit: float
    support: float
    resistance: float
    volume_ratio: float | None
    gap_return: float
    previous_return: float
    trend_20: str
    candles: list[str]
    warnings: list[str]


class RiskSizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    forecast_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    capital: float = Field(strict=True, gt=0, le=1e10, allow_inf_nan=False)
    risk_percent: float = Field(strict=True, gt=0, le=5, allow_inf_nan=False)


class RiskSizeResponse(BaseModel):
    quantity: int
    risk_budget: float
    modeled_loss: float
    reference_notional: float
    estimated_total_cost: float
    capital: float
    risk_percent: float
    warning: str


class FundamentalFact(BaseModel):
    key: str
    label: str
    value: float
    currency: str
    period_end: str
    unit: Literal["currency", "per_share"]


class FundamentalRatio(BaseModel):
    key: str
    label: str
    value: float | None
    note: str


class ValuationStatus(BaseModel):
    pe: float | None = None
    market_cap: float | None = None
    reason: str


class FundamentalContext(BaseModel):
    status: Literal["available", "unavailable"]
    reason: str | None = None
    source: str
    fetched_at: str | None = None
    sha256: str | None = None
    facts: list[FundamentalFact] = Field(default_factory=list)
    ratios: list[FundamentalRatio] = Field(default_factory=list)
    publication_time_verified: bool = False
    valuation: ValuationStatus
    note: str | None = None


class NewsItem(BaseModel):
    title: str
    url: str
    publisher: str
    published_at: str
    category: str


class NewsContext(BaseModel):
    status: Literal["available", "unavailable"]
    reason: str | None = None
    source: str
    fetched_at: str | None = None
    cutoff: str | None = None
    sha256: str | None = None
    items: list[NewsItem] = Field(default_factory=list)
    cause_verified: bool = False
    note: str | None = None


class BenchmarkContext(BaseModel):
    status: Literal["available", "unavailable"]
    reason: str | None = None
    index_return: float | None = None
    relative_return: float | None = None
    period_start: str | None = None
    period_end: str | None = None
    source: str | None = None


class TechnicalContext(BaseModel):
    status: Literal["available", "unavailable"]
    reason: str | None = None
    source: str | None = None
    as_of: str | None = None
    price: float | None = None
    previous_return: float | None = None
    volume_ratio: float | None = None
    candles: list[str] = Field(default_factory=list)
    support: float | None = None
    resistance: float | None = None
    atr: float | None = None
    trend_20: str | None = None
    benchmark: BenchmarkContext | None = None


class StockContextResponse(BaseModel):
    symbol: str
    company: str
    requested_as_of: str
    price_as_of: str | None
    technical: TechnicalContext
    fundamentals: FundamentalContext
    news: NewsContext
    warnings: list[str]
