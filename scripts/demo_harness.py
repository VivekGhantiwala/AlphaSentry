from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import UTC, date
from pathlib import Path
from uuid import uuid4

import pandas as pd
import uvicorn
from alphasentry.api import create_app
from alphasentry.data import validate_daily_bars
from alphasentry.predictions import digest, train_candidate
from alphasentry.repository import LocalRepository
from fastapi import Request

from scripts.generate_demo_fixture import SOURCE, generate_demo_fixture


@dataclass(frozen=True)
class DemoBundle:
    directory: Path
    bars: Path
    catalog: Path
    provenance: dict[str, object]


class DemoRepository(LocalRepository):
    def __init__(self, bundle: DemoBundle) -> None:
        super().__init__(bundle.catalog, bundle.directory / "state" / "experiments")
        self.bundle = bundle
        self.data_mode = "synthetic"
        self.research_assumptions = [
            "Signal formed after each generated session close.",
            "Generated weekday calendar is not exchange-certified.",
            "Unavailable results are never replaced with generated values.",
        ]
        self.research_unavailable_reason = (
            "Offline demo uses generated pipeline forecasts in Prediction; "
            "no market experiment is claimed here."
        )
        self.frame = validate_daily_bars(pd.read_csv(bundle.bars))

    def catalog_status(self) -> dict:
        return {**super().catalog_status(), "history_configured": True, "live_connected": False}

    def historical_bars(self, symbol: str, as_of: date, limit: int) -> dict:
        selected = self.frame.loc[
            self.frame.symbol.eq(symbol) & self.frame.session.dt.date.le(as_of)
        ].tail(limit)
        if selected.empty:
            return {
                "status": "unavailable",
                "data_mode": "synthetic",
                "symbol": symbol,
                "as_of": as_of,
                "last_session": None,
                "retrieved_at": None,
                "bars": [],
                "source": SOURCE,
                "licence_notes": "Independently generated fixture; no vendor data.",
                "price_adjustment": "Not applicable",
                "sha256": self.bundle.provenance["bars_sha256"],
                "warnings": ["DEMO DATA — synthetic; not market evidence."],
                "unavailable_reason": "No generated demo bars on or before this cutoff.",
            }
        return {
            "status": "available",
            "data_mode": "synthetic",
            "symbol": symbol,
            "as_of": as_of,
            "last_session": selected.session.iloc[-1].date(),
            "retrieved_at": None,
            "bars": [
                {
                    "time": int(row.session.replace(tzinfo=UTC).timestamp()),
                    "open": row.open,
                    "high": row.high,
                    "low": row.low,
                    "close": row.close,
                    "volume": row.volume,
                }
                for row in selected.itertuples()
            ],
            "source": SOURCE,
            "licence_notes": "Independently generated fixture; no vendor data.",
            "price_adjustment": "Not applicable",
            "sha256": self.bundle.provenance["bars_sha256"],
            "warnings": ["DEMO DATA — synthetic; not market evidence."],
            "unavailable_reason": None,
        }


