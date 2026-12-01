"""Bounded, operator-owned reference inputs for the opt-in cash workspace."""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import math
import os
import re
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

SYMBOL = re.compile(r"[A-Z0-9&._-]{1,64}\Z")
MAX_OBJECT = 16 * 1024 * 1024
MAX_MASTER = 32 * 1024 * 1024
MASTER_URL = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"


def private_home(path: Path | None = None) -> Path:
    home = (
        path
        or Path(
            os.getenv("ALPHASENTRY_UPSTOX_HOME")
            or (Path(os.getenv("LOCALAPPDATA") or Path.home()) / "alphasentry-cash")
        )
    ).resolve()
    repo = Path(__file__).resolve().parents[3]
    if home.is_relative_to(repo):
        raise ValueError("Cash inputs and state must be outside the repository.")
    return home


def read_bytes(path: Path, maximum: int) -> bytes:
    with path.open("rb") as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError("Local input exceeds its size limit.")
    return raw


def read_object(path: Path) -> dict[str, Any]:
    data = json.loads(read_bytes(path, MAX_OBJECT))
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object.")
    return data


def install_master(compressed: bytes, home: Path, *, now: datetime | None = None) -> dict:
    home = private_home(home)
    if len(compressed) > MAX_MASTER:
        raise ValueError("Compressed master exceeds limit.")
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as stream:
        raw = stream.read(128 * 1024 * 1024 + 1)
    if len(raw) > 128 * 1024 * 1024:
        raise ValueError("Expanded master exceeds limit.")
    rows = json.loads(raw)
    if not isinstance(rows, list):
        raise ValueError("Expected a list of instrument records.")
    cash, keys, identities = [], {}, set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid master record.")
        if (row.get("segment"), row.get("instrument_type")) != ("NSE_EQ", "EQ"):
            continue
        symbol, isin, key, name = (
            row.get(k) for k in ("trading_symbol", "isin", "instrument_key", "name")
        )
        name = " ".join(name.split()) if isinstance(name, str) else ""
        if not name or not name.isprintable():
            name = symbol
        if not (
            isinstance(symbol, str)
            and SYMBOL.fullmatch(symbol)
            and isinstance(isin, str)
            and re.fullmatch(r"IN[A-Z0-9]{9}[0-9]", isin)
            and key == f"NSE_EQ|{isin}"
            and isinstance(name, str)
            and name.strip()
            and name.isprintable()
        ):
            raise ValueError("Invalid eligible cash identity; prior catalog not replaced.")
        if symbol in keys or key in identities:
            raise ValueError("Duplicate cash symbol or instrument key.")
        keys[symbol] = key
        identities.add(key)
        cash.append(["NSE", symbol, name.strip()])
    if not cash:
        raise ValueError("No eligible NSE cash records.")
    meta = {
        "retrievedAt": (now or datetime.now(UTC)).isoformat(),
        "source": "Upstox NSE instrument master",
        "master_sha256": hashlib.sha256(compressed).hexdigest(),
        "accepted": len(cash),
        "excluded": len(rows) - len(cash),
    }
    payload = json.dumps(
        {"meta": meta, "cash": sorted(cash), "cash_keys": keys},
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode()
    if len(payload) > MAX_OBJECT:
        raise ValueError(
            "Generated cash catalog exceeds the local size limit; previous catalog unchanged."
        )
    home.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=home, delete=False) as out:
        out.write(payload)
        tmp = Path(out.name)
    try:
        os.replace(tmp, home / "catalog.json")
    finally:
        tmp.unlink(missing_ok=True)
    return meta


