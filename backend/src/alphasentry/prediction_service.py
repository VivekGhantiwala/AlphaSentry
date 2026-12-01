"""Bounded local refresh orchestration for real-data research and outcome tracking."""

from __future__ import annotations

import json
import os
import re
import threading
from datetime import UTC, date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import cast

import pandas as pd

from alphasentry.cash_inputs import verified_open
from alphasentry.market_data import IST
from alphasentry.predictions import (
    PredictionStore,
    TradeOutcome,
    digest,
    long_return,
    train_candidate,
    validate_reference_calendar,
)
from alphasentry.risk import ATR_MULTIPLIERS

DEFAULT_UNIVERSE = ["NSE:INFY", "NSE:TCS", "NSE:RELIANCE", "NSE:HDFCBANK", "NSE:ICICIBANK"]
COSTS = {"cash": 20.0, "future": 10.0, "option": 100.0}
_UNIVERSE_PATTERN = re.compile(r"NSE:[A-Z0-9&._-]+\Z")


def prediction_universe() -> list[str]:
    """Return the explicit research universe, overridable for imported corpora."""
    configured = os.getenv("ALPHASENTRY_UNIVERSE", "").strip()
    if not configured:
        return list(DEFAULT_UNIVERSE)
    symbols = []
    for part in configured.split(","):
        symbol = part.strip().upper()
        if not symbol:
            continue
        if not _UNIVERSE_PATTERN.fullmatch(symbol):
            raise ValueError(f"Unsupported research universe symbol: {part.strip()}")
        if symbol not in symbols:
            symbols.append(symbol)
    if not symbols:
        raise ValueError("ALPHASENTRY_UNIVERSE contains no usable symbols.")
    if len(symbols) > 8:
        raise ValueError("ALPHASENTRY_UNIVERSE accepts at most eight symbols.")
    return symbols


def count_forward_outcomes(
    forecasts: list[dict],
    outcomes: list[dict],
    kind: str,
    cost_bps: float,
    *,
    horizon_sessions: int = 1,
) -> int:
    eligible = {
        row["id"]: row
        for row in forecasts
        if row["kind"] == kind
        and row["cost_bps"] == cost_bps
        and row.get("target_session")
        and row.get("horizon_sessions", 1) == horizon_sessions
    }
    latest: dict[str, dict[str, object]] = {}
    for row in outcomes:
        latest.setdefault(row["prediction_id"], row)
    opportunities = set()
    for identifier, row in latest.items():
        forecast = eligible.get(identifier)
        if forecast and row.get("forward", False) and row.get("status") == "observed":
            opportunities.add(
                (
                    forecast["symbol"],
                    kind,
                    forecast["as_of"],
                    forecast["target_session"],
                    cost_bps,
                    horizon_sessions,
                )
            )
    return len(opportunities)


def promotion_verdict(metrics: dict, *, calendar_verified: bool, forward_count: int) -> str:
    eligible = (
        calendar_verified and forward_count >= 100 and metrics.get("missing_selected_outcomes") == 0
    )
    if not eligible:
        return "research_only"
    brier = metrics.get("brier_score")
    baseline_brier = metrics.get("prevalence_brier")
    precision = metrics.get("precision_at_k")
    baseline_precision = metrics.get("prior_return_precision_at_k")
    double_cost_return = metrics.get("double_cost_mean_return")
    if (
        brier is None
        or baseline_brier is None
        or precision is None
        or baseline_precision is None
        or double_cost_return is None
    ):
        return "research_only"
    return (
        "review_eligible"
        if brier < baseline_brier and precision > baseline_precision and double_cost_return > 0
        else "rejected"
    )


def reconcile_observed_calendar(bars: pd.DataFrame, sessions: list):
    present = bars.session.dt.date.isin(sessions)
    outside = bars.loc[~present]
    flat = outside[["open", "high", "low", "close"]].nunique(axis=1).eq(1)
    if not (flat & outside.volume.eq(0)).all():
        raise ValueError(
            "Traded data is missing from the reference calendar; "
            "provide a verified calendar rather than guessing."
        )
    excluded = sorted(set(outside.session.dt.date.astype(str)))
    return bars.loc[present].reset_index(drop=True), excluded