class DemoPredictionService:
    def __init__(self, repository: DemoRepository) -> None:
        candidate = train_candidate(
            repository.frame,
            sorted(repository.frame.session.dt.date.unique()),
            cost_bps=20.0,
        )
        source_hash = str(repository.bundle.provenance["bars_sha256"])
        issued_at = "2026-10-01T00:00:00+00:00"
        forecasts = []
        for row in candidate["forecasts"]:
            payload = {
                **row,
                "source_hash": source_hash,
                "calendar_verified": False,
                "calendar_id": None,
                "entry_session": None,
                "target_session": None,
                "target_rule": "Generated weekday sequence; target not exchange-certified.",
                "status": "research_only",
            }
            forecasts.append({**payload, "id": digest(payload)[:32], "issued_at": issued_at})
        model = {
            "horizon_sessions": 1,
            "model_id": candidate["model_id"],
            "kind": "cash",
            "status": "research_only",
            "as_of": candidate["as_of"],
            "train_end": candidate["train_end"],
            "validation_start": candidate["validation_start"],
            "test_start": candidate["test_start"],
            "metrics": candidate["metrics"],
            "calendar_verified": False,
            "calendar_source": "Generated weekdays; not an exchange calendar",
            "promotion": "research_only",
            "limitations": repository.bundle.provenance["limitations"],
            "created_at": issued_at,
        }
        changes = (
            repository.frame.sort_values(["symbol", "session"]).groupby("symbol").close.pct_change()
        )
        latest = (
            repository.frame.assign(change=changes).sort_values("session").groupby("symbol").tail(1)
        )
        self._predictions = {row["id"]: row for row in forecasts}
        self._snapshot = {
            "schedule": {"enabled": False},
            "predictions": forecasts,
            "outcomes": [],
            "models": [model],
            "running": False,
            "metadata": {
                "cash": {
                    "status": "ready",
                    "as_of": candidate["as_of"],
                    "model_id": candidate["model_id"],
                    "forecast_ids": [row["id"] for row in forecasts],
                    "covered_count": len(forecasts),
                    "requested_count": len(forecasts),
                    "calendar_verified": False,
                    "gainers": [
                        {"symbol": row.symbol, "change_percent": float(row.change * 100)}
                        for row in latest.sort_values("change", ascending=False).itertuples()
                    ],
                }
            },
        }
        self.store = self

    def snapshot(self) -> dict:
        return self._snapshot

    def run_scheduled(self) -> None:
        return None

    def configure_schedule(self, enabled: bool) -> dict:
        if enabled:
            raise ValueError("Daily refresh is disabled in offline demo mode.")
        return self.snapshot()

    def refresh(self, *_args, **_kwargs) -> dict:
        return self.snapshot()

    def get_prediction(self, identifier: str) -> dict | None:
        return self._predictions.get(identifier)


class DemoContextService:
    def __init__(self, repository: DemoRepository) -> None:
        self.repository = repository

    def inspect(self, symbol: str, as_of: date) -> dict:
        record = self.repository.get_instrument(symbol)
        if record is None or record.kind != "cash":
            raise ValueError("Select a demo stock identity.")
        reason = "External fundamentals and news are disabled in offline demo mode."
        return {
            "symbol": symbol,
            "company": record.name,
            "requested_as_of": as_of.isoformat(),
            "price_as_of": None,
            "technical": {"status": "unavailable", "reason": reason, "source": SOURCE},
            "fundamentals": {
                "status": "unavailable",
                "reason": reason,
                "source": "Not requested",
                "valuation": {"pe": None, "market_cap": None, "reason": reason},
            },
            "news": {"status": "unavailable", "reason": reason, "source": "Not requested"},
            "warnings": ["Offline demo: no external provider request is made."],
        }


def prepare_demo(directory: Path, seed: int = 20261120) -> DemoBundle:
    provenance = generate_demo_fixture(directory, seed)
    return DemoBundle(directory, directory / "bars.csv", directory / "catalog.json", provenance)


def build_demo_app(bundle: DemoBundle, *, run_id: str | None = None):
    run_id = run_id or uuid4().hex
    repository = DemoRepository(bundle)
    app = create_app(
        repository,
        prediction_service=DemoPredictionService(repository),
        stock_context_service=DemoContextService(repository),
        run_scheduler=False,
    )
    prefix = f"/__demo_api/{run_id}"

    @app.get("/__demo_api/identity", include_in_schema=False)
    def demo_identity():
        return {"profile": "synthetic-demo", "run_id": run_id}

    @app.middleware("http")
    async def scoped_demo_api(request: Request, call_next):
        path = request.scope["path"]
        if path.startswith(prefix + "/api/"):
            request.scope["path"] = path[len(prefix) :]
            raw = request.scope.get("raw_path", b"")
            request.scope["raw_path"] = raw.removeprefix(prefix.encode("ascii"))
        return await call_next(request)

    return app


def main() -> None:
    parser = argparse.ArgumentParser(description="Run AlphaSentry's offline synthetic demo API.")
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--run-id")
    parser.add_argument("--seed", type=int, default=20261120)
    arguments = parser.parse_args()
    uvicorn.run(
        build_demo_app(prepare_demo(arguments.state_dir, arguments.seed), run_id=arguments.run_id),
        host=arguments.host,
        port=arguments.port,
    )


if __name__ == "__main__":
    main()