def catalog(home: Path) -> tuple[dict, dict[str, str]]:
    payload = read_object(home / "catalog.json")
    rows = payload["cash"]
    keys = payload["cash_keys"]
    if (
        not isinstance(rows, list)
        or not isinstance(keys, dict)
        or not keys
        or len(rows) != len(keys)
        or len(set(keys.values())) != len(keys)
    ):
        raise ValueError("Invalid catalog mappings.")
    seen = set()
    for venue, symbol, name in rows:
        if (
            venue != "NSE"
            or not SYMBOL.fullmatch(symbol)
            or symbol in seen
            or not isinstance(name, str)
            or not name.strip()
            or not re.fullmatch(r"NSE_EQ\|IN[A-Z0-9]{9}[0-9]", keys.get(symbol, ""))
        ):
            raise ValueError("Invalid catalog identity.")
        seen.add(symbol)
    if not isinstance(payload.get("meta"), dict) or not re.fullmatch(
        "[a-f0-9]{64}", payload["meta"].get("master_sha256", "")
    ):
        raise ValueError("Missing master provenance.")
    return payload, keys


def reference(home: Path) -> dict:
    data = read_object(home / "reference.json")
    sessions = data["sessions"]
    if (
        data.get("verified") is not True
        or not isinstance(data.get("source"), str)
        or not data["source"].strip()
        or not isinstance(sessions, list)
        or not sessions
    ):
        raise ValueError("An operator-verified reference calendar is required.")
    dates = [date.fromisoformat(s) for s in sessions]
    if dates != sorted(set(dates)) or sessions != [d.isoformat() for d in dates]:
        raise ValueError("Invalid reference session sequence.")
    return data


def verified_open(ref: dict, session: str) -> datetime | None:
    from .intelligence_contracts import IST

    entries = ref.get("openings")
    raw = entries.get(session) if isinstance(entries, dict) else None
    if not isinstance(raw, str):
        return None
    try:
        value = datetime.fromisoformat(raw)
        if value.utcoffset() is not None and value.astimezone(IST).date().isoformat() == session:
            return value
    except (ValueError, OverflowError):
        pass
    return None


