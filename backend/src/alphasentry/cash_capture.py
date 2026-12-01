"""Confirmed, bounded close captures; quote observations alone never establish finality."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from threading import Lock

from .cash_inputs import MAX_OBJECT, SYMBOL, positive, read_object, reference
from .intelligence_contracts import IST

_CAPTURE = Lock()


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, allow_nan=False).encode()).hexdigest()


def atomic(path: Path, obj: dict):
    raw = json.dumps(obj, allow_nan=False, sort_keys=True).encode()
    if len(raw) > MAX_OBJECT:
        raise ValueError("Capture exceeds local archive limit.")
    path.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_bytes(raw)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def inputs(ws, as_of: date):
    p = read_object(ws.home / "close-capture.json")
    dates = reference(ws.home)["sessions"]
    cutoff = min(as_of, datetime.now(IST).date() - timedelta(days=1)).isoformat()
    s = max(d for d in dates if d <= cutoff)
    i = dates.index(s)
    members = p["members"]
    evidence = p["final_close_evidence"]
    if (
        ws.basis != "provider_reported"
        or i == 0
        or dates[-1] < cutoff
        or p["session"] != s
        or p["previous_session"] != dates[i - 1]
        or any(
            p.get(k) is not True
            for k in (
                "private_retention_permitted",
                "derived_use_permitted",
                "membership_use_permitted",
            )
        )
        or not all(
            isinstance(p.get(k), str) and p[k].strip()
            for k in ("membership_source", "basis_id", "comparable_basis_evidence")
        )
        or not isinstance(members, dict)
        or len(members) != 500
        or len(set(members.values())) != 500
        or not isinstance(evidence, dict)
        or not all(
            isinstance(sym, str)
            and sym.startswith("NSE:")
            and SYMBOL.fullmatch(sym[4:])
            and re.fullmatch(r"NSE_EQ\|IN[A-Z0-9]{9}[0-9]", k)
            for sym, k in members.items()
        )
    ):
        raise ValueError("Dated membership, use rights and comparable close evidence required.")
    keys = sorted(k for sym, k in members.items() if ws.keys.get(sym[4:]) == k)
    if not keys:
        raise ValueError("No dated identities match installed master.")
    preview = dict(
        session=s,
        previous_session=dates[i - 1],
        mapped=len(keys),
        members=500,
        max_requests=(len(keys) + 99) // 100,
        preview_id=digest([p, keys, cutoff]),
    )
    return p, keys, preview


def capture(ws, as_of: date, preview_id: str):
    if not _CAPTURE.acquire(blocking=False):
        raise ValueError("Close capture already running.")
    try:
        p, keys, view = inputs(ws, as_of)
        if view["preview_id"] != preview_id:
            raise ValueError("Preview changed; inspect it before confirming.")
        prev, day = p["previous_session"], p["session"]
        root = ws.home / "close-archive"
        basis = digest(["Upstox V3 OHLC", p["basis_id"]])
        legs = {}
        for d in (prev, day):
            path = root / basis / (d + ".json")
            legs[d] = read_object(path) if path.exists() else {}
        fetched = datetime.now(UTC).isoformat()
        observations: dict[str, dict[str, dict]] = {}
        skipped = 0
        for n in range(0, len(keys), 100):
            batch = keys[n : n + 100]
            reply = ws.adapter.daily_quotes(batch, sequenced=n > 0)
            seen = set()
            for item in reply.values():
                key = item.get("instrument_token") if isinstance(item, dict) else None
                if not isinstance(key, str) or key not in batch or key in seen:
                    raise ValueError("Unexpected or duplicate quote identity.")
                seen.add(key)
                for name in ("live_ohlc", "prev_ohlc"):
                    leg = item.get(name)
                    t = leg.get("ts") if isinstance(leg, dict) else None
                    if type(t) is not int or not 946684800000 <= t <= 4102444800000:
                        skipped += 1
                        continue
                    d = datetime.fromtimestamp(t / 1000, IST).date().isoformat()
                    if (
                        d not in legs
                        or not positive(leg.get("close"))
                        or type(leg.get("volume")) is not int
                        or leg["volume"] < 0
                    ):
                        skipped += 1
                        continue
                    if key in observations.setdefault(d, {}):
                        raise ValueError("Duplicate dated quote leg.")
                    observations[d][key] = dict(
                        close=leg["close"], volume=leg["volume"], ts=t, retrieved_at=fetched
                    )
        if observations:
            version = digest(observations)
            atomic(
                root / "versions" / (version + ".json"),
                dict(source="Upstox V3 OHLC", basis=p["basis_id"], observations=observations),
            )
        for d, by_key in legs.items():
            for k, observation in observations.get(d, {}).items():
                values = by_key.setdefault(k, {})
                if "close" in values:
                    values = {float(values["close"]).hex(): values}
                    by_key[k] = values
                values[float(observation["close"]).hex()] = observation
            atomic(root / basis / (d + ".json"), by_key)
        rows = []
        for symbol, key in p["members"].items():
            if key not in keys:
                continue
            pair = []
            for d in (prev, day):
                proof = p["final_close_evidence"].get(d, {}).get(key, {})
                values = legs[d].get(key, {})
                if not positive(proof.get("close")):
                    break
                obs = values if "close" in values else values.get(float(proof["close"]).hex(), {})
                if not (
                    positive(obs.get("close"))
                    and positive(proof.get("close"))
                    and obs["close"] == proof["close"]
                    and isinstance(proof.get("source"), str)
                    and proof["source"].strip()
                ):
                    break
                pair.append(obs)
            if len(pair) == 2:
                rows.append(
                    dict(
                        symbol=symbol,
                        instrument_key=key,
                        previous_session=prev,
                        session=day,
                        previous_close=pair[0]["close"],
                        close=pair[1]["close"],
                        volume=pair[1]["volume"],
                    )
                )
        if rows:
            snapshot = dict(
                universe="Nifty 500",
                currency="INR",
                source="Upstox V3 OHLC / documented final closes",
                basis_id=p["basis_id"],
                source_kind="provider_reported",
                membership_as_of=day,
                membership_source=p["membership_source"],
                members=sorted(p["members"]),
                session=day,
                previous_session=prev,
                rows=rows,
            )
            path = root / (day + "-ranking.json")
            old = read_object(path) if path.exists() else None
            atomic(root / "versions" / (digest(snapshot) + ".json"), snapshot)
            if old is None or {r["symbol"] for r in old["rows"]} <= {r["symbol"] for r in rows}:
                atomic(path, snapshot)
        return dict(
            session=day,
            ranked=len(rows),
            unranked=500 - len(rows),
            skipped_legs=skipped,
            received=sum(len(rows) for rows in observations.values()),
        )
    finally:
        _CAPTURE.release()
