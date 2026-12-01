"""Read frozen per-stock evidence; never initialize a store or rescore a model."""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from .cash_inputs import verified_open


def journal_path(home: Path, basis: str, basis_id: str, symbol: str, key: str) -> Path:
    identity = hashlib.sha256(f"{basis}|{basis_id}|{symbol}|{key}".encode()).hexdigest()
    return home / "forecasts" / identity / "predictions.sqlite3"


def _instant(value: str) -> str | None:
    stamp = datetime.fromisoformat(value)
    return (
        stamp.astimezone(UTC).isoformat(timespec="microseconds")
        if stamp.utcoffset() is not None
        else None
    )


def review_journal(
    path: Path,
    symbol: str,
    key: str,
    basis: str,
    basis_id: str,
    session: str,
    ref: dict,
    *,
    known_at: datetime,
) -> dict:
    result = dict(
        symbol=symbol,
        session=session,
        known_at=known_at.isoformat(),
        status="no_forecast",
        opportunities=0,
        forward_scored=0,
        net_return=None,
        issued_at=None,
        probability=None,
        model_id=None,
    )
    if not path.is_file():
        return result
    sessions = ref["sessions"]
    prior = dict(zip(sessions[1:], sessions, strict=False))
    selected: dict = {}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.create_function("instant", 1, _instant, deterministic=True)
        # Earliest eligible issuance wins; the choice must not depend on its outcome.
        for row in db.execute(
            "SELECT id,issued_at,payload FROM forecasts WHERE instant(issued_at)<=instant(?) "
            "ORDER BY instant(issued_at), id",
            (known_at.isoformat(),),
        ):
            f = json.loads(row["payload"])
            target = f.get("target_session")
            entry = f.get("entry_session")
            if (
                f.get("kind") != "cash"
                or f.get("symbol") != symbol
                or f.get("instrument_key") != key
                or f.get("basis") != basis
                or f.get("basis_id") != basis_id
                or f.get("source_profile") != "upstox-research"
                or f.get("horizon_sessions", 1) != 1
                or f.get("cost_bps") != 20
                or target not in prior
                or target > session
                or f.get("as_of") != prior[target]
                or entry != target
                or target in selected
            ):
                continue
            issued = datetime.fromisoformat(row["issued_at"])
            opened = verified_open(ref, target)
            status = "unverified_open"
            if (
                opened is not None
                and issued.utcoffset() is not None
                and f.get("calendar_verified") is True
            ):
                status = "late" if issued >= opened else "pending"
            observation = db.execute(
                "SELECT payload FROM outcomes WHERE prediction_id=? "
                "AND instant(observed_at)<=instant(?) "
                "ORDER BY instant(observed_at) DESC,rowid DESC LIMIT 1",
                (row["id"], known_at.isoformat()),
            ).fetchone()
            net = None
            if observation and status == "pending":
                o = json.loads(observation[0])
                r = o.get("net_return")
                if (
                    o.get("session") != target
                    or o.get("entry_session") != entry
                    or o.get("horizon_sessions", 1) != 1
                    or o.get("forward") is not True
                ):
                    status = "unverified_outcome"
                elif o.get("status") == "observed" and type(r) in (int, float) and math.isfinite(r):
                    status = "observed"
                    net = r
                else:
                    status = "missing"
            selected[target] = dict(
                status=status,
                net_return=net,
                issued_at=row["issued_at"],
                model_id=f.get("model_id"),
                probability=f.get("probability"),
            )
    result.update(selected.get(session, {}))
    result["opportunities"] = len(selected)
    result["forward_scored"] = sum(v["status"] == "observed" for v in selected.values())
    return result
