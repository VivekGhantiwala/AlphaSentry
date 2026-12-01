"""Typed FastAPI boundary over AlphaSentry's tested Python functions."""

from __future__ import annotations

import asyncio
import logging
import math
import os
import re
from contextlib import asynccontextmanager, suppress
from datetime import date
from pathlib import Path
from typing import Annotated, Any, Literal, TypedDict, cast

from fastapi import FastAPI, HTTPException, Query
from fastapi import Path as ApiPath
from pydantic import BaseModel, ConfigDict, Field, field_validator

from alphasentry.cash_workspace import CashWorkspace, cash_router
from alphasentry.context_schema import (
    RiskPlan,
    RiskSizeRequest,
    RiskSizeResponse,
    StockContextResponse,
)
from alphasentry.intelligence_api import IntelligenceService, intelligence_router
from alphasentry.options import (
    OptionLeg,
    OptionType,
    expiry_payoff,
    price_european,
    strategy_bounds,
)
from alphasentry.prediction_service import PredictionService
from alphasentry.repository import LocalRepository
from alphasentry.risk import estimate_size
from alphasentry.stock_context import StockContextService

InstrumentId = Annotated[
    str,
    ApiPath(pattern=r"^(?:NSE|BSE|NFO|BFO):[^:\s]+(?: +[^:\s]+)*$"),
]
ExperimentId = Annotated[str, ApiPath(pattern=r"^[0-9a-f]{16}$")]


class InstrumentPage(BaseModel):
    items: list[dict[str, Any]]
    next_cursor: str | None


class MarketStatusResponse(BaseModel):
    catalog_count: int
    counts: dict[str, int]
    catalog_as_of: str | None
    history_configured: bool
    live_connected: bool
    source_profile: str | None = None
    research_basis: str | None = None
    mapped_cash: int | None = None
    selected_history_state: str | None = None
    selected_last_session: str | None = None
    catalog_note: str | None = None
    snapshot_configured: bool | None = None
    forecast_inputs_configured: bool | None = None


class DailyBar(BaseModel):
    time: int
    open: float
    high: float
    low: float
    close: float
    volume: float


class HistoricalBarsResponse(BaseModel):
    status: Literal["available", "unavailable"]
    data_mode: Literal["synthetic", "historical"]
    symbol: str
    as_of: date
    last_session: date | None
    retrieved_at: str | None = None
    warnings: list[str] = Field(default_factory=list)
    bars: list[DailyBar]
    source: str | None
    licence_notes: str | None
    price_adjustment: str | None
    sha256: str | None
    unavailable_reason: str | None


class ForecastEvidence(BaseModel):
    feature: str
    value: float
    contribution: float


class ForecastRow(BaseModel):
    id: str
    symbol: str
    kind: Literal["cash", "future", "option"]
    as_of: str
    issued_at: str
    model_id: str
    probability: float
    cost_bps: float
    source_hash: str
    expiry: str | None = None
    calendar_id: str | None = None
    entry_session: str | None = None
    resolved_entry_session: str | None = None
    horizon_sessions: Literal[1, 5, 21] = 1
    risk_plan: RiskPlan | None = None
    target_session: str | None = None
    resolved_target_session: str | None = None
    target_rule: str | None = None
    calendar_verified: bool = False
    horizon: str = "next reference exchange session open-to-close"
    return_basis: str = "notional"
    status: str = "research_only"
    source_profile: str | None = None
    basis: str | None = None
    basis_id: str | None = None
    previous_return: float | None = None
    evidence: list[ForecastEvidence] = Field(default_factory=list)


class ForecastOutcome(BaseModel):
    horizon_sessions: Literal[1, 5, 21] = 1
    entry_session: str | None = None
    prediction_id: str
    observed_at: str
    session: str
    status: str
    net_return: float | None = None
    gross_return: float | None = None
    forward: bool = False
    mistake: bool | None = None
    brier_error: float | None = None
    timing: str
    source_hash: str


