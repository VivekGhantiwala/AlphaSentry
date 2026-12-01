"""Opt-in, selected-stock daily research. Never enables Yahoo/NSE or a scheduler."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future
from copy import deepcopy
from datetime import UTC, date, datetime, timedelta
from datetime import time as wall_time
from typing import Any, Literal

import pandas as pd
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import cash_capture
from .cash_inputs import (
    catalog,
    close_snapshot,
    local_catalyst,
    positive,
    private_home,
    read_object,
    reference,
)
from .cash_review import journal_path, review_journal
from .intelligence_api import AnalysisResponse, Candle, IndicatorNote, IndicatorPoint
from .intelligence_contracts import DISCLAIMER, IST
from .move_explainer import calculate_decomposition
from .prediction_service import PredictionService
from .repository import InstrumentRecord, LocalRepository
from .technical import analyze_technical, calculate_indicators, indicator_coverage
from .upstox import UpstoxHistory

_BAD_INPUT = (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError)


class ObservedMove(BaseModel):
    intraday_pct: float
    opening_gap_pct: float | None = None
    move_pct: float | None = None
    previous_session: date | None = None
    market_contribution: float | None = None
    sector_contribution: float | None = None
    residual: float | None = None
    n_observations: int = 0
    note: str
    catalysts: str = "News and filings not checked; no cause established."


class Coverage(BaseModel):
    observed: int
    minimum: int
    state: Literal["ready", "warming_up", "missing_after_warmup"]


class DailyStudy(BaseModel):
    first_session: date
    coverage: dict[str, Coverage]
    symbol: str
    name: str
    as_of: date
    last_session: date
    retrieved_at: str | None
    source: str
    price_adjustment: str
    basis: Literal["provider_reported", "adjusted_bundle"]
    sha256: str
    bars: list[Candle]
    indicators: dict[str, list[IndicatorPoint]]
    indicator_notes: dict[str, IndicatorNote]
    adjusted_analysis: AnalysisResponse | None
    why: ObservedMove
    notes: list[str]
    disclaimer: str


class MinuteBar(Candle):
    forming: bool


class MinuteSnapshot(BaseModel):
    symbol: str
    session: date
    source: str
    retrieved_at: datetime
    stale: bool
    bars: list[MinuteBar]


class CapturePreview(BaseModel):
    session: date
    previous_session: date
    members: int
    mapped: int
    max_requests: int
    preview_id: str


class CaptureRequest(BaseModel):
    as_of: date
    preview_id: str


class CaptureResult(BaseModel):
    session: date
    ranked: int
    unranked: int
    skipped_legs: int
    received: int


class JournalReview(BaseModel):
    symbol: str
    session: date
    known_at: datetime
    status: str
    opportunities: int
    forward_scored: int
    issued_at: str | None
    model_id: str | None
    net_return: float | None
    probability: float | None
    context: str = "No archived context checked."


class CloseMove(BaseModel):
    symbol: str
    previous_close: float
    close: float
    volume: int
    change_pct: float


class CloseRanking(BaseModel):
    archived: bool
    universe: str
    session: date
    previous_session: date
    source: str
    membership_source: str
    snapshot_id: str
    membership_id: str
    basis: str
    covered: int
    members: int
    gainers: list[CloseMove]
    losers: list[CloseMove]
    advances: int
    declines: int
    unchanged: int


def frame_of(symbol: str, reply: dict) -> pd.DataFrame:
    if reply["status"] != "available" or not reply["bars"]:
        raise ValueError(reply.get("unavailable_reason") or "No completed daily candles available.")
    frame = pd.DataFrame(reply["bars"])
    frame["session"] = (
        pd.to_datetime(frame.pop("time"), unit="s", utc=True).dt.tz_localize(None).dt.normalize()
    )
    frame["symbol"] = symbol
    return frame


class CashWorkspace:
    def __init__(self):
        self.home = private_home()
        try:
            payload, self.keys = catalog(self.home)
            self.meta = payload["meta"]
        except _BAD_INPUT:
            self.meta = {}
            self.keys = {}
            payload = {}
        self.repository = LocalRepository(
            self.home / "catalog.json",
            self.home / "research" / "experiments",
            public_history=False,
            catalog_snapshot=json.dumps(
                {"meta": self.meta, "cash": payload.get("cash", [])}
            ).encode(),
        )
        self.adapter = UpstoxHistory(self.keys)
        basis = os.getenv("ALPHASENTRY_UPSTOX_BASIS", "provider_reported")
        if basis not in ("provider_reported", "adjusted_bundle"):
            raise ValueError("Unsupported Upstox research price basis.")
        self.basis: Literal["provider_reported", "adjusted_bundle"] = (
            "adjusted_bundle" if basis == "adjusted_bundle" else "provider_reported"
        )
        self.lock = threading.RLock()
        self.last_reads: OrderedDict[str, tuple[str, str | None]] = OrderedDict()
        self.prediction_lock = threading.Lock()
        self.cache: OrderedDict[tuple, tuple[float, dict]] = OrderedDict()
        self.inflight: dict[tuple, Future[dict]] = {}

    def record(self, symbol: str) -> InstrumentRecord:
        item = self.repository.get_instrument(symbol)
        if (
            item is None
            or item.kind != "cash"
            or item.exchange != "NSE"
            or item.symbol not in self.keys
        ):
            raise ValueError("Not an eligible instrument in the installed NSE cash master.")
        return item

    def status(self, symbol=None):
        if not self.keys:
            raise ValueError(
                "Cash catalog missing or invalid. Run the local Upstox research setup and restart."
            )
        with self.lock:
            state, last = self.last_reads.get(
                symbol,
                (
                    "mapped_not_checked"
                    if symbol and symbol.startswith("NSE:") and symbol[4:] in self.keys
                    else "unmapped",
                    None,
                ),
            )
        return dict(
            selected_history_state=state if symbol else None,
            selected_last_session=last,
            catalog_count=len(self.keys),
            counts={"cash": len(self.keys), "index": 0, "option": 0, "future": 0},
            catalog_as_of=self.meta.get("retrievedAt"),
            history_configured=self.adapter.configured
            if self.basis == "provider_reported"
            else all(
                (self.home / name).is_file()
                for name in ("adjusted.csv", "adjusted-manifest.json", "research-policy.json")
            ),
            live_connected=False,
            source_profile="upstox-research",
            research_basis=self.basis,
            mapped_cash=len(self.keys),
            catalog_note="Catalog membership does not confirm available history.",
            snapshot_configured=(self.home / "movers.json").is_file(),
            forecast_inputs_configured=all(
                (self.home / name).is_file() for name in ("reference.json", "research-policy.json")
            ),
        )

    def policy(self, symbol, start=None, end=None, bundle_hash=None):
        try:
            policy = read_object(self.home / "research-policy.json")
            check = policy["checks"][symbol]
            item = self.record(symbol)
            if (
                policy.get("private_use_permitted") is not True
                or policy.get("source_kind") != self.basis
                or not isinstance(policy.get("basis_id"), str)
                or not policy["basis_id"].strip()
                or check["instrument_key"] != self.keys[item.symbol]
                or not isinstance(check["split_bonus_evidence"], str)
                or not check["split_bonus_evidence"].strip()
                or check.get("consistent_ohlc") is not True
            ):
                raise ValueError
            lo, hi = (date.fromisoformat(check[k]) for k in ("from", "through"))
            if (
                lo > hi
                or (start and lo > start)
                or (end and hi < end)
                or (bundle_hash and check.get("bundle_sha256") != bundle_hash)
            ):
                raise ValueError
            return policy["basis_id"]
        except _BAD_INPUT as exc:
            raise ValueError(
                "Research policy must verify permitted use and OHLC basis for this window."
            ) from exc

    def calendar(self):
        try:
            return reference(self.home)
        except _BAD_INPUT as exc:
            raise ValueError(
                "An operator-verified reference calendar is required for forecasts."
            ) from exc

    def _adjusted(self, item, end, limit):
        try:
            manifest, all_bars = self.repository.load_local_history(
                bars_path=self.home / "adjusted.csv",
                manifest_path=self.home / "adjusted-manifest.json",
            )
            if manifest.price_adjustment != "split_bonus_adjusted_ohlc":
                raise ValueError("Incompatible adjusted bundle basis.")
            frame = all_bars.loc[
                (all_bars.symbol == item.id) & (all_bars.session.dt.date <= end)
            ].tail(limit)
            if frame.empty:
                raise ValueError
            self.policy(
                item.id,
                frame.session.iloc[0].date(),
                frame.session.iloc[-1].date(),
                manifest.sha256,
            )
            bars = [
                dict(
                    time=int(r.session.replace(tzinfo=UTC).timestamp()),
                    open=r.open,
                    high=r.high,
                    low=r.low,
                    close=r.close,
                    volume=r.volume,
                )
                for r in frame.itertuples()
            ]
            return dict(
                status="available",
                data_mode="historical",
                symbol=item.id,
                as_of=end,
                last_session=frame.session.iloc[-1].date(),
                retrieved_at=manifest.retrieved_at.isoformat(),
                bars=bars,
                source="Operator-verified adjusted daily bundle",
                price_adjustment="Operator-verified split/bonus-adjusted OHLC",
                licence_notes="Private operator-supplied history.",
                sha256=manifest.sha256,
                unavailable_reason=None,
            )
        except _BAD_INPUT:
            return {
                **self.repository._empty_history(item.id, end),
                "unavailable_reason": "Adjusted history or its basis evidence unavailable.",
            }

    def history(self, item: InstrumentRecord, as_of: date, limit: int) -> dict[str, Any]:
        end = min(as_of, datetime.now(IST).date() - timedelta(days=1))
        window = max(400, limit)

        def observed(reply):
            if reply["status"] == "available":
                try:
                    dates = reference(self.home)["sessions"]
                except _BAD_INPUT:
                    dates = []
                if dates:
                    allowed = set(dates)
                    returned = (
                        datetime.fromtimestamp(bar["time"], UTC).date().isoformat()
                        for bar in reply["bars"]
                    )
                    if any(dates[0] <= d <= dates[-1] and d not in allowed for d in returned):
                        reply = {
                            **self.repository._empty_history(item.id, end),
                            "unavailable_reason": "Candle conflicts with reference calendar.",
                        }
            with self.lock:
                self.last_reads[item.id] = (
                    reply["status"] + "_on_last_read",
                    str(reply["last_session"]) if reply.get("last_session") else None,
                )
                self.last_reads.move_to_end(item.id)
                if len(self.last_reads) > 64:
                    self.last_reads.popitem(last=False)
            return {**reply, "as_of": as_of, "bars": deepcopy(reply["bars"][-limit:])}

        if self.basis == "adjusted_bundle":
            return observed(self._adjusted(item, end, limit))
        key = (self.keys.get(item.symbol), end, window)
        with self.lock:
            cached = self.cache.get(key)
            if cached and time.monotonic() - cached[0] < 60:
                return observed(cached[1])
            pending = self.inflight.get(key)
            owner = pending is None
            if pending is None:
                pending = Future()
                self.inflight[key] = pending
        if owner:
            try:
                result = self.adapter.history(item, end, window)
                if result["status"] == "available":
                    with self.lock:
                        self.cache[key] = (time.monotonic(), result)
                        self.cache.move_to_end(key)
                        if len(self.cache) > 8:
                            self.cache.popitem(last=False)
                pending.set_result(result)
            except Exception as exc:
                pending.set_exception(exc)
            finally:
                with self.lock:
                    self.inflight.pop(key, None)
        try:
            return observed(pending.result(timeout=15))
        except TimeoutError:
            return observed(
                {
                    **self.repository._empty_history(item.id, end),
                    "unavailable_reason": "Timed out waiting for the current daily read.",
                }
            )

    def observed(self, frame, ref, basis_id):
        last = frame.iloc[-1]
        session = last.session.date()
        out = ObservedMove(
            intraday_pct=(last.close / last.open - 1) * 100,
            note="Intraday comparison only. Comparable prior reference close not verified.",
        )
        if not ref:
            return out
        dates = ref["sessions"]
        stamp = session.isoformat()
        if stamp not in dates or dates.index(stamp) < 1 or len(frame) < 2:
            return out
        prev = dates[dates.index(stamp) - 1]
        out.catalysts = local_catalyst(
            self.home, str(last.symbol), date.fromisoformat(prev), session
        )
        if not basis_id or frame.session.iloc[-2].date().isoformat() != prev:
            return out
        out.opening_gap_pct = float((last.open / frame.close.iloc[-2] - 1) * 100)
        out.previous_session = date.fromisoformat(prev)
        out.move_pct = float((last.close / frame.close.iloc[-2] - 1) * 100)
        out.note = (
            "Observed change on aligned reference sessions; benchmark attribution unavailable."
        )
        if ref.get("basis_id") != basis_id or not isinstance(ref.get("nifty50_closes"), dict):
            return out

        def bench(values):
            return pd.DataFrame(
                [
                    {
                        "session": date.fromisoformat(d),
                        "close": values.get(d) if positive(values.get(d)) else float("nan"),
                    }
                    for d in dates
                    if d <= stamp
                ]
            )

        sector = None
        sectors = ref.get("sectors", {})
        info = sectors.get(str(last.symbol)) if isinstance(sectors, dict) else None
        if (
            isinstance(info, dict)
            and info.get("effective_session") == stamp
            and info.get("source")
            and isinstance(info.get("closes"), dict)
        ):
            sector = bench(info["closes"])
        parts = calculate_decomposition(
            frame, bench(ref["nifty50_closes"]), sector, session=session
        )
        if sector is not None and parts["model"] != "ols":
            sector = None
            parts = calculate_decomposition(
                frame, bench(ref["nifty50_closes"]), None, session=session
            )
        out.n_observations = parts["n_observations"]
        if parts["model"] == "ols":
            out.market_contribution = parts["market_contribution"]
            out.sector_contribution = parts["sector_contribution"] if sector is not None else None
            out.residual = parts["residual"]
            out.note = "Prior-session fit, percentage points; not a verified cause."
        return out

    def study(self, symbol, as_of, depth="standard"):
        item = self.record(symbol)
        reply = self.history(item, as_of, 1000 if depth == "extended" else 400)
        frame = frame_of(symbol, reply)
        session = frame.session.iloc[-1].date()
        try:
            ref = reference(self.home)
        except _BAD_INPUT:
            ref = None
        try:
            basis_id = self.policy(
                symbol,
                frame.session.iloc[0].date(),
                session,
                reply["sha256"] if self.basis == "adjusted_bundle" else None,
            )
        except ValueError:
            basis_id = None
        why = self.observed(frame, ref, basis_id)
        adjusted = None
        cutoff = min(as_of, datetime.now(IST).date() - timedelta(days=1))
        notes = ["Completed history, not a live quote. Missing sessions are not filled."]
        expected = (
            max((d for d in ref["sessions"] if d <= cutoff.isoformat()), default=None)
            if ref and ref["sessions"][-1] >= cutoff.isoformat()
            else None
        )
        if not expected:
            notes.append("Reference calendar does not establish the latest expected session.")
        elif expected != session.isoformat():
            notes.append(f"Reference session {expected} differs; history may be stale.")
        now = datetime.combine(cutoff + timedelta(days=1), wall_time(), IST)
        if self.basis == "adjusted_bundle":
            if basis_id is None:
                raise ValueError("Adjusted evidence changed during the study.")
            result = analyze_technical(frame, as_of=now, catalog_cash=True)
            result.update(
                name=item.name,
                data_sources=[reply["source"]],
                price_adjustment=reply["price_adjustment"],
                calendar_uncertain=expected is None,
                stale=expected != session.isoformat(),
                notes=["Operator-supplied adjusted bundle. Benchmark regime not inferred."],
                change_pct=why.move_pct,
            )
            result["change_note"] = {
                "reason": "aligned_reference"
                if why.move_pct is not None
                else "reference_unavailable",
                "calendar_verified": why.move_pct is not None,
            }
            adjusted = AnalysisResponse(**result)
        indicators = calculate_indicators(frame, catalog_cash=True)
        return DailyStudy(
            first_session=frame.session.iloc[0].date(),
            coverage=indicator_coverage(indicators["indicators"]),
            symbol=symbol,
            name=item.name,
            as_of=as_of,
            last_session=session,
            retrieved_at=reply.get("retrieved_at"),
            source=reply["source"],
            price_adjustment=reply["price_adjustment"],
            basis=self.basis,
            sha256=reply["sha256"],
            bars=reply["bars"],
            **indicators,
            adjusted_analysis=adjusted,
            why=why,
            notes=notes,
            disclaimer=DISCLAIMER,
        )

    def _service(self, symbol, as_of=None):
        item = self.record(symbol)
        basis_id = self.policy(symbol)
        path = journal_path(self.home, self.basis, basis_id, item.id, self.keys[item.symbol])
        return PredictionService(
            self.repository,
            cash_workspace=self,
            selected_symbol=symbol,
            basis_id=basis_id,
            research_cutoff=as_of,
            store_path=path,
        )

    @staticmethod
    def empty():
        return dict(
            predictions=[],
            models=[],
            outcomes=[],
            metadata={},
            running=False,
            schedule={"enabled": False},
        )

    def snapshot(self, symbol=None):
        if not symbol:
            return self.empty()
        try:
            service = self._service(symbol)
        except ValueError:
            return self.empty()
        return service.snapshot() if service.store_path.is_file() else self.empty()

    def forecast(self, symbol, identifier):
        if not symbol:
            return None
        service = self._service(symbol)
        return service.store.get_prediction(identifier) if service.store_path.is_file() else None

    def refresh(self, kind, symbols=None, *, horizon_sessions=1, as_of=None):
        if kind != "cash" or not isinstance(symbols, list) or len(symbols) != 1:
            raise ValueError("Select exactly one NSE cash stock for manual research.")
        service = self._service(symbols[0], as_of)
        self.calendar()
        return service.refresh(kind, symbols, horizon_sessions=horizon_sessions)


def cash_router(workspace: CashWorkspace | None) -> APIRouter:
    router = APIRouter()

    @router.get("/api/cash/study/{symbol}", response_model=DailyStudy)
    def study(symbol: str, as_of: date, depth: Literal["standard", "extended"] = "standard"):
        if not workspace:
            raise HTTPException(503, "Enable the Upstox research profile for daily studies.")
        try:
            workspace.record(symbol)
        except ValueError:
            raise HTTPException(404, "Cash instrument not found.") from None
        try:
            return workspace.study(symbol, as_of, depth)
        except ValueError as exc:
            raise HTTPException(503, str(exc)) from None

    @router.get("/api/cash/minutes/{symbol}", response_model=MinuteSnapshot)
    def minutes(symbol: str, session: date):
        if workspace is None or workspace.basis != "provider_reported":
            raise HTTPException(503, "Provider-reported cash research profile required.")
        try:
            item = workspace.record(symbol)
            return workspace.adapter.minute_snapshot(item, session)
        except ValueError as exc:
            raise HTTPException(503, str(exc)) from None

    @router.get("/api/cash/close-capture", response_model=CapturePreview)
    def preview(as_of: date):
        if workspace is not None:
            try:
                return cash_capture.inputs(workspace, as_of)[2]
            except _BAD_INPUT:
                pass
        raise HTTPException(
            503,
            "Dated roster, basis, calendar and retention rights required. No quotes requested.",
        )

    @router.post("/api/cash/close-capture", response_model=CaptureResult)
    def capture(body: CaptureRequest):
        if workspace is not None:
            try:
                return cash_capture.capture(workspace, body.as_of, body.preview_id)
            except ValueError as exc:
                from .upstox import _Unavailable

                if isinstance(exc, _Unavailable):
                    raise HTTPException(503, str(exc)) from None
            except _BAD_INPUT:
                pass
        raise HTTPException(
            503,
            "Capture unavailable or preview changed. Review the private inputs and preview again.",
        )

    @router.get("/api/cash/review/{symbol}", response_model=JournalReview)
    def review(symbol: str, session: date, snapshot_id: str | None = None):
        if workspace is not None:
            try:
                ref = workspace.calendar()
                dates = ref["sessions"]
                d = session.isoformat()
                idx = dates.index(d)
                if idx < 1 or session >= datetime.now(IST).date():
                    raise ValueError
                context = local_catalyst(
                    workspace.home, symbol, date.fromisoformat(dates[idx - 1]), session
                )
                stamp = datetime.now(UTC)

                def unavailable(reason):
                    return JournalReview(
                        symbol=symbol,
                        session=session,
                        known_at=stamp,
                        status=reason,
                        context=context,
                        opportunities=0,
                        forward_scored=0,
                        issued_at=None,
                        model_id=None,
                        net_return=None,
                        probability=None,
                    )

                if snapshot_id is not None:
                    ranking = close_snapshot(workspace.home, session)
                    if ranking["snapshot_id"] != snapshot_id or ranking["session"] != d:
                        raise HTTPException(409, "Saved ranking changed; reopen Market Movers.")
                    row = next(
                        (
                            r
                            for r in ranking["gainers"] + ranking["losers"]
                            if r["symbol"] == symbol
                        ),
                        None,
                    )
                    if row is None:
                        raise HTTPException(404, "Stock is not in this ranked selection.")
                    basis, basis_id, key = (
                        ranking.get("source_kind"),
                        ranking["basis"],
                        row.get("instrument_key"),
                    )
                    if not key or basis not in ("provider_reported", "adjusted_bundle"):
                        return unavailable("unverified_snapshot_identity")
                    path = journal_path(workspace.home, basis, basis_id, symbol, key)
                else:
                    workspace.record(symbol)
                    try:
                        service = workspace._service(symbol)
                    except ValueError:
                        return unavailable("unverified_basis")
                    path, basis_id, key, basis = (
                        service.store_path,
                        service.basis_id,
                        workspace.keys[symbol[4:]],
                        workspace.basis,
                    )
                result = review_journal(path, symbol, key, basis, basis_id, d, ref, known_at=stamp)
                result["context"] = context
                return result
            except (*_BAD_INPUT, sqlite3.Error):
                pass
        raise HTTPException(
            503,
            "Dated reference sessions and matching journal required. No research started.",
        )

    @router.get("/api/cash/movers", response_model=CloseRanking)
    def movers():
        if not workspace:
            raise HTTPException(503, "Completed-session snapshot is not configured.")
        try:
            return close_snapshot(workspace.home, datetime.now(IST).date() - timedelta(days=1))
        except ValueError as exc:
            raise HTTPException(503, str(exc)) from None

    return router