class PredictionService:
    def __init__(
        self,
        repository,
        *,
        cash_workspace=None,
        selected_symbol=None,
        store_path=None,
        basis_id=None,
        research_cutoff=None,
    ):
        self.repository = repository
        self._store = None
        self.cash_workspace = cash_workspace
        self.selected_symbol = selected_symbol
        self.basis_id = basis_id
        self.research_cutoff = research_cutoff
        self.store_path = store_path
        self._lock = cash_workspace.prediction_lock if cash_workspace else threading.Lock()

    @property
    def store(self):
        if self._store is None:
            self._store = PredictionStore(
                self.store_path
                or self.repository.artifacts_directory.parent / "predictions.sqlite3"
            )
        return self._store

    def snapshot(self):
        state = self.store.snapshot()
        state["schedule"] = state["metadata"].pop("_schedule", {"enabled": False})
        state["running"] = self._lock.locked()
        if not state["running"]:
            for entry in state["metadata"].values():
                if isinstance(entry, dict) and entry.get("status") == "running":
                    entry["status"] = "interrupted"
        return state

    def configure_schedule(self, enabled: bool):
        if self.cash_workspace:
            raise ValueError("Scheduled research is disabled for this profile.")
        schedule = self.snapshot()["schedule"]
        self.store.set_metadata("_schedule", {**schedule, "enabled": enabled})
        return self.snapshot()

    def run_scheduled(self, *, now: datetime | None = None):
        if self.cash_workspace:
            return
        now = now or datetime.now(UTC)
        local = now.astimezone(IST)
        snapshot = self.snapshot()
        schedule = snapshot["schedule"]
        day = local.date().isoformat()
        if (
            not schedule.get("enabled")
            or self._lock.locked()
            or (local.hour == 0 and local.minute < 30)
            or schedule.get("last_attempt_date") == day
        ):
            return
        self.store.set_metadata("_schedule", {**schedule, "last_attempt_date": day})
        for kind in COSTS:
            for horizon in ATR_MULTIPLIERS:
                key = kind if horizon == 1 else f"{kind}:{horizon}"
                metadata = snapshot["metadata"].get(key, {})
                symbols = metadata.get("symbols")
                if (kind != "cash" or horizon != 1) and not symbols:
                    continue
                try:
                    if horizon == 1:
                        self.refresh(kind, symbols)
                    else:
                        self.refresh(kind, symbols, horizon_sessions=horizon)
                except (ValueError, OSError, RuntimeError):
                    continue  # Failure is recorded; no retry burst.

    def refresh(self, kind: str, symbols: list[str] | None = None, *, horizon_sessions: int = 1):
        if self.cash_workspace and (kind != "cash" or symbols != [self.selected_symbol]):
            raise ValueError("Only the selected NSE cash stock can be refreshed.")
        if kind not in COSTS:
            raise ValueError("Unsupported prediction asset type.")
        if type(horizon_sessions) is not int or horizon_sessions not in ATR_MULTIPLIERS:
            raise ValueError("Supported horizons are 1, 5 and 21 reference sessions.")
        key = kind if horizon_sessions == 1 else f"{kind}:{horizon_sessions}"
        if symbols is None:
            symbols = prediction_universe() if kind == "cash" else []
        symbols = sorted(set(symbols))
        if len(symbols) > 8:
            raise ValueError(
                "At most eight instruments per explicit refresh; requests run sequentially."
            )
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("A research refresh is already running.")
        try:
            self._refresh(kind, symbols, horizon_sessions=horizon_sessions)
        except Exception as error:
            metadata = self.store.snapshot()["metadata"].get(key, {})
            self.store.set_metadata(
                key,
                {
                    **metadata,
                    "status": "error",
                    "errors": [
                        "Configured local research files cannot be accessed."
                        if isinstance(error, OSError)
                        else str(error)
                    ],
                    "updated_at": datetime.now(UTC).isoformat(),
                },
            )
            raise
        finally:
            self._lock.release()
        return self.snapshot()

    def _refresh(self, kind: str, symbols: list[str], *, horizon_sessions: int = 1):
        key = kind if horizon_sessions == 1 else f"{kind}:{horizon_sessions}"
        metadata = self.store.snapshot()["metadata"].get(key, {})
        self.store.set_metadata(
            key,
            {
                **metadata,
                "status": "running",
                "symbols": symbols,
                "horizon_sessions": horizon_sessions,
                "updated_at": datetime.now(UTC).isoformat(),
            },
        )
        today = datetime.now(IST).date()
        cutoff = today - timedelta(days=1)
        if self.cash_workspace and self.research_cutoff:
            cutoff = min(cutoff, self.research_cutoff)
        configured_calendar = None
        calendar_verified = False
        calendar_source = None
        if self.cash_workspace:
            configured_calendar = self.cash_workspace.calendar()
            calendar_verified = True
            calendar_source = "Operator-verified reference calendar for selected cash study"
        calendar_path = None if self.cash_workspace else os.getenv("ALPHASENTRY_CALENDAR_PATH")
        if calendar_path:
            configured_calendar = json.loads(Path(calendar_path).read_text(encoding="utf-8"))
            if (
                not isinstance(configured_calendar, dict)
                or not isinstance(configured_calendar.get("source"), str)
                or not configured_calendar["source"].strip()
                or configured_calendar.get("verified") is not True
                or not isinstance(configured_calendar.get("sessions"), list)
            ):
                raise ValueError(
                    "Configured calendar needs a source and explicit verification record."
                )
            calendar_verified = True
            calendar_source = configured_calendar["source"]
        local_bundle = (
            self.repository.load_local_history()
            if not self.cash_workspace
            and os.getenv("ALPHASENTRY_BARS_PATH")
            and os.getenv("ALPHASENTRY_MANIFEST_PATH")
            else None
        )
        frames = []
        sources = []
        errors = []
        for symbol in symbols:
            record = self.repository.get_instrument(symbol)
            if record is None or record.kind != kind:
                errors.append(f"{symbol}: not a catalog {kind} instrument.")
                continue
            if local_bundle:
                manifest, all_bars = local_bundle
                frame = all_bars.loc[
                    all_bars.symbol.eq(symbol) & all_bars.session.dt.date.le(cutoff)
                ].copy()
                if frame.empty:
                    errors.append(f"{symbol}: no real rows before the cutoff.")
                    continue
                source = manifest.source
                last_session = frame.session.max().date().isoformat()
            else:
                history = (
                    self.cash_workspace.history(record, cutoff, 400)
                    if self.cash_workspace
                    else self.repository.historical_bars(symbol, cutoff, 2000)
                )
                if history["status"] != "available":
                    errors.append(f"{symbol}: {history['unavailable_reason']}")
                    continue
                frame = pd.DataFrame(history["bars"])
                frame["session"] = (
                    pd.to_datetime(frame.pop("time"), unit="s", utc=True)
                    .dt.tz_localize(None)
                    .dt.normalize()
                )
                frame["symbol"] = symbol
                source = history["source"]
                last_session = str(history["last_session"])
            if self.cash_workspace:
                verified_basis = self.cash_workspace.policy(
                    symbol,
                    frame.session.iloc[0].date(),
                    frame.session.iloc[-1].date(),
                    history["sha256"] if self.cash_workspace.basis == "adjusted_bundle" else None,
                )
                if verified_basis != self.basis_id:
                    raise ValueError("Price-basis policy changed. Start a new selected study.")
            frames.append(frame)
            sources.append(
                {
                    "symbol": symbol,
                    "source": source,
                    "last_session": last_session,
                    "input_hash": digest(frame.to_json(date_format="iso")),
                }
            )
        observed_calendar_bars = None
        if local_bundle:
            identifiers = {item.id for item in self.repository._catalog() if item.kind == kind}
            observed_calendar_bars = local_bundle[1].loc[
                local_bundle[1].symbol.isin(identifiers)
                & local_bundle[1].session.dt.date.le(cutoff)
            ]
        if not frames:
            if observed_calendar_bars is not None and not observed_calendar_bars.empty:
                sessions = (
                    configured_calendar["sessions"]
                    if configured_calendar is not None
                    else list(
                        pd.DatetimeIndex(observed_calendar_bars.session.unique()).sort_values().date
                    )
                )
                observation_as_of = pd.to_datetime(observed_calendar_bars.session).max().date()
                self._settle(
                    observed_calendar_bars,
                    sessions,
                    kind,
                    calendar_verified,
                    observation_as_of=observation_as_of,
                    complete_kind=True,
                )
            message = (
                "Connect permitted real contract history and select a contract before refreshing."
                if kind != "cash"
                else "No usable real equity history. Check provider status and retry "
                "after its cooldown."
            )
            metadata = self.store.snapshot()["metadata"].get(key, {})
            self.store.set_metadata(
                key,
                {
                    **metadata,
                    "status": "unavailable",
                    "errors": errors or [message],
                    "sources": sources,
                    "updated_at": datetime.now(UTC).isoformat(),
                    "gainers": [],
                },
            )
            return self.snapshot()
        bars = (
            pd.concat(frames, ignore_index=True)
            .sort_values(["session", "symbol"])
            .reset_index(drop=True)
        )
        observed_calendar_bars = (
            observed_calendar_bars if observed_calendar_bars is not None else bars
        )
        if local_bundle and kind != "cash":
            # Pool expired and active contracts; a short-lived contract lacks training history.
            bars = observed_calendar_bars.copy()
        observation_as_of = pd.to_datetime(observed_calendar_bars.session).max().date()
        missing_latest = False
        if self.cash_workspace and configured_calendar is not None:
            calendar_dates = [date.fromisoformat(d) for d in configured_calendar["sessions"]]
            past = [d for d in calendar_dates if d <= cutoff]
            missing_latest = not past or observation_as_of != past[-1]
            if not past or calendar_dates[-1] < cutoff:
                raise ValueError(
                    "Latest reference candle or calendar coverage missing; no forecast issued."
                )
        reference_sessions = None
        if self.repository.public_history and not local_bundle:
            reference = self.repository.public_reference_bars(cutoff, 2000)
            if reference["status"] != "available":
                raise ValueError(
                    "Reference-market history is unavailable; no weekday calendar substituted."
                )
            reference_sessions = list(
                pd.to_datetime([row["time"] for row in reference["bars"]], unit="s", utc=True).date
            )
            observation_as_of = max(reference_sessions)
        if configured_calendar is not None:
            sessions = configured_calendar[
                "sessions"
            ]  # Preserve times/timezones so validation can reject them, not normalize them away.
        elif reference_sessions is not None:
            sessions = reference_sessions
            bars, excluded = reconcile_observed_calendar(bars, sessions)
            calendar_source = (
                "Observed NIFTY 50 sessions; not an independently verified exchange calendar."
            )
            if excluded:
                calendar_source += (
                    " Flat zero-volume rows outside the reference were excluded: "
                    + ", ".join(excluded)
                )
        else:
            sessions = list(
                pd.DatetimeIndex(observed_calendar_bars.session.unique()).sort_values().date
            )
            calendar_source = (
                "Observed dataset sessions; not an independently verified exchange calendar."
            )
        calendar_index = validate_reference_calendar(bars, sessions)
        calendar_sessions = [value.date().isoformat() for value in calendar_index]
        calendar_snapshot = {
            "source": calendar_source,
            "verified": calendar_verified,
            "sessions": calendar_sessions,
        }
        if self.cash_workspace and configured_calendar is not None:
            calendar_snapshot["reference_source_digest"] = digest(configured_calendar["source"])
        calendar_id = digest(calendar_snapshot)
        settlement_bars = observed_calendar_bars if local_bundle else bars
        self._settle(
            settlement_bars,
            sessions,
            kind,
            calendar_verified,
            observation_as_of=observation_as_of,
            complete_kind=bool(local_bundle),
        )
        if missing_latest:
            raise ValueError("Latest reference candle missing; no new forecast issued.")
        expiries = {
            item.id: item.expiry
            for item in self.repository._catalog()
            if item.kind in ("option", "future")
        }
        result = train_candidate(
            bars,
            sessions,
            cost_bps=COSTS[kind],
            kind=kind,
            expiries=expiries,
            horizon_sessions=horizon_sessions,
            observation_as_of=observation_as_of,
        )
        forecasts = [row for row in result.pop("forecasts") if row["symbol"] in symbols]
        if not forecasts:
            raise ValueError(
                "Selected contracts have no eligible history at the latest dataset session; "
                "no stale contract forecast substituted."
            )
        if self.cash_workspace:
            profile = {
                "source_profile": "upstox-research",
                "basis": self.cash_workspace.basis,
                "basis_id": self.basis_id,
                "instrument_key": self.cash_workspace.keys[symbols[0][4:]],
                "input_hash": sources[0]["input_hash"],
                "source_digest": history["sha256"],
            }
            result["model_record"].update(profile)
            for forecast in forecasts:
                forecast.update(profile)
            sources[0].update(profile)
        result["model_record"]["calendar_id"] = calendar_id
        result["model_id"] = digest(result["model_record"])[:24]
        for forecast in forecasts:
            forecast["model_id"] = result["model_id"]
        result["calendar_snapshot"] = calendar_snapshot
        result["kind"] = kind
        result["calendar_verified"] = calendar_verified
        result["calendar_source"] = calendar_source
        outcomes = self.store.snapshot()["outcomes"]
        forward_count = count_forward_outcomes(
            self.store.all_predictions(),
            outcomes,
            kind,
            COSTS[kind],
            horizon_sessions=horizon_sessions,
        )
        result["promotion"] = promotion_verdict(
            result["metrics"], calendar_verified=calendar_verified, forward_count=forward_count
        )
        result["status"] = "research_only"
        result["limitations"] = [
            "Research forecasts, not validated trade recommendations.",
            "Current-universe and provider adjustment limitations apply.",
            "Costs are declared research assumptions, not a broker fee statement.",
            "Promotion requires independent forward evidence and a reviewed risk budget.",
        ]
        self.store.save_model(result)
        input_hash = digest(sorted(sources, key=lambda row: row["symbol"]))
        next_sessions = dict(
            zip(
                calendar_sessions[:-horizon_sessions],
                calendar_sessions[horizon_sessions:],
                strict=False,
            )
        )
        entry_sessions = dict(pairwise(calendar_sessions))
        forecast_ids = []
        for forecast in forecasts:
            forecast_ids.append(
                self.store.record(
                    {
                        **forecast,
                        "source_hash": input_hash,
                        "calendar_verified": calendar_verified,
                        "calendar_id": calendar_id,
                        "target_session": next_sessions.get(forecast["as_of"]),
                        "entry_session": entry_sessions.get(forecast["as_of"]),
                        "target_rule": (
                            f"fixed session if known; otherwise session {horizon_sessions} "
                            "from the once-bound next-reference entry"
                        ),
                        "horizon": (
                            f"next reference-session open to session {horizon_sessions} close"
                        ),
                        "return_basis": "premium" if kind == "option" else "notional",
                        "status": "research_only",
                        "expiry": expiries.get(forecast["symbol"]),
                    }
                )
            )
        self.store.set_metadata(
            key,
            {
                "status": "ready",
                "as_of": result["as_of"],
                "model_id": result["model_id"],
                "forecast_ids": forecast_ids,
                "sources": sources,
                "errors": errors,
                "horizon_sessions": horizon_sessions,
                "calendar_verified": calendar_verified,
                "calendar_source": calendar_source,
                "symbols": symbols,
                "requested_count": len(symbols),
                "covered_count": len(forecasts),
                "training_instrument_count": int(bars.symbol.nunique()),
                "updated_at": datetime.now(UTC).isoformat(),
                "gainers": [
                    {"symbol": row["symbol"], "change_percent": row["previous_return"] * 100}
                    for row in sorted(
                        forecasts, key=lambda row: row["previous_return"], reverse=True
                    )
                ],
            },
        )
        return self.snapshot()

    def _settle(
        self,
        bars: pd.DataFrame,
        sessions: list,
        kind: str,
        calendar_verified: bool,
        *,
        observation_as_of=None,
        complete_kind: bool = False,
    ):
        dates = list(validate_reference_calendar(bars, sessions).date)
        positions = {session: index for index, session in enumerate(dates)}
        closed_cutoff = datetime.now(IST).date() - timedelta(days=1)
        latest = min(
            pd.Timestamp(observation_as_of).date() if observation_as_of is not None else dates[-1],
            closed_cutoff,
        )
        symbols = set(bars.symbol)
        # Both history paths supply timestamp sessions and numeric OHLCV scalars.
        observations = {
            (row.symbol, cast(pd.Timestamp, row.session).date()): row for row in bars.itertuples()
        }
        cash_ref = self.cash_workspace.calendar() if self.cash_workspace else None
        for forecast in self.store.all_predictions():
            if (
                forecast["kind"] != kind
                or not forecast.get("calendar_id")
                or (not complete_kind and forecast["symbol"] not in symbols)
            ):
                continue
            horizon = forecast.get("horizon_sessions", 1)
            signal = pd.Timestamp(forecast["as_of"]).date()
            frozen_target = forecast.get("target_session") or forecast.get(
                "resolved_target_session"
            )
            entry = forecast.get("entry_session") or forecast.get("resolved_entry_session")
            if not entry and horizon == 1:
                entry = frozen_target
            if entry:
                entry = pd.Timestamp(entry).date()
            else:
                index = positions.get(signal)
                entry = dates[index + 1] if index is not None and index + 1 < len(dates) else None
            if entry is None or entry > latest:
                continue
            if self.cash_workspace and entry < bars.session.min().date():
                continue
            self.store.bind_entry(forecast["id"], entry.isoformat())
            target: date | None
            if frozen_target:
                target = pd.Timestamp(frozen_target).date()
            else:
                index = positions.get(entry)
                target = (
                    dates[index + horizon - 1]
                    if index is not None and index + horizon - 1 < len(dates)
                    else None
                )
            if target is None or target > latest:
                continue
            opened = observations.get((forecast["symbol"], entry))
            closed = observations.get((forecast["symbol"], target))
            expiry = forecast.get("expiry")
            outcome: TradeOutcome
            if (
                opened is None
                or closed is None
                or (expiry and target > pd.Timestamp(expiry).date())
            ):
                outcome = {"status": "missing", "net_return": None, "source_hash": "missing"}
            else:
                if cast(float, closed.volume) <= 0 or (
                    kind == "option" and closed.close == 0 and expiry != target.isoformat()
                ):
                    outcome = {"status": "missing", "net_return": None}
                else:
                    outcome = long_return(
                        cast(float, opened.open),
                        cast(float, closed.close),
                        cast(float, opened.volume),
                        kind=kind,
                        cost_bps=forecast["cost_bps"],
                    )
                outcome["source_hash"] = digest(
                    [
                        entry.isoformat(),
                        target.isoformat(),
                        opened.open,
                        opened.volume,
                        closed.close,
                        closed.volume,
                    ]
                )
            issued = datetime.fromisoformat(forecast["issued_at"])
            open_at = (
                verified_open(cash_ref, entry.isoformat())
                if cash_ref is not None
                else datetime(entry.year, entry.month, entry.day, 9, 15, tzinfo=IST)
            )
            known_entry = forecast.get("entry_session") or (
                forecast.get("target_session") if horizon == 1 else None
            )
            forward = (
                bool(known_entry and forecast.get("target_session"))
                and calendar_verified
                and forecast.get("calendar_verified", False)
                and open_at is not None
                and issued < open_at
            )
            net_return = outcome["net_return"]
            self.store.settle(
                forecast["id"],
                {
                    **outcome,
                    "session": target.isoformat(),
                    "entry_session": entry.isoformat(),
                    "horizon_sessions": horizon,
                    "forward": forward,
                    "mistake": (forecast["probability"] >= 0.5) != (net_return > 0)
                    if net_return is not None
                    else None,
                    "brier_error": (forecast["probability"] - int(net_return > 0)) ** 2
                    if net_return is not None
                    else None,
                    "timing": "forward"
                    if forward
                    else "late-issued or unverified calendar; not forward evidence",
                },
            )


if __name__ == "__main__":
    import argparse

    from alphasentry.api import app

    parser = argparse.ArgumentParser(
        description="Refresh real research forecasts and settle matured outcomes; no orders."
    )
    parser.add_argument("--kind", choices=list(COSTS), default="cash")
    parser.add_argument("--symbols", nargs="*")
    parser.add_argument("--horizon", type=int, choices=list(ATR_MULTIPLIERS), default=1)
    args = parser.parse_args()
    state = app.state.prediction_service.refresh(
        args.kind, args.symbols, horizon_sessions=args.horizon
    )
    key = args.kind if args.horizon == 1 else f"{args.kind}:{args.horizon}"
    print(json.dumps(state["metadata"].get(key, {}), indent=2))