def positive(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def close_snapshot(home: Path, cutoff: date) -> dict:
    try:
        sessions = reference(home)["sessions"]
        paths = [home / "movers.json"] if (home / "movers.json").is_file() else []
        archived = sorted((home / "close-archive").glob("????-??-??-ranking.json"), reverse=True)
        paths.extend(p for p in archived if p.name[:10] <= cutoff.isoformat())
        candidates = []
        for path in paths:
            data = read_object(path)
            if isinstance(data.get("session"), str) and data["session"] <= cutoff.isoformat():
                candidates.append(data)
            if path.name != "movers.json":
                break
        data = max(candidates, key=lambda d: (d["session"], len(d.get("rows", []))))
        session = data["session"]
        previous = data["previous_session"]
        members = data["members"]
        rows = data["rows"]
        if not (
            data["universe"] == "Nifty 500"
            and data["membership_as_of"] == session
            and data["membership_source"].strip()
            and data["source"].strip()
            and data["basis_id"].strip()
            and data["currency"] == "INR"
            and date.fromisoformat(session) <= cutoff
            and session in sessions
            and sessions.index(session) > 0
            and previous == sessions[sessions.index(session) - 1]
            and isinstance(members, list)
            and len(members) == len(set(members)) == 500
            and all(
                isinstance(s, str) and s.startswith("NSE:") and SYMBOL.fullmatch(s[4:])
                for s in members
            )
            and isinstance(rows, list)
        ):
            raise ValueError
        items = []
        seen = set()
        universe = set(members)
        for row in rows:
            symbol = row["symbol"]
            if symbol not in universe or symbol in seen:
                raise ValueError
            seen.add(symbol)
            if (
                row.get("session") != session
                or row.get("previous_session") != previous
                or not positive(row.get("close"))
                or not positive(row.get("previous_close"))
                or type(row.get("volume")) is not int
                or row["volume"] < 0
            ):
                continue
            change = (row["close"] / row["previous_close"] - 1) * 100
            if math.isfinite(change):
                items.append(
                    dict(
                        symbol=symbol,
                        instrument_key=row.get("instrument_key")
                        if re.fullmatch(
                            r"NSE_EQ\|IN[A-Z0-9]{9}[0-9]", str(row.get("instrument_key", ""))
                        )
                        else None,
                        close=row["close"],
                        previous_close=row["previous_close"],
                        volume=row["volume"],
                        change_pct=change,
                    )
                )
        if not items:
            raise ValueError
        return dict(
            archived=sessions[-1] < cutoff.isoformat()
            or session != max(d for d in sessions if d <= cutoff.isoformat()),
            universe="Nifty 500",
            session=session,
            previous_session=previous,
            covered=len(items),
            members=len(members),
            source=data["source"],
            membership_source=data["membership_source"],
            basis=data["basis_id"],
            source_kind=data.get("source_kind"),
            snapshot_id=hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest(),
            membership_id=hashlib.sha256(
                json.dumps([session, data["membership_source"], sorted(members)]).encode()
            ).hexdigest(),
            gainers=sorted(
                (r for r in items if r["change_pct"] > 0),
                key=lambda r: (-r["change_pct"], r["symbol"]),
            )[:50],
            losers=sorted(
                (r for r in items if r["change_pct"] < 0),
                key=lambda r: (r["change_pct"], r["symbol"]),
            )[:50],
            advances=sum(r["change_pct"] > 0 for r in items),
            declines=sum(r["change_pct"] < 0 for r in items),
            unchanged=sum(r["change_pct"] == 0 for r in items),
        )
    except (OSError, KeyError, TypeError, ValueError, AttributeError, OverflowError) as exc:
        raise ValueError(
            "Dated Nifty 500 membership, aligned close snapshot and calendar required."
        ) from exc


def local_catalyst(home: Path, symbol: str, previous: date, session: date) -> str:
    """Read only explicitly supplied context; never query a news provider."""
    from datetime import time

    from .intelligence_contracts import IST

    try:
        items = read_object(home / "catalysts.json")["items"]
        if not isinstance(items, list):
            raise ValueError
        start = datetime.combine(previous, time(15, 30), IST)
        stop = datetime.combine(session, time(9, 45), IST)
        try:
            close: datetime | None = datetime.fromisoformat(
                reference(home)["closes"][session.isoformat()]
            )
            if (
                close is None
                or close.utcoffset() is None
                or close.astimezone(IST).date() != session
            ):
                close = None
        except (OSError, TypeError, KeyError, ValueError):
            close = None
        after = []
        eligible = []
        for row in items:
            if not isinstance(row, dict) or (row.get("symbol"), row.get("session")) != (
                symbol,
                session.isoformat(),
            ):
                continue
            if row.get("category") not in ("news", "filing") or not all(
                isinstance(row.get(k), str) and row[k].strip() and row[k].isprintable()
                for k in ("source", "title", "published_at")
            ):
                continue
            try:
                stamp = datetime.fromisoformat(row["published_at"])
            except ValueError:
                continue
            if stamp.utcoffset() is not None and start <= stamp <= stop:
                eligible.append((stamp, row["category"], row["source"][:96], row["title"][:240]))
            elif (
                close
                and stamp.utcoffset() is not None
                and stamp > close
                and stamp.astimezone(IST).date() == session
            ):
                after.append((stamp, row["source"][:96], row["title"][:240]))
        suffix = ""
        if after:
            t, publisher, title = max(after)
            label = t.astimezone(IST).isoformat()
            suffix = (
                f" Published after the verified close: {publisher}, {label}: {title}. "
                "Not evidence for this session's move."
            )
        if eligible:
            stamp, category, publisher, title = max(eligible)
            label = stamp.astimezone(IST).isoformat()
            return (
                f"Local {category}: {publisher}, {label}: {title}. "
                f"Timing is not proof of cause.{suffix}"
            )
        return "No eligible item in the supplied archive; other sources not checked." + suffix
    except (OSError, ValueError, KeyError, TypeError):
        return "News and filings not checked; no cause established."
