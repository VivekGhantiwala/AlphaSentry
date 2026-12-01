"""Read-only local market-data preflight; no provider requests or model/state writes."""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from alphasentry.market_data import IST
from alphasentry.predictions import validate_reference_calendar
from alphasentry.repository import LocalRepository


def inspect_local_data(
    repository: LocalRepository,
    *,
    bars_path: Path,
    manifest_path: Path,
    calendar_path: Path | None = None,
    now: datetime | None = None,
) -> dict:
    """Report structural input validity, not source rights or forecast eligibility."""
    now = now or datetime.now(UTC)
    if now.utcoffset() is None:
        raise ValueError("Preflight clock must include a UTC offset.")
    today = now.astimezone(IST).date()
    manifest, bars = repository.load_local_history(bars_path=bars_path, manifest_path=manifest_path)
    closed = bars.loc[bars.session.dt.date < today]
    last_session = closed.session.max().date().isoformat() if not closed.empty else None
    records = {item.id: item for item in repository._catalog()}
    assets = {}
    for kind in ("cash", "index", "future", "option"):
        identifiers = {key for key, record in records.items() if record.kind == kind}
        rows = closed.loc[closed.symbol.isin(identifiers)]
        imported = set(rows.symbol)
        assets[kind] = {
            "status": "closed_history_present" if imported else "no_closed_history",
            "bar_count": len(rows),
            "instrument_count": len(imported),
            "session_count": int(rows.session.nunique()),
            "last_session": rows.session.max().date().isoformat() if not rows.empty else None,
            "zero_volume_row_count": int(rows.volume.eq(0).sum()),
            "unexpired_contract_count": sum(
                expiry >= today.isoformat()
                for key in imported
                if (expiry := records[key].expiry) is not None
            ),
        }
    calendar: dict[str, str | int | None] = {
        "status": "unverified",
        "source": None,
        "next_session": None,
    }
    if calendar_path is not None:
        payload = json.loads(calendar_path.read_text(encoding="utf-8"))
        if (
            not isinstance(payload, dict)
            or not isinstance(payload.get("source"), str)
            or not payload["source"].strip()
            or payload.get("verified") is not True
            or not isinstance(payload.get("sessions"), list)
        ):
            raise ValueError("Configured calendar needs a source and explicit verification record.")
        sessions = validate_reference_calendar(bars, payload["sessions"])
        dates = [session.date().isoformat() for session in sessions]
        calendar = {
            "status": "operator_verified",
            "source": payload["source"],
            "session_count": len(dates),
            "next_session": next(
                (value for value in dates if last_session and value > last_session), None
            ),
        }
    return {
        "status": "inputs_valid" if not closed.empty else "needs_closed_history",
        "checked_at": now.isoformat(),
        "closed_before_ist": today.isoformat(),
        "source": manifest.source,
        "licence_notes": manifest.licence_notes,
        "price_adjustment": manifest.price_adjustment,
        "universe_policy": manifest.universe_policy,
        "sha256": manifest.sha256,
        "coverage_start": manifest.coverage_start.isoformat(),
        "coverage_end": manifest.coverage_end.isoformat(),
        "last_closed_session": last_session,
        "closed_row_count": len(closed),
        "excluded_nonfinal_row_count": len(bars) - len(closed),
        "assets": assets,
        "calendar": calendar,
        "training_checked": False,
        "forward_evidence_verified": False,
        "limitations": [
            "Input validity does not certify source permission, adjustment policy, "
            "or point-in-time universe.",
            "Calendar verification is the operator's declaration, not independent certification.",
            "No provider requests, training, forecasts, outcome settlement, "
            "or state writes were performed.",
            "Counts do not establish usable ML coverage; training needs at least 180 "
            "matured session dates after feature warmup.",
            "Contract-specific lot sizes are checked structurally; historical lot-size changes "
            "still need provenance.",
            "Futures use notional returns; options use premium returns, "
            "not account growth or returns on margin.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check permitted local daily data offline; no orders or forecasts."
    )
    parser.add_argument("--catalog", required=True, type=Path)
    parser.add_argument("--bars", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--calendar", type=Path)
    args = parser.parse_args(argv)
    try:
        repository = LocalRepository(
            args.catalog, args.catalog.parent / "experiments", public_history=False
        )
        report = inspect_local_data(
            repository,
            bars_path=args.bars,
            manifest_path=args.manifest,
            calendar_path=args.calendar,
        )
    except (OSError, ValueError, TypeError, OverflowError) as error:
        message = (
            "Configured local data files cannot be read."
            if isinstance(error, OSError)
            else str(error)
        )
        print(json.dumps({"status": "invalid", "error": message}))
        return 2
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "inputs_valid" else 1


if __name__ == "__main__":
    raise SystemExit(main())