class ResearchModel(BaseModel):
    horizon_sessions: Literal[1, 5, 21] = 1
    model_id: str
    kind: str
    status: str
    as_of: str
    created_at: str
    train_end: str
    validation_start: str
    test_start: str
    metrics: dict[str, Any]
    calendar_verified: bool
    calendar_source: str
    promotion: str
    limitations: list[str]


class ResearchSchedule(BaseModel):
    enabled: bool = False
    last_attempt_date: str | None = None


class ScheduleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


class PredictionSnapshot(BaseModel):
    schedule: ResearchSchedule = Field(default_factory=ResearchSchedule)
    predictions: list[ForecastRow]
    outcomes: list[ForecastOutcome]
    models: list[ResearchModel]
    metadata: dict[str, Any]
    running: bool


class PredictionRefresh(BaseModel):
    as_of: date | None = None
    model_config = ConfigDict(extra="forbid")
    kind: Literal["cash", "future", "option"] = "cash"
    horizon_sessions: Literal[1, 5, 21] = 1

    @field_validator("horizon_sessions", mode="before")
    @classmethod
    def strict_horizon(cls, value):
        if type(value) is not int:
            raise ValueError("Horizon must be an integer reference-session count.")
        return value

    symbols: (
        list[Annotated[str, Field(pattern=r"^(?:NSE|BSE|NFO|BFO):[^:\s]+(?: +[^:\s]+)*$")]] | None
    ) = Field(default=None, min_length=1, max_length=8)


_DataMode = Literal["synthetic", "historical", "live"]


class _AnalyticalIdentity(TypedDict):
    data_mode: _DataMode
    dataset_id: str | None
    experiment_id: str | None
    model_id: str | None


class _ResearchFields(_AnalyticalIdentity):
    as_of: date
    score_semantics: str
    assumptions: list[str]


class AnalyticalResponse(BaseModel):
    data_mode: _DataMode
    as_of: date
    dataset_id: str | None
    experiment_id: str | None
    model_id: str | None
    score_semantics: str
    assumptions: list[str]
    unavailable_reason: str | None


class ResearchResponse(AnalyticalResponse):
    status: Literal["available", "unavailable"]
    symbol: str
    prediction: float | None


class ExperimentResponse(AnalyticalResponse):
    manifest: dict[str, Any]
    metrics: dict[str, Any]


class OptionValueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    as_of: date
    spot: float = Field(gt=0, allow_inf_nan=False)
    strike: float = Field(gt=0, allow_inf_nan=False)
    years: float = Field(ge=0, allow_inf_nan=False)
    volatility: float = Field(gt=0, allow_inf_nan=False)
    option_type: Literal["CE", "PE"]
    rate: float = Field(default=0.06, allow_inf_nan=False)


class OptionValuationPayload(BaseModel):
    premium: float
    delta: float
    gamma: float
    theta_per_day: float
    vega_per_vol_point: float


class OptionValueResponse(AnalyticalResponse):
    valuation: OptionValuationPayload


class OptionChainRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instrument: str = Field(pattern=r"^(?:NSE|BSE|NFO|BFO):[^:\s]+(?: +[^:\s]+)*$")
    as_of: date
    expiry: date | None = None
    spot: float = Field(gt=0, le=1e12, allow_inf_nan=False)
    volatility: float = Field(gt=0, le=5, allow_inf_nan=False)
    rate: float = Field(default=0.06, ge=-1, le=1, allow_inf_nan=False)


class ModelContract(BaseModel):
    id: str
    strike: float
    lot_size: int
    option_type: Literal["CE", "PE"]
    valuation: OptionValuationPayload


class OptionChainResponse(AnalyticalResponse):
    underlying: str
    expiry: date | None
    expiries: list[date]
    total_strikes: int
    contracts: list[ModelContract]


class OptionLegRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    underlying: str = Field(min_length=1)
    expiry: date
    option_type: Literal["CE", "PE"]
    strike: float = Field(gt=0, allow_inf_nan=False)
    side: Literal[-1, 1]
    lot_size: int = Field(gt=0)
    lots: int = Field(gt=0)
    entry_premium: float = Field(ge=0, allow_inf_nan=False)


class OptionPayoffRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    as_of: date
    underlying_price: float = Field(ge=0, allow_inf_nan=False)
    legs: list[OptionLegRequest] = Field(min_length=1, max_length=4)


class StrategyBoundsPayload(BaseModel):
    net_debit: float
    maximum_loss: float | None
    maximum_profit: float | None
    breakevens: tuple[float, ...]


class PayoffPoint(BaseModel):
    price: float
    payoff: float


class OptionPayoffResponse(AnalyticalResponse):
    payoff: float
    bounds: StrategyBoundsPayload
    curve: list[PayoffPoint]


def create_app(
    repository: LocalRepository | None = None,
    *,
    prediction_service: Any | None = None,
    stock_context_service: Any | None = None,
    intelligence_service: IntelligenceService | None = None,
    run_scheduler: bool = True,
) -> FastAPI:
    market_source = os.getenv("ALPHASENTRY_MARKET_SOURCE", "yahoo") if repository is None else None
    cash_workspace = CashWorkspace() if market_source == "upstox-research" else None
    if cash_workspace is not None:
        repository = cash_workspace.repository
        prediction_service = cash_workspace
    upstox_history = cash_workspace.adapter if cash_workspace else None
    if market_source == "upstox":
        from alphasentry.upstox import UpstoxHistory

        upstox_history = UpstoxHistory()
    if repository is None:
        root = Path(__file__).resolve().parents[3]
        repository = LocalRepository(
            catalog_path=Path(
                os.getenv(
                    "ALPHASENTRY_CATALOG_PATH",
                    str(root / "prototype" / "terminal" / "catalog.json"),
                )
            ),
            artifacts_directory=Path(os.getenv("ALPHASENTRY_STATE_DIR", str(root / ".local")))
            / "experiments",
            public_history=market_source == "yahoo",
        )

    prediction_service = prediction_service or PredictionService(repository)
    stock_context_service = stock_context_service or StockContextService(repository)
    owns_intelligence = intelligence_service is None
    if intelligence_service is None:
        intelligence_service = IntelligenceService(repository)

    @asynccontextmanager
    async def lifespan(application):
        stop = asyncio.Event()

        async def daily_worker():
            while not stop.is_set():
                try:
                    await asyncio.to_thread(prediction_service.run_scheduled)
                except Exception:
                    logging.getLogger(__name__).exception(
                        "Local daily research failed; no automatic retry burst."
                    )
                with suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=60)

        task = (
            asyncio.create_task(daily_worker())
            if run_scheduler and upstox_history is None
            else None
        )
        try:
            yield
        finally:
            try:
                if task is not None:
                    stop.set()
                    await task
            finally:
                # Explicitly injected owners belong to the caller, not this app.
                if owns_intelligence:
                    intelligence_service.close()

    app = FastAPI(title="AlphaSentry Research API", version="0.1.0", lifespan=lifespan)
    app.state.repository = repository
    app.state.prediction_service = prediction_service
    app.state.stock_context_service = stock_context_service
    app.state.intelligence_service = intelligence_service
    app.include_router(intelligence_router(intelligence_service))
    app.include_router(cash_router(cash_workspace))

    @app.get("/api/predictions", response_model=PredictionSnapshot)
    def predictions(symbol: str | None = None) -> PredictionSnapshot:
        return PredictionSnapshot(
            **(cash_workspace.snapshot(symbol) if cash_workspace else prediction_service.snapshot())
        )

    @app.post("/api/predictions/schedule", response_model=PredictionSnapshot)
    def configure_research_schedule(request: ScheduleRequest) -> PredictionSnapshot:
        if upstox_history is not None:
            raise HTTPException(
                status_code=503, detail="Prediction scheduling is off in Upstox chart mode."
            )
        try:
            return PredictionSnapshot(**prediction_service.configure_schedule(request.enabled))
        except ValueError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error

    @app.post("/api/predictions/refresh", response_model=PredictionSnapshot)
    def refresh_predictions(request: PredictionRefresh) -> PredictionSnapshot:
        if upstox_history is not None and cash_workspace is None:
            raise HTTPException(
                status_code=503, detail="Prediction refresh is off in Upstox chart mode."
            )
        try:
            if cash_workspace:
                return PredictionSnapshot(
                    **cash_workspace.refresh(
                        request.kind,
                        request.symbols,
                        horizon_sessions=request.horizon_sessions,
                        as_of=request.as_of,
                    )
                )
            if request.as_of is not None:
                raise ValueError("Explicit research cutoff requires the selected cash profile.")
            return PredictionSnapshot(
                **prediction_service.refresh(
                    request.kind, request.symbols, horizon_sessions=request.horizon_sessions
                )
            )
        except RuntimeError as error:
            raise HTTPException(status_code=409, detail=str(error)) from error
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except OSError as error:
            raise HTTPException(
                status_code=503,
                detail="Local research storage or configured data cannot be accessed.",
            ) from error

    @app.post("/api/predictions/size", response_model=RiskSizeResponse)
    def size_research_example(
        request: RiskSizeRequest, symbol: str | None = None
    ) -> RiskSizeResponse:
        try:
            forecast = (
                cash_workspace.forecast(symbol, request.forecast_id)
                if cash_workspace
                else prediction_service.store.get_prediction(request.forecast_id)
            )
        except ValueError:
            forecast = None
        if forecast is None:
            raise HTTPException(status_code=404, detail="Stored forecast not found.")
        if not forecast.get("risk_plan"):
            raise HTTPException(
                status_code=422,
                detail="This forecast has no frozen risk plan; run current research first.",
            )
        try:
            return RiskSizeResponse(
                **estimate_size(
                    forecast["risk_plan"],
                    capital=request.capital,
                    risk_percent=request.risk_percent,
                )
            )
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error

    @app.get("/api/stocks/{symbol}/context", response_model=StockContextResponse)
    def stock_context(symbol: InstrumentId, as_of: date) -> StockContextResponse:
        if repository.get_instrument(symbol) is None:
            raise HTTPException(status_code=404, detail="Stock identity not found.")
        if upstox_history is not None:
            raise HTTPException(
                status_code=503, detail="Stock context is not connected in Upstox chart mode."
            )
        try:
            return StockContextResponse(**stock_context_service.inspect(symbol, as_of))
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except OSError as error:
            raise HTTPException(
                status_code=503, detail="Local context sources cannot be accessed."
            ) from error

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get(
        "/api/market/status", response_model=MarketStatusResponse, response_model_exclude_unset=True
    )
    def market_status(symbol: str | None = None) -> MarketStatusResponse:
        try:
            if cash_workspace:
                return MarketStatusResponse(**cash_workspace.status(symbol))
            status = repository.catalog_status()
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            raise HTTPException(
                503, "Catalog unavailable. Configure a valid local instrument catalog and restart."
            ) from None
        if upstox_history is not None:
            status = {
                **status,
                "source_profile": "upstox",
                "history_configured": upstox_history.configured,
            }
        return MarketStatusResponse(**status)

    @app.get("/api/bars/{symbol}", response_model=HistoricalBarsResponse)
    def historical_bars(
        symbol: InstrumentId,
        as_of: date,
        limit: Annotated[int, Query(ge=1, le=5000)] = 180,
    ) -> HistoricalBarsResponse:
        instrument = repository.get_instrument(symbol)
        if instrument is None:
            raise HTTPException(status_code=404, detail="Instrument not found.")
        if cash_workspace is not None:
            return HistoricalBarsResponse(**cash_workspace.history(instrument, as_of, limit))
        if upstox_history is not None:
            return HistoricalBarsResponse(**upstox_history.history(instrument, as_of, limit))
        return HistoricalBarsResponse(**repository.historical_bars(symbol, as_of, limit))

    @app.get("/api/instruments", response_model=InstrumentPage)
    def instruments(
        query: str = "",
        exact: bool = False,
        kind: Literal["cash", "index", "option", "future"] | None = None,
        exchange: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        cursor: str | None = None,
    ) -> InstrumentPage:
        try:
            if exact:
                from dataclasses import asdict

                match = repository.get_instrument(query)
                items = (
                    [asdict(match)]
                    if match
                    and (not kind or match.kind == kind)
                    and (not exchange or match.exchange == exchange)
                    else []
                )
                return InstrumentPage(items=items, next_cursor=None)
            items, next_cursor = repository.search_instruments(
                query=query,
                kind=kind,
                exchange=exchange,
                limit=limit,
                cursor=cursor,
            )
        except ValueError as error:
            raise HTTPException(status_code=400, detail=str(error)) from error
        return InstrumentPage(items=items, next_cursor=next_cursor)

    @app.get("/api/research/{symbol}", response_model=ResearchResponse)
    def research(symbol: InstrumentId, as_of: date) -> ResearchResponse:
        if repository.get_instrument(symbol) is None:
            raise HTTPException(status_code=404, detail="Instrument not found.")

        base: _ResearchFields = {
            "data_mode": getattr(repository, "data_mode", None)
            or (
                "historical"
                if repository.public_history
                or upstox_history is not None
                or os.getenv("ALPHASENTRY_BARS_PATH")
                else "synthetic"
            ),
            "as_of": as_of,
            "dataset_id": repository.dataset_id,
            "experiment_id": repository.research_experiment_id,
            "model_id": repository.model_id,
            "score_semantics": (
                "Probability of positive next-session net return; not confidence or advice."
            ),
            "assumptions": getattr(
                repository,
                "research_assumptions",
                [
                    "Signal formed after session close.",
                    "Entry is next verified exchange-session open.",
                    "Unavailable results are never replaced with generated values.",
                ],
            ),
        }
        if repository.dataset_id is None:
            return ResearchResponse(
                **base,
                status="unavailable",
                prediction=None,
                symbol=symbol,
                unavailable_reason=getattr(
                    repository,
                    "research_unavailable_reason",
                    "No validated daily dataset is configured.",
                ),
            )
        if repository.model_id is None or repository.research_experiment_id is None:
            return ResearchResponse(
                **base,
                status="unavailable",
                prediction=None,
                symbol=symbol,
                unavailable_reason="No saved model experiment is configured.",
            )

        artifact = repository.load_experiment(repository.research_experiment_id)
        if artifact is None:
            return ResearchResponse(
                **base,
                status="unavailable",
                prediction=None,
                symbol=symbol,
                unavailable_reason="Configured experiment artifact is missing.",
            )
        try:
            identity = _artifact_identity(artifact["manifest"], repository.research_experiment_id)
        except (KeyError, TypeError, ValueError):
            return ResearchResponse(
                **base,
                status="unavailable",
                prediction=None,
                symbol=symbol,
                unavailable_reason="Artifact provenance is missing or inconsistent.",
            )
        base.update(identity)
        if (
            repository.dataset_id != identity["dataset_id"]
            or repository.model_id != identity["model_id"]
        ):
            return ResearchResponse(
                **base,
                status="unavailable",
                prediction=None,
                symbol=symbol,
                unavailable_reason="Configured identity does not match the experiment artifact.",
            )
        prediction = next(
            (
                row
                for row in artifact["predictions"]
                if row.get("symbol") == symbol and row.get("session", "")[:10] == as_of.isoformat()
            ),
            None,
        )
        if prediction is None:
            return ResearchResponse(
                **base,
                status="unavailable",
                prediction=None,
                symbol=symbol,
                unavailable_reason="No out-of-sample prediction exists for this symbol/date.",
            )
        try:
            probability = float(prediction["probability"])
            if not math.isfinite(probability) or not 0 <= probability <= 1:
                raise ValueError("invalid probability")
        except (KeyError, TypeError, ValueError):
            return ResearchResponse(
                **base,
                status="unavailable",
                prediction=None,
                symbol=symbol,
                unavailable_reason="Saved probability is invalid.",
            )
        return ResearchResponse(
            **base,
            status="available",
            prediction=probability,
            symbol=symbol,
            unavailable_reason=None,
        )

    @app.get(
        "/api/experiments/{experiment_id}",
        response_model=ExperimentResponse,
    )
    def experiment(experiment_id: ExperimentId) -> ExperimentResponse:
        artifact = repository.load_experiment(experiment_id)
        if artifact is None:
            raise HTTPException(status_code=404, detail="Experiment not found.")
        manifest = artifact["manifest"]
        try:
            identity = _artifact_identity(manifest, experiment_id)
        except (KeyError, TypeError, ValueError) as error:
            raise HTTPException(
                status_code=422, detail="Artifact provenance is missing or inconsistent."
            ) from error
        metrics = artifact["metrics"]
        data = manifest.get("data", {})
        assumptions = [
            value
            for value in (
                metrics.get("liquidity_assumption"),
                metrics.get("capacity_assumption"),
                metrics.get("adjustment_limit"),
            )
            if value
        ]
        return ExperimentResponse(
            **identity,
            as_of=date.fromisoformat(data["coverage_end"]),
            score_semantics="Saved out-of-sample experiment metrics; not a live forecast.",
            assumptions=assumptions,
            unavailable_reason=None,
            manifest=manifest,
            metrics=metrics,
        )

    @app.post("/api/options/value", response_model=OptionValueResponse)
    def option_value(request: OptionValueRequest) -> OptionValueResponse:
        valuation = price_european(
            request.spot,
            request.strike,
            request.years,
            request.volatility,
            request.option_type,
            request.rate,
        )
        return OptionValueResponse(
            **_option_provenance(request.as_of, "black-scholes-v1"),
            valuation=OptionValuationPayload(**valuation.__dict__),
        )

    @app.post("/api/options/chain", response_model=OptionChainResponse)
    def option_chain(request: OptionChainRequest) -> OptionChainResponse:
        instrument = repository.get_instrument(request.instrument)
        if instrument is None:
            raise HTTPException(status_code=404, detail="Instrument not found.")
        if instrument.kind in ("option", "future"):
            exchange = "BSE" if instrument.exchange == "BFO" else "NSE"
            underlying = f"{exchange}:{instrument.underlying}"
        else:
            underlying = instrument.id
        contracts = repository.option_contracts(underlying)
        expiries = sorted(
            {
                date.fromisoformat(item.expiry)
                for item in contracts
                if item.expiry and date.fromisoformat(item.expiry) >= request.as_of
            }
        )
        expiry = request.expiry or (
            date.fromisoformat(instrument.expiry)
            if instrument.expiry
            else (expiries[0] if expiries else None)
        )
        # The local option catalog validates that option types are CE or PE.
        eligible = [
            (strike, cast(OptionType, item.option_type), lot_size, item.id)
            for item in contracts
            if expiry
            and expiry >= request.as_of
            and item.expiry == expiry.isoformat()
            and (strike := item.strike)
            and (lot_size := item.lot_size)
            and strike > 0
            and lot_size > 0
        ]
        strikes = sorted({strike for strike, _, _, _ in eligible})
        nearest = set(sorted(strikes, key=lambda strike: abs(strike - request.spot))[:9])
        values = [
            ModelContract(
                id=identifier,
                strike=strike,
                lot_size=lot_size,
                option_type=option_type,
                valuation=OptionValuationPayload(
                    **price_european(
                        request.spot,
                        strike,
                        (expiry - request.as_of).days / 365,
                        request.volatility,
                        option_type,
                        request.rate,
                    ).__dict__
                ),
            )
            for strike, option_type, lot_size, identifier in sorted(
                eligible, key=lambda item: (item[0], item[1])
            )
            if expiry is not None and strike in nearest
        ]
        provenance = _option_provenance(request.as_of, "black-scholes-v1")
        provenance["assumptions"].extend(
            [
                "Local metadata snapshot, not a historical or live option chain.",
                "At most nine nearest strikes to the assumed spot are displayed.",
            ]
        )
        if not values:
            provenance["unavailable_reason"] = (
                "No matching listed contracts for this underlying and valuation expiry."
            )
        return OptionChainResponse(
            **provenance,
            underlying=underlying,
            expiry=expiry,
            expiries=expiries,
            total_strikes=len(strikes),
            contracts=values,
        )

    @app.post("/api/options/payoff", response_model=OptionPayoffResponse)
    def option_payoff(request: OptionPayoffRequest) -> OptionPayoffResponse:
        legs = [OptionLeg(**leg.model_dump()) for leg in request.legs]
        try:
            payoff = expiry_payoff(legs, request.underlying_price)
            bounds = strategy_bounds(legs)
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        return OptionPayoffResponse(
            **_option_provenance(request.as_of, "expiry-payoff-v1"),
            payoff=payoff,
            bounds=StrategyBoundsPayload(**bounds.__dict__),
            curve=[
                PayoffPoint(price=point, payoff=expiry_payoff(legs, point))
                for point in sorted(
                    {
                        *[leg.strike for leg in legs],
                        *bounds.breakevens,
                        request.underlying_price,
                        max(0, min(leg.strike for leg in legs) * 0.8),
                        max(
                            max(leg.strike for leg in legs),
                            request.underlying_price,
                            *bounds.breakevens,
                        )
                        * 1.2,
                    }
                )
            ],
        )

    return app


