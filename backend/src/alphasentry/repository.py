"""Local read-only repository for metadata and experiment artifacts."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import os
import re
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from alphasentry.data import DatasetManifest, parse_manifest, validate_daily_bars
from alphasentry.market_data import fetch_history, yahoo_symbol


def _catalog_identity(exchange: str, symbol: str, venues: tuple[str, ...]) -> str:
    if (
        exchange not in venues
        or not isinstance(symbol, str)
        or not re.fullmatch(r"\S+(?: +\S+)*", symbol)
    ):
        raise ValueError("Catalog instrument needs a valid exchange and symbol.")
    return f"{exchange}:{symbol}"


@dataclass(frozen=True)
class InstrumentRecord:
    id: str
    exchange: str
    symbol: str
    name: str
    kind: str
    underlying: str | None = None
    expiry: str | None = None
    strike: float | None = None
    lot_size: int | None = None
    option_type: str | None = None


class LocalRepository:
    def __init__(
        self,
        catalog_path: Path,
        artifacts_directory: Path,
        dataset_id: str | None = None,
        model_id: str | None = None,
        research_experiment_id: str | None = None,
        public_history: bool = False,
        catalog_snapshot: bytes | None = None,
    ) -> None:
        self.public_history = public_history
        self.cache_directory = artifacts_directory.parent / "market-cache"
        self.catalog_path = catalog_path
        self._pinned_catalog = catalog_snapshot
        self.artifacts_directory = artifacts_directory
        self.dataset_id = dataset_id
        self.model_id = model_id
        self.research_experiment_id = research_experiment_id
        self._instruments: list[InstrumentRecord] | None = None
        self._local_cache: tuple[tuple, DatasetManifest, pd.DataFrame] | None = None

    def _catalog_bytes(self) -> bytes:
        if self._pinned_catalog is not None:
            return self._pinned_catalog
        return self.catalog_path.read_bytes()

    def catalog_status(self) -> dict[str, Any]:
        payload = json.loads(self._catalog_bytes().decode("utf-8"))
        counts = {kind: 0 for kind in ("cash", "index", "option", "future")}
        for instrument in self._catalog():
            counts[instrument.kind] += 1
        return {
            "catalog_count": sum(counts.values()),
            "counts": counts,
            "catalog_as_of": payload.get("meta", {}).get("retrievedAt"),
            "history_configured": self.public_history
            or bool(os.getenv("ALPHASENTRY_BARS_PATH") and os.getenv("ALPHASENTRY_MANIFEST_PATH")),
            "live_connected": False,
        }

    @staticmethod
    def _empty_history(symbol: str, as_of: date) -> dict[str, Any]:
        return {
            "status": "unavailable",
            "data_mode": "historical",
            "symbol": symbol,
            "as_of": as_of,
            "last_session": None,
            "bars": [],
            "source": None,
            "licence_notes": None,
            "price_adjustment": None,
            "sha256": None,
            "unavailable_reason": "Historical bars are not configured.",
        }

    def _public_bars(self, symbol: str, mapped: str, as_of: date, limit: int) -> dict[str, Any]:
        result = self._empty_history(symbol, as_of)
        try:
            history = fetch_history(mapped, self.cache_directory)
            rows = [row for row in history["bars"] if row["session"] <= as_of.isoformat()][-limit:]
            result.update(
                {
                    key: history[key]
                    for key in (
                        "source",
                        "sha256",
                        "price_adjustment",
                        "licence_notes",
                        "retrieved_at",
                    )
                }
            )
            result["warnings"] = [
                "Private historical research, not a live feed.",
                "Today's partial daily candle is excluded.",
                "Calendar and corporate-action policy are not independently certified.",
            ]
            if not rows:
                result["unavailable_reason"] = (
                    "No finalized provider history on or before this cutoff."
                )
                return result
            result.update(
                status="available",
                unavailable_reason=None,
                last_session=rows[-1]["session"],
                bars=[
                    {
                        "time": int(
                            datetime.fromisoformat(row["session"]).replace(tzinfo=UTC).timestamp()
                        ),
                        **{key: row[key] for key in ("open", "high", "low", "close", "volume")},
                    }
                    for row in rows
                ],
            )
        except (ValueError, OSError) as error:
            result["unavailable_reason"] = (
                str(error)
                if isinstance(error, ValueError)
                else "Local market cache cannot be read or written."
            )
        return result

    def public_reference_bars(self, as_of: date, limit: int) -> dict[str, Any]:
        if not self.public_history:
            return self._empty_history("NSE:NIFTY 50", as_of)
        return self._public_bars("NSE:NIFTY 50", "^NSEI", as_of, limit)

    def historical_bars(self, symbol: str, as_of: date, limit: int) -> dict[str, Any]:
        result = self._empty_history(symbol, as_of)
        bars_path = os.getenv("ALPHASENTRY_BARS_PATH")
        manifest_path = os.getenv("ALPHASENTRY_MANIFEST_PATH")
        if not bars_path and not manifest_path and self.public_history:
            record = self.get_instrument(symbol)
            mapped = yahoo_symbol(symbol, record.kind) if record else None
            if mapped is None:
                result["unavailable_reason"] = (
                    "Real contract/venue history is not connected. Import permitted historical "
                    "data; no underlying or model prices substituted."
                )
                return result
            return self._public_bars(symbol, mapped, as_of, limit)
        if not bars_path or not manifest_path:
            return result
        try:
            manifest, frame = self.load_local_history()
        except (OSError, ValueError, TypeError, AttributeError, OverflowError) as error:
            # OS paths are operator details, never browser-visible error content.
            reason = (
                "Configured local data files cannot be read."
                if isinstance(error, OSError)
                else str(error)
            )
            result["unavailable_reason"] = f"Historical data rejected: {reason}"
            return result
        result.update(
            source=manifest.source,
            licence_notes=manifest.licence_notes,
            price_adjustment=manifest.price_adjustment,
            sha256=manifest.sha256,
        )
        selected = frame.loc[
            (frame["symbol"] == symbol) & (frame["session"].dt.date <= as_of)
        ].tail(limit)
        if selected.empty:
            result["unavailable_reason"] = (
                "No historical bars for this instrument on or before the cutoff."
            )
            return result
        result.update(
            status="available",
            unavailable_reason=None,
            last_session=selected["session"].iloc[-1].date(),
            bars=[
                {
                    "time": int(row.session.timestamp()),
                    "open": row.open,
                    "high": row.high,
                    "low": row.low,
                    "close": row.close,
                    "volume": row.volume,
                }
                for row in selected.itertuples()
            ],
        )
        return result

    def load_local_history(
        self,
        *,
        bars_path: str | Path | None = None,
        manifest_path: str | Path | None = None,
    ) -> tuple[DatasetManifest, pd.DataFrame]:
        if bars_path is None and manifest_path is None:
            bars_path = os.getenv("ALPHASENTRY_BARS_PATH")
            manifest_path = os.getenv("ALPHASENTRY_MANIFEST_PATH")
        if not bars_path or not manifest_path:
            raise ValueError("Both local data and manifest paths are required.")
        bars_file, manifest_file = Path(bars_path), Path(manifest_path)
        try:
            with bars_file.open("rb") as source:
                bars_raw = source.read(64 * 1024 * 1024 + 1)
            if len(bars_raw) > 64 * 1024 * 1024:
                raise ValueError("Daily data exceeds the 64 MiB local-file limit.")
            manifest_raw = manifest_file.read_bytes()
            catalog_raw = self._catalog_bytes()
        except OSError:
            self._local_cache = None
            self._instruments = None
            raise
        files = (
            (bars_file, bars_raw),
            (manifest_file, manifest_raw),
            (self.catalog_path, catalog_raw),
        )
        key = tuple((str(path.resolve()), hashlib.sha256(raw).hexdigest()) for path, raw in files)
        cached = self._local_cache
        if cached is not None and cached[0] == key:
            return cached[1], cached[2]
        self._local_cache = None
        try:
            manifest, frame = self._load_local_history_uncached(bars_raw, manifest_raw, catalog_raw)
        except (OSError, ValueError, TypeError, AttributeError, OverflowError):
            self._instruments = None
            raise
        self._local_cache = (key, manifest, frame)
        return manifest, frame

    def _load_local_history_uncached(
        self,
        bars_raw: bytes,
        manifest_raw: bytes,
        catalog_raw: bytes,
    ) -> tuple[DatasetManifest, pd.DataFrame]:
        manifest = parse_manifest(manifest_raw)
        if manifest.data_mode != "historical":
            raise ValueError("The manifest must explicitly declare historical data.")
        if hashlib.sha256(bars_raw).hexdigest() != manifest.sha256.lower():
            raise ValueError("Daily data does not match the manifest SHA-256.")
        catalog = json.loads(catalog_raw)
        if not isinstance(catalog, dict):
            raise ValueError("Catalog must be a JSON object.")
        self._instruments = None
        instruments = {record.id: record for record in self._catalog(catalog)}
        option_ids = {record.id for record in instruments.values() if record.kind == "option"}
        frame = validate_daily_bars(
            pd.read_csv(io.BytesIO(bars_raw)), zero_price_symbols=option_ids
        )
        if frame.empty:
            raise ValueError("Daily data contains no rows.")
        if frame["session"].dt.tz is not None:
            raise ValueError("Daily sessions must be dates without timezones.")
        if (
            frame["session"].min().date() != manifest.coverage_start
            or frame["session"].max().date() != manifest.coverage_end
        ):
            raise ValueError("Daily data coverage does not match the manifest.")
        unknown = set(frame["symbol"]) - instruments.keys()
        if unknown:
            raise ValueError(
                "Daily data contains symbols missing from the catalog: "
                + ", ".join(sorted(unknown)[:8])
            )
        expiries = {
            record.id: pd.Timestamp(record.expiry)
            for record in instruments.values()
            if record.expiry is not None
        }
        expired = frame["session"] > pd.to_datetime(frame["symbol"].map(expiries))
        if expired.any():
            raise ValueError("Daily data contains contract bars after recorded expiry.")
        return manifest, frame

    def search_instruments(
        self,
        query: str = "",
        kind: str | None = None,
        exchange: str | None = None,
        limit: int = 25,
        cursor: str | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        if cursor is None:
            offset = 0
        elif cursor.isdigit():
            offset = int(cursor)
        else:
            raise ValueError("cursor must be a nonnegative integer offset")

        query_key = query.strip().casefold()
        exchange_key = exchange.upper() if exchange else None
        matches = []
        for instrument in self._catalog():
            if kind and instrument.kind != kind:
                continue
            if exchange_key and instrument.exchange != exchange_key:
                continue
            haystack = " ".join(
                filter(
                    None,
                    (
                        instrument.id,
                        instrument.symbol,
                        instrument.name,
                        instrument.underlying,
                    ),
                )
            ).casefold()
            if query_key and query_key not in haystack:
                continue
            matches.append(instrument)

        page = matches[offset : offset + limit]
        next_offset = offset + len(page)
        next_cursor = str(next_offset) if next_offset < len(matches) else None
        return [asdict(item) for item in page], next_cursor

    def get_instrument(self, identifier: str) -> InstrumentRecord | None:
        return next(
            (instrument for instrument in self._catalog() if instrument.id == identifier),
            None,
        )

    def option_contracts(self, underlying: str) -> list[InstrumentRecord]:
        exchange, symbol = underlying.split(":", 1)
        derivative_exchange = {"NSE": "NFO", "BSE": "BFO"}.get(exchange)
        return [
            instrument
            for instrument in self._catalog()
            if instrument.kind == "option"
            and instrument.exchange == derivative_exchange
            and instrument.underlying == symbol
        ]

    def load_experiment(self, identifier: str) -> dict[str, Any] | None:
        directory = self.artifacts_directory / identifier
        manifest_path = directory / "manifest.json"
        metrics_path = directory / "metrics.json"
        if not manifest_path.is_file() or not metrics_path.is_file():
            return None
        result = {
            "manifest": json.loads(manifest_path.read_text(encoding="utf-8")),
            "metrics": json.loads(metrics_path.read_text(encoding="utf-8")),
            "predictions": [],
        }
        predictions_path = directory / "predictions.csv"
        if predictions_path.is_file():
            with predictions_path.open("r", encoding="utf-8", newline="") as source:
                result["predictions"] = list(csv.DictReader(source))
        return result

    def _catalog(self, payload: dict | None = None) -> list[InstrumentRecord]:
        if payload is not None or self._instruments is None:
            if payload is None:
                payload = json.loads(self._catalog_bytes().decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("Catalog must be a JSON object.")
            for section, width in (("cash", 3), ("indices", 3), ("derivatives", 7)):
                rows = payload.get(section, [])
                if not isinstance(rows, list) or any(
                    not isinstance(row, list) or len(row) != width for row in rows
                ):
                    raise ValueError(f"Catalog {section} rows must have exactly {width} fields.")
            instruments = []
            for exchange, symbol, name in payload.get("cash", []):
                if not isinstance(name, str):
                    raise ValueError("Catalog display names must be strings.")
                instruments.append(
                    InstrumentRecord(
                        id=_catalog_identity(exchange, symbol, ("NSE", "BSE")),
                        exchange=exchange,
                        symbol=symbol,
                        name=name,
                        kind="cash",
                    )
                )
            for exchange, symbol, name in payload.get("indices", []):
                if not isinstance(name, str):
                    raise ValueError("Catalog display names must be strings.")
                instruments.append(
                    InstrumentRecord(
                        id=_catalog_identity(exchange, symbol, ("NSE", "BSE")),
                        exchange=exchange,
                        symbol=symbol,
                        name=name,
                        kind="index",
                    )
                )
            for (
                exchange,
                symbol,
                underlying,
                expiry,
                strike,
                lot_size,
                instrument_type,
            ) in payload.get("derivatives", []):
                identifier = _catalog_identity(exchange, symbol, ("NFO", "BFO"))
                if instrument_type not in ("CE", "PE", "FUT"):
                    raise ValueError("Catalog derivative type must be CE, PE, or FUT.")
                _catalog_identity("NSE", underlying, ("NSE",))
                if not isinstance(expiry, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", expiry):
                    raise ValueError("Catalog expiry must be a YYYY-MM-DD date.")
                date.fromisoformat(expiry)
                if not isinstance(lot_size, (int, float)) or isinstance(lot_size, bool):
                    raise ValueError("Catalog lot size must be a positive integer.")
                lot = float(lot_size)
                if not math.isfinite(lot) or lot <= 0 or not lot.is_integer():
                    raise ValueError("Catalog lot size must be a positive integer.")
                if (
                    not isinstance(strike, (int, float))
                    or isinstance(strike, bool)
                    or not math.isfinite(strike)
                ):
                    raise ValueError("Catalog strike must be a finite JSON number.")
                option = instrument_type in ("CE", "PE")
                if (option and strike <= 0) or (not option and strike != 0):
                    raise ValueError(
                        "Catalog strike must be positive for options and zero for futures."
                    )
                instruments.append(
                    InstrumentRecord(
                        id=identifier,
                        exchange=exchange,
                        symbol=symbol,
                        name=symbol,
                        kind="option" if option else "future",
                        underlying=underlying,
                        expiry=expiry,
                        strike=float(strike) if option else None,
                        lot_size=int(lot),
                        option_type=instrument_type if option else None,
                    )
                )
            if len({record.id for record in instruments}) != len(instruments):
                raise ValueError("Catalog contains duplicate instrument IDs.")
            self._instruments = instruments
        return self._instruments
