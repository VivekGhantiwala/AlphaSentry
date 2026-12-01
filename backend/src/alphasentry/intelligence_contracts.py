"""Shared descriptive-intelligence contracts, separate from frozen prediction identities."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Literal, get_args
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
FLOAT_TOLERANCE = 1e-9
SYMBOL_PATTERN = re.compile(r"NSE:[A-Z0-9&\-]{1,20}\Z")
Disclaimer = Literal[
    "Technical projections based on historical price patterns. Not investment\n"
    "advice, not a validated model. Past patterns do not guarantee future results.\n"
    "Not affiliated with any broker or exchange."
]
DISCLAIMER: Disclaimer = get_args(Disclaimer)[0]


def validate_symbol(symbol: str) -> str:
    """Intelligence supports NSE identifiers only, without guessing provider mappings."""
    if not isinstance(symbol, str) or not SYMBOL_PATTERN.fullmatch(symbol):
        raise ValueError("symbol must match NSE:[A-Z0-9&-]{1,20}")
    return symbol


def as_ist(value: datetime) -> datetime:
    """Reject naive timestamps before any calendar-dependent calculation."""
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("as_of must be a timezone-aware datetime")
    return value.astimezone(IST)


def is_stale(
    data_as_of: datetime | None,
    *,
    now: datetime,
    market_state: str,
    last_completed_session_close: datetime | None,
    calendar_uncertain: bool = False,
    source_unavailable: bool = False,
) -> bool:
    """One freshness rule for movers and composed API reads, including cache hits."""
    now = as_ist(now)
    stamp = as_ist(data_as_of) if data_as_of is not None else None
    last_close = (
        as_ist(last_completed_session_close) if last_completed_session_close is not None else None
    )
    if calendar_uncertain or source_unavailable or stamp is None or stamp > now:
        return True
    if market_state not in ("live", "pre_market", "closed"):
        return True
    if market_state == "live":
        return now - stamp > timedelta(minutes=15)
    return last_close is None or stamp < last_close


def at_least(value: float, threshold: float) -> bool:
    """Inclusive thresholds tolerate rounding without making strict state tests inclusive."""
    return value >= threshold - FLOAT_TOLERANCE