def _option_provenance(as_of: date, model_id: str) -> dict[str, Any]:
    return {
        "data_mode": "synthetic",
        "as_of": as_of,
        "dataset_id": None,
        "experiment_id": None,
        "model_id": model_id,
        "score_semantics": "Deterministic model value, not a market quote.",
        "assumptions": [
            "European exercise.",
            "No dividends.",
            "Supplied volatility and rate.",
            "Payoff excludes transaction costs.",
        ],
        "unavailable_reason": None,
    }


def _artifact_identity(manifest: dict[str, Any], identifier: str) -> _AnalyticalIdentity:
    if not isinstance(manifest, dict) or any(
        not isinstance(manifest.get(key), dict) for key in ("data", "config", "hashes")
    ):
        raise ValueError("artifact provenance must contain data, config and hashes objects")
    data = manifest["data"]
    mode = data.get("data_mode")
    digest = data["sha256"]
    model = manifest["config"]["model_kind"]
    if (
        mode not in ("synthetic", "historical", "live")
        or not isinstance(digest, str)
        or not re.fullmatch(r"[0-9a-fA-F]{64}", digest)
        or manifest["hashes"]["data_sha256"] != digest
        or manifest["experiment_id"] != identifier
        or not isinstance(model, str)
        or not model.strip()
        or date.fromisoformat(data["coverage_start"]) > date.fromisoformat(data["coverage_end"])
    ):
        raise ValueError("inconsistent artifact identity")
    return {"data_mode": mode, "dataset_id": digest, "model_id": model, "experiment_id": identifier}


app: FastAPI = create_app()
