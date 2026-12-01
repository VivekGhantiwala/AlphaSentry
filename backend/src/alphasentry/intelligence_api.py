"""Typed descriptive-intelligence API; one lazy, app-owned provider graph.

Injected services are caller-owned. Files/demo repositories never construct
providers; tests may explicitly inject offline services in that mode.
"""

from __future__ import annotations

import math
import re
import threading
import time as clock_time
from collections import defaultdict, deque
from copy import deepcopy
from datetime import datetime, time
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .intelligence_contracts import DISCLAIMER, IST, Disclaimer, as_ist, is_stale, validate_symbol
from .intelligence_history import IntelligenceHistoryService
from .market_movers import MarketMoversService
from .move_explainer import MoveExplainerService
from .technical import analyze_technical, market_regime

_UNSAFE_TEXT = re.compile("[\U0001f000-\U0001faff☀-➿⭐⭕️‍©®™]")


def _clean(value):
    if isinstance(value, str):
        return _UNSAFE_TEXT.sub("", "".join(c for c in value if c.isprintable() or c in "\n\t"))
    if isinstance(value, dict):
        return {_clean(k): _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


class Schema(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)

    @model_validator(mode="before")
    @classmethod
    def clean_text(cls, value):
        return _clean(value)


class ErrorDetail(Schema):
    code: str
    message: str


class ErrorResponse(Schema):
    error: ErrorDetail
    disclaimer: str | None = None


class Provenance(Schema):
    data_as_of: str | None
    data_sources: list[str]
    stale: bool


class MarketContext(Schema):
    market_state: Literal["live", "closed", "pre_market", "unavailable"]
    market_closed: bool
    calendar_uncertain: bool
    last_completed_session_close: str | None


class Diagnostics(Schema):
    invalid_rows: int
    aggregate_rows: int


class Mover(Schema):
    symbol: str
    ltp: float
    change_pct: float
    volume: int
    data_as_of: str | None


class MoversResponse(Provenance, MarketContext):
    items: list[Mover]
    universe: str
    retrieved_at: str | None = None
    diagnostics: Diagnostics
    error: ErrorDetail | None = None


class Regime(Schema):
    state: Literal["bullish", "neutral", "bearish", "crisis", "unavailable"]
    as_of: str | None
    warning: str | None


class SummaryResponse(Provenance, MarketContext):
    universe: str
    advances: int
    declines: int
    unchanged: int
    members: int
    nifty_level: float | None
    nifty_change_pct: float | None
    market_regime: Regime
    notes: list[str]


class ScoreComponents(Schema):
    trend: int
    momentum: int
    trend_strength: int
    volume: int
    volatility: int


class TechnicalScore(Schema):
    title: Literal["Technical Score"]
    value: int = Field(ge=0, le=100)
    label: Literal["Strong", "Moderate", "Cautious", "Avoid"]
    token: Literal["rise", "blue", "amber", "fall"]
    heuristic: Literal[True]
    components: ScoreComponents
    missing_inputs: list[str]


class Target(Schema):
    level: Literal["T1", "T2", "T3"]
    price: float
    pct_from_price: float
    confluence: Literal["strong", "moderate", "single_method"]
    methods: list[str]
    uses_unconfirmed_swing: bool


class StopLoss(Schema):
    price: float
    pct_below: float
    method: Literal["swing", "atr"]
    atr_multiple: float


class RiskReward(Schema):
    target: str
    ratio: float
    rating: Literal["excellent", "good", "acceptable", "poor"]


class IndicatorPoint(Schema):
    time: int
    value: float | None


class IndicatorNote(Schema):
    value: None
    reason: Literal["insufficient_data"]


class Pattern(Schema):
    name: str
    direction: Literal["bullish", "bearish"]
    bars_ago: int


class Candle(Schema):
    time: int
    open: float
    high: float
    low: float
    close: float
    volume: float


class ChangeNote(Schema):
    reason: str
    calendar_verified: bool
    comparison: str | None = None
    missing_date: str | None = None
    reference_date: str | None = None


class PivotNote(Schema):
    selection: str
    calendar_verified: bool
    observed_start: str | None
    observed_end: str | None
    observed_sessions: int


class ProjectionNotes(Schema):
    weekly_pivots: PivotNote
    swings: str


class AnalysisResponse(Provenance):
    symbol: str
    name: str
    technical_score: TechnicalScore
    is_investable: bool
    caution: str | None
    rejection_reasons: list[str]
    targets: list[Target] | None
    stop_loss: StopLoss | None
    risk_reward: list[RiskReward] | None
    indicators: dict[str, list[IndicatorPoint]]
    indicator_notes: dict[str, IndicatorNote]
    patterns: list[Pattern]
    regime: Regime
    bars: list[Candle]
    price: float
    change_pct: float | None
    analysis_session: str
    change_note: ChangeNote
    projection_notes: ProjectionNotes
    price_adjustment: str | None
    calendar_uncertain: bool
    notes: list[str]
    disclaimer: Disclaimer


class Betas(Schema):
    market: float | None
    sector: float | None


class ExplanationSource(Schema):
    title: str
    url: str
    source: str
    pub_date: str


class SectorMapping(Schema):
    index: str
    last_verified: str


class ExplanationResponse(Provenance):
    symbol: str
    session_date: str | None
    move_pct: float | None
    primary_cause: str
    cause_type: Literal[
        "unexplained",
        "filing",
        "event",
        "news",
        "technical",
        "market_driven",
        "sector_driven",
        "normal_range",
    ]
    source_type: Literal["none", "likely_catalyst", "possible_catalyst", "contributing_factor"]
    supporting_factors: list[str]
    sources: list[ExplanationSource]
    sector_mapping: SectorMapping | None
    betas: Betas
    market_contribution: float | None
    sector_contribution: float | None
    residual: float | None
    z_score: float | None
    residual_significant: bool | None
    model: Literal["unavailable", "market_only_default", "ols"]
    n_observations: int
    notes: list[str]
    disclaimer: Disclaimer


def _stamp(value):
    if value is None:
        return None
    return as_ist(datetime.fromisoformat(value) if isinstance(value, str) else value)


def _unavailable():
    return HTTPException(503, "Intelligence sources are unavailable.")


class IntelligenceService:
    """Small serialized research owner; injected dependencies are never closed here."""

    def __init__(
        self, repository, *, movers=None, history=None, explainer=None, clock=None, monotonic=None
    ):
        self.repository = repository
        self._movers, self._history, self._explainer = movers, history, explainer
        self._owned = []
        self._clock = clock or (lambda: datetime.now(IST))
        self._monotonic = monotonic or clock_time.monotonic
        # ponytail: one lock for five routes; per-symbol locks if throughput matters.
        self._lock = threading.RLock()
        self._cache = {}
        self._closed = False

    def _nse(self):
        if self._movers is None and self.repository.public_history:
            self._movers = MarketMoversService(clock=self._clock, monotonic=self._monotonic)
            self._owned.append(self._movers)
        return self._movers

    def _histories(self):
        if self._history is None and self.repository.public_history:
            self._history = IntelligenceHistoryService(
                nse_service=self._nse(), clock=self._clock, monotonic=self._monotonic
            )
            self._owned.append(self._history)
        if self._history is None:
            raise _unavailable()
        return self._history

    def identity(self, symbol):
        try:
            validate_symbol(symbol)
        except ValueError:
            raise HTTPException(422, "A valid NSE cash symbol is required.") from None
        record = self.repository.get_instrument(symbol)
        if record is None:
            raise HTTPException(404, "Instrument not found.")
        if record.kind != "cash":
            raise HTTPException(422, "Analysis supports NSE cash instruments only.")
        return _clean(record.name)

    def _context(self):
        service = self._nse()
        return (
            service.market_context()
            if service
            else dict(
                market_state="unavailable",
                market_closed=False,
                calendar_uncertain=True,
                last_completed_session_close=None,
            )
        )

    def _freshness(self, result, context, *, unavailable=False):
        result["stale"] = is_stale(
            _stamp(result.get("data_as_of")),
            now=self._clock(),
            market_state=context["market_state"],
            last_completed_session_close=_stamp(context["last_completed_session_close"]),
            calendar_uncertain=bool(
                context["calendar_uncertain"] or result.get("calendar_uncertain")
            ),
            source_unavailable=unavailable or bool(result.get("error")),
        )
        return result

    def movers(self, direction, limit):
        with self._lock:
            service = self._nse()
            if self._closed or service is None:
                raise _unavailable()
            result = service.snapshot(direction, limit)
            if result.get("data_as_of") is None:
                raise _unavailable()
            return self._freshness(result, service.market_context())

    def _benchmark(self):
        try:
            value = self._histories().index_history("NIFTY 50")
            if value["bars"].empty:
                return None
            return value
        except Exception:
            return None

    def summary(self):
        with self._lock:
            service = self._nse()
            if self._closed or service is None:
                raise _unavailable()
            result = service.summary()
            if result.get("data_as_of") is None:
                raise _unavailable()
            benchmark = self._benchmark()
            notes = []
            level = change = None
            bars = None
            unavailable = benchmark is None
            if benchmark is not None:
                bars = benchmark["bars"].sort_values("session")
                bars = bars[bars["session"].dt.date < as_ist(self._clock()).date()]
                if bars.empty:
                    bars, unavailable = None, True
                else:
                    level = float(bars["close"].iloc[-1])
                    if len(bars) > 1:
                        change = (level / float(bars["close"].iloc[-2]) - 1) * 100
                    stamp = datetime.combine(bars["session"].iloc[-1].date(), time(15, 30), IST)
                    stamps = [
                        _stamp(result["data_as_of"]),
                        _stamp(benchmark.get("data_as_of")),
                        stamp,
                    ]
                    result["data_as_of"] = (
                        min(stamps).isoformat() if all(s is not None for s in stamps) else None
                    )
                    result["data_sources"] = list(
                        dict.fromkeys(result["data_sources"] + benchmark["data_sources"])
                    )
                    result["calendar_uncertain"] |= bool(benchmark.get("calendar_uncertain", True))
                    unavailable |= bool(benchmark.get("error"))
            if bars is None:
                notes.append(
                    "NIFTY 50 history unavailable; level, change and regime are not "
                    "inferred from quotes."
                )
            regime = market_regime(bars)
            if regime["warning"]:
                notes.append(regime["warning"])
            result.update(
                nifty_level=level, nifty_change_pct=change, market_regime=regime, notes=notes
            )
            return self._freshness(result, service.market_context(), unavailable=unavailable)

    def analysis(self, symbol, name=None):
        name = self.identity(symbol)  # Direct callers also validate before any provider access.
        with self._lock:
            if self._closed:
                raise _unavailable()
            cached = self._cache.get(symbol)
            unavailable = False
            if cached is None or self._monotonic() - cached[0] >= 300:
                try:
                    stock = self._histories().history(symbol)
                    if stock["bars"].empty:
                        raise _unavailable()
                    benchmark = self._benchmark()
                    result = analyze_technical(
                        stock["bars"],
                        as_of=self._clock(),
                        benchmark_bars=benchmark["bars"] if benchmark else None,
                    )
                    # Technical engine's session stamp is the last included adjusted candle,
                    # never cache-write time or a raw market LTP.
                    result.update(
                        name=name,
                        data_sources=stock["data_sources"],
                        price_adjustment=stock.get("price_adjustment"),
                        calendar_uncertain=bool(stock.get("calendar_uncertain", True)),
                        notes=[],
                    )
                    if benchmark is not None:
                        result["data_sources"] = list(
                            dict.fromkeys(result["data_sources"] + benchmark["data_sources"])
                        )
                        result["calendar_uncertain"] |= bool(
                            benchmark.get("calendar_uncertain", True)
                        )
                        benchmark_stamp = _stamp(benchmark.get("data_as_of"))
                        if benchmark_stamp:
                            result["data_as_of"] = min(
                                _stamp(result["data_as_of"]), benchmark_stamp
                            ).isoformat()
                    if result["regime"]["warning"]:
                        result["notes"].append(result["regime"]["warning"])
                    unavailable = benchmark is None or bool(
                        stock.get("error") or benchmark.get("error")
                    )
                    if unavailable:
                        result["notes"].append(
                            "Source unavailable; last-good history may be stale."
                        )
                    self._cache[symbol] = (self._monotonic(), deepcopy(result), unavailable)
                    cached = self._cache[symbol]
                except Exception:
                    if cached is None:
                        raise _unavailable() from None
                    unavailable = True
            result = deepcopy(cached[1])
            if (
                unavailable
                and "Source unavailable; last-good analysis retained." not in result["notes"]
            ):
                result["notes"].append("Source unavailable; last-good analysis retained.")
            return self._freshness(result, self._context(), unavailable=unavailable or cached[2])

    def why(self, symbol, name=None):
        name = self.identity(symbol)
        with self._lock:
            if self._closed:
                raise _unavailable()
            if self._explainer is None:
                if not self.repository.public_history:
                    raise _unavailable()
                history = self._histories()
                self._explainer = MoveExplainerService(
                    history, self._nse(), clock=self._clock, monotonic=self._monotonic
                )
            result = self._explainer.explain(symbol, name)
            if result.get("data_as_of") is None:
                raise _unavailable()
            return self._freshness(result, self._context(), unavailable=bool(result.get("stale")))

    def close(self):
        with self._lock:
            if not self._closed:
                self._closed = True
                # Always release both owners even if one shutdown fails.
                try:
                    if self._history in self._owned:
                        self._history.close()
                finally:
                    if self._movers in self._owned:
                        self._movers.close()


class IntelligenceRoute(APIRoute):
    """Only these five routes use the new envelope; legacy detail errors are untouched."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def boundary(request):
            try:
                return await handler(request)
            except RequestValidationError:
                status, code, message, headers = (
                    422,
                    "invalid_input",
                    "Invalid request input.",
                    None,
                )
            except HTTPException as error:
                status = error.status_code
                code = {404: "unknown_symbol", 422: "invalid_input", 429: "rate_limited"}.get(
                    status, "upstream_unavailable"
                )
                message = {
                    404: "Instrument not found.",
                    422: "A valid NSE cash symbol and limits are required.",
                    429: "Analysis request budget exceeded.",
                }.get(status, "Intelligence sources are unavailable.")
                headers = error.headers
            except Exception:
                status, code, message, headers = (
                    503,
                    "upstream_unavailable",
                    "Intelligence sources are unavailable.",
                    None,
                )
            body: dict[str, dict[str, str] | str] = {"error": {"code": code, "message": message}}
            if self.path.startswith("/api/analysis/"):
                body["disclaimer"] = DISCLAIMER
            return JSONResponse(status_code=status, content=body, headers=headers)

        return boundary


def intelligence_router(service):
    router = APIRouter(route_class=IntelligenceRoute)
    # ponytail: in-process per-host budget, not production abuse prevention.
    requests: defaultdict[str, deque[float]] = defaultdict(deque)
    budget_lock = threading.Lock()
    errors: dict[int | str, dict[str, type[ErrorResponse]]] = {
        status: {"model": ErrorResponse} for status in (404, 422, 429, 503)
    }

    def admission(request, symbol):
        name = service.identity(symbol)
        host = request.client.host if request.client is not None else "<unknown>"
        with budget_lock:
            now = service._monotonic()
            # Bound idle host entries as well as each host's five observations.
            for key in list(requests):
                while requests[key] and now - requests[key][0] >= 60:
                    requests[key].popleft()
                if not requests[key]:
                    del requests[key]
            queue = requests[host]
            if len(queue) >= 5:
                raise HTTPException(
                    429, headers={"Retry-After": str(max(1, math.ceil(60 - (now - queue[0]))))}
                )
            queue.append(now)
        return name

    @router.get("/api/market/gainers", response_model=MoversResponse, responses=errors)
    def gainers(limit: int = Query(default=20, ge=1, le=50)):
        return service.movers("gainers", limit)

    @router.get("/api/market/losers", response_model=MoversResponse, responses=errors)
    def losers(limit: int = Query(default=20, ge=1, le=50)):
        return service.movers("losers", limit)

    @router.get("/api/market/summary", response_model=SummaryResponse, responses=errors)
    def summary():
        return service.summary()

    @router.get("/api/analysis/{symbol}", response_model=AnalysisResponse, responses=errors)
    def analysis(symbol: str, request: Request):
        return service.analysis(symbol, admission(request, symbol))

    @router.get("/api/analysis/{symbol}/why", response_model=ExplanationResponse, responses=errors)
    def why(symbol: str, request: Request):
        return service.why(symbol, admission(request, symbol))

    return router
