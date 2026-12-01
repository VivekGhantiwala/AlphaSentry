"""Real-data research forecasts and append-only outcome learning, never orders."""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, NotRequired, TypedDict, cast

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from alphasentry.data import validate_daily_bars
from alphasentry.evaluation import evaluate_predictions
from alphasentry.experiments import _performance_metrics
from alphasentry.features import FEATURE_DEFINITIONS, build_features
from alphasentry.models import fit_logistic_baseline, prior_prevalence
from alphasentry.risk import ATR_MULTIPLIERS, build_risk_plan

FEATURES = [*FEATURE_DEFINITIONS, "body_fraction", "breakout_20"]


def digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, default=str, allow_nan=False).encode()
    ).hexdigest()


class TradeOutcome(TypedDict):
    status: Literal["missing", "observed", "unfilled"]
    net_return: float | None
    gross_return: NotRequired[float]
    return_basis: NotRequired[str]
    source_hash: NotRequired[str]


def long_return(
    opened: float, closed: float, volume: float, *, kind: str, cost_bps: float
) -> TradeOutcome:
    if (
        kind not in ("cash", "future", "option")
        or any(not math.isfinite(x) for x in (opened, closed, volume, cost_bps))
        or min(opened, closed, volume, cost_bps) < 0
    ):
        raise ValueError("Invalid asset, price, volume or cost.")
    basis = "premium" if kind == "option" else "notional"
    if opened == 0 or volume == 0 or (closed == 0 and kind != "option"):
        return {"status": "unfilled", "net_return": None, "return_basis": basis}
    return {
        "status": "observed",
        "gross_return": closed / opened - 1,
        "net_return": closed / opened - 1 - cost_bps / 10000,
        "return_basis": basis,
    }


def validate_reference_calendar(bars: pd.DataFrame, sessions: list) -> pd.DatetimeIndex:
    calendar = pd.DatetimeIndex(pd.to_datetime(sessions, errors="coerce"))
    if (
        calendar.has_duplicates
        or calendar.hasnans
        or not calendar.is_monotonic_increasing
        or calendar.tz is not None
        or not calendar.equals(calendar.normalize())
        or not pd.to_datetime(bars.session).isin(calendar).all()
    ):
        raise ValueError(
            "An ordered, unique, date-only reference calendar containing every bar is required."
        )
    return calendar


def _research_panel(
    bars: pd.DataFrame,
    sessions: list,
    cost_bps: float,
    kind: str,
    expiries: dict | None = None,
    *,
    horizon_sessions: int = 1,
) -> pd.DataFrame:
    if type(horizon_sessions) is not int or horizon_sessions not in ATR_MULTIPLIERS:
        raise ValueError("Supported horizons are 1, 5 and 21 reference sessions.")
    frame = validate_daily_bars(
        bars, zero_price_symbols=set(bars.symbol) if kind == "option" else None
    )
    calendar = validate_reference_calendar(frame, sessions)
    if kind != "cash" and horizon_sessions > 1 and set(frame.symbol) - set(expiries or {}):
        raise ValueError(
            "Multi-session contract research requires recorded expiry for every contract."
        )
    positive = frame.loc[frame[["open", "high", "low", "close"]].gt(0).all(axis=1)].reset_index(
        drop=True
    )
    features = build_features(positive)
    span = positive.high - positive.low
    features["body_fraction"] = ((positive.close - positive.open) / span.where(span.ne(0))).fillna(
        0
    )
    prior_high = positive.groupby("symbol").high.transform(lambda x: x.shift(1).rolling(20).max())
    features["breakout_20"] = positive.close / prior_high - 1
    previous_expected = features.session.map(pd.Series(calendar[:-1], index=calendar[1:]))
    previous_observed = features.groupby("symbol").session.shift(1)
    features.loc[previous_observed.ne(previous_expected), "return_1"] = np.nan
    features["entry_session"] = features.session.map(pd.Series(calendar[1:], index=calendar[:-1]))
    features["next_session"] = features.session.map(
        pd.Series(calendar[horizon_sessions:], index=calendar[:-horizon_sessions])
    )
    entries = frame[["symbol", "session", "open", "volume"]].rename(
        columns={"session": "entry_session", "open": "next_open", "volume": "entry_volume"}
    )
    exits = frame[["symbol", "session", "close", "volume"]].rename(
        columns={"session": "next_session", "close": "next_close", "volume": "next_volume"}
    )
    joined = features.merge(
        entries, on=["symbol", "entry_session"], how="left", validate="one_to_one"
    )
    joined = joined.merge(exits, on=["symbol", "next_session"], how="left", validate="many_to_one")
    valid = (
        joined.next_open.gt(0)
        & joined.entry_volume.gt(0)
        & joined.next_volume.gt(0)
        & joined.next_close.notna()
    )
    expiry = pd.to_datetime(joined.symbol.map(expiries or {}), errors="coerce")
    if kind != "cash":
        valid &= expiry.isna() | joined.next_session.le(expiry)
    if kind == "option":
        valid &= joined.next_close.gt(0) | joined.next_session.eq(expiry)
    joined["net_return"] = (joined.next_close / joined.next_open - 1 - cost_bps / 10000).where(
        valid
    )
    joined["y_true"] = joined.net_return.gt(0).astype(float).where(joined.net_return.notna())
    return (
        joined.replace([np.inf, -np.inf], np.nan)
        .dropna(subset=FEATURES)
        .sort_values(["session", "symbol"])
    )


def _fit(train: pd.DataFrame, calibration: pd.DataFrame):
    if train.y_true.nunique() != 2 or calibration.y_true.nunique() != 2:
        raise ValueError("More two-class history is needed for chronological calibration.")
    model = fit_logistic_baseline(train[FEATURES], train.y_true)
    raw = model.predict_proba(calibration[FEATURES])[:, 1]
    calibrator = LogisticRegression(random_state=0, max_iter=1000).fit(
        raw.reshape(-1, 1), calibration.y_true.astype(int)
    )
    return model, calibrator


def _score(model, calibrator, rows: pd.DataFrame) -> np.ndarray:
    return calibrator.predict_proba(model.predict_proba(rows[FEATURES])[:, 1].reshape(-1, 1))[:, 1]


def train_candidate(
    bars: pd.DataFrame,
    sessions: list,
    *,
    cost_bps: float,
    kind: str = "cash",
    expiries: dict | None = None,
    horizon_sessions: int = 1,
    observation_as_of=None,
) -> dict:
    if not math.isfinite(cost_bps) or cost_bps < 0:
        raise ValueError("Invalid research cost assumption.")
    panel = _research_panel(
        bars, sessions, cost_bps, kind, expiries, horizon_sessions=horizon_sessions
    )
    selected_as_of = pd.to_datetime(bars.session).max()
    as_of = pd.Timestamp(observation_as_of) if observation_as_of is not None else selected_as_of
    calendar = pd.DatetimeIndex(pd.to_datetime(sessions, errors="coerce"))
    if (
        as_of.tz is not None
        or as_of != as_of.normalize()
        or as_of not in calendar
        or as_of < selected_as_of
    ):
        raise ValueError(
            "Observation cutoff must be a date-only reference session at or after all input bars."
        )
    eligible = panel.loc[panel.next_session.le(as_of)]
    mature = eligible.loc[eligible.y_true.notna()]
    evaluation_dates = sorted(eligible.session.unique())
    if len(evaluation_dates) < 180:
        raise ValueError(
            "At least 180 usable session dates of history are required after feature warmup."
        )
    test_start = evaluation_dates[-40]
    calibration_dates = sorted(mature.loc[mature.next_session.lt(test_start), "session"].unique())[
        -40:
    ]
    if len(calibration_dates) < 40:
        raise ValueError("More history is required for purged horizon calibration.")
    train = mature.loc[mature.next_session.lt(calibration_dates[0])]
    calibration = mature.loc[mature.session.isin(calibration_dates)]
    test = panel.loc[panel.session.isin(evaluation_dates[-40:])].copy()
    model, calibrator = _fit(train, calibration)
    test["probability"] = _score(model, calibrator, test)
    test["prior_return"] = test.return_1
    k = min(3, int(test.symbol.nunique()))
    metrics = evaluate_predictions(test, top_k=k)
    known = test.y_true.notna()
    if known.any():
        base = prior_prevalence(train.y_true, int(known.sum()))
        metrics["prevalence_brier"] = float(
            np.mean((base - test.loc[known, "y_true"].to_numpy()) ** 2)
        )
    else:
        metrics["prevalence_brier"] = None
    selected = (
        test.sort_values(["session", "probability"], ascending=[True, False])
        .groupby("session")
        .head(k)
    )
    metrics["selected_count"] = len(selected)
    metrics["missing_selected_outcomes"] = int(selected.net_return.isna().sum())
    metrics["mean_net_return"] = (
        float(selected.net_return.mean()) if selected.net_return.notna().all() else None
    )
    metrics["double_cost_mean_return"] = (
        metrics["mean_net_return"] - cost_bps / 10000
        if metrics["mean_net_return"] is not None
        else None
    )
    metrics["maximum_drawdown"] = None
    if (
        horizon_sessions == 1
        and selected.net_return.notna().all()
        and selected.net_return.gt(-1).all()
    ):
        trades = selected.rename(columns={"session": "signal_session"}).assign(
            gross_return=selected.net_return.to_numpy() + cost_bps / 10000,
            cost_return=cost_bps / 10000,
            status="executed",
        )
        metrics.update(_performance_metrics(trades))
    metrics["risk_basis"] = (
        "Equal-weight daily reference basket; not account growth. "
        "Margin, integer lots and capacity are not modeled."
        if horizon_sessions == 1
        else "Overlapping multi-session opportunity returns, not daily compounded account equity. "
        "Drawdown requires a separate portfolio execution policy."
    )
    metrics["top_k"] = k
    # The serving refit uses all matured history, with a separate trailing calibration period.
    observed_dates = sorted(mature.session.unique())
    serving_calibration = mature.loc[mature.session.isin(observed_dates[-40:])]
    serving_train = mature.loc[mature.next_session.lt(serving_calibration.session.min())]
    liquid = set(bars.loc[pd.to_datetime(bars.session).eq(as_of) & bars.volume.gt(0), "symbol"])
    current = panel.loc[panel.session.eq(as_of) & panel.symbol.isin(liquid)].copy()
    if kind != "cash":
        expiry = pd.to_datetime(current.symbol.map(expiries or {}), errors="coerce")
        current = current.loc[expiry.gt(as_of)]
        if horizon_sessions > 1:
            calendar = validate_reference_calendar(bars, sessions)
            # A scalar timestamp in the validated, unique calendar has one position.
            index = cast(int, calendar.get_loc(as_of))
            if index + horizon_sessions >= len(calendar):
                current = current.iloc[:0]
            else:
                expiry = pd.to_datetime(current.symbol.map(expiries or {}), errors="coerce")
                current = current.loc[expiry.ge(calendar[index + horizon_sessions])]
    if current.empty:
        raise ValueError(
            "Latest data lacks an eligible feature window or known pre-expiry horizon target."
        )
    current_model, current_calibrator = _fit(serving_train, serving_calibration)
    probabilities = _score(current_model, current_calibrator, current)
    weights = current_model.named_steps["classifier"].coef_[0]
    scaler = current_model.named_steps["scaler"]
    model_record = {
        "features": FEATURES,
        "coefficient": weights.tolist(),
        "intercept": current_model.named_steps["classifier"].intercept_.tolist(),
        "imputer": current_model.named_steps["imputer"].statistics_.tolist(),
        "mean": scaler.mean_.tolist(),
        "scale": scaler.scale_.tolist(),
        "calibrator_coefficient": current_calibrator.coef_.tolist(),
        "calibrator_intercept": current_calibrator.intercept_.tolist(),
        "training_data": digest(bars.to_json(date_format="iso")),
        "cost_bps": cost_bps,
        "kind": kind,
        "feature_definitions": {
            **FEATURE_DEFINITIONS,
            "body_fraction": "(close-open)/(high-low); zero for flat range",
            "breakout_20": "close / prior 20 observed-bar high - 1",
        },
        "label_definition": (
            f"next reference session open to reference session {horizon_sessions} close, "
            "long net return; zero option exit requires exact expiry"
        ),
        "horizon_sessions": horizon_sessions,
        "schema_version": 3,
    }
    model_id = digest(model_record)[:24]
    forecasts = []
    for (_, row), probability in zip(current.iterrows(), probabilities, strict=False):
        contributions = (
            (row[FEATURES].to_numpy(dtype=float) - scaler.mean_) / scaler.scale_ * weights
        )
        ranked = sorted(
            zip(FEATURES, contributions, strict=False), key=lambda pair: abs(pair[1]), reverse=True
        )[:4]
        forecasts.append(
            {
                "symbol": row.symbol,
                "kind": kind,
                "as_of": as_of.date().isoformat(),
                "model_id": model_id,
                "probability": float(probability),
                "cost_bps": cost_bps,
                "previous_return": float(row.return_1),
                "horizon_sessions": horizon_sessions,
                "risk_plan": build_risk_plan(
                    bars.loc[bars.symbol.eq(row.symbol)],
                    as_of=as_of.date().isoformat(),
                    horizon_sessions=horizon_sessions,
                    cost_bps=cost_bps,
                    kind=kind,
                ),
                "evidence": [
                    {"feature": name, "value": float(row[name]), "contribution": float(value)}
                    for name, value in ranked
                ],
            }
        )
    return {
        "status": "research_only",
        "model_id": model_id,
        "model_record": model_record,
        "horizon_sessions": horizon_sessions,
        "forecasts": forecasts,
        "metrics": metrics,
        "train_end": train.session.max().date().isoformat(),
        "validation_start": calibration.session.min().date().isoformat(),
        "test_start": test.session.min().date().isoformat(),
        "as_of": as_of.date().isoformat(),
    }


class PredictionStore:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS forecasts (
                    id TEXT PRIMARY KEY, issued_at TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS targets (
                    prediction_id TEXT PRIMARY KEY, session TEXT NOT NULL, resolved_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS entries (
                    prediction_id TEXT PRIMARY KEY, session TEXT NOT NULL, resolved_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS outcomes (
                    id TEXT PRIMARY KEY, prediction_id TEXT NOT NULL, observed_at TEXT NOT NULL,
                    payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS models (
                    id TEXT PRIMARY KEY, created_at TEXT NOT NULL, payload TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, payload TEXT NOT NULL);
            """)

    def _connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        return db

    def record(self, row: dict, *, issued_at: str | None = None) -> str:
        identity = {
            key: row.get(key)
            for key in (
                "symbol",
                "kind",
                "as_of",
                "model_id",
                "source_hash",
                "calendar_id",
                "calendar_verified",
                "target_session",
            )
        }
        if row.get("horizon_sessions", 1) != 1:
            identity["horizon_sessions"] = row["horizon_sessions"]
        identifier = digest(identity)[:32]
        encoded = json.dumps(row, sort_keys=True, allow_nan=False)
        issued_at = issued_at or datetime.now(UTC).isoformat()
        if datetime.fromisoformat(issued_at).utcoffset() is None:
            raise ValueError("Forecast issue time must be timezone-aware.")
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT OR IGNORE INTO forecasts VALUES (?,?,?)", (identifier, issued_at, encoded)
            )
            original = db.execute(
                "SELECT payload FROM forecasts WHERE id=?", (identifier,)
            ).fetchone()
            if original["payload"] != encoded:
                raise ValueError(
                    "Forecasts are immutable; changed outputs require a new model or input version."
                )
        return identifier

    def get_prediction(self, identifier: str) -> dict | None:
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT payload, issued_at FROM forecasts WHERE id=?", (identifier,)
            ).fetchone()
            return (
                {**json.loads(row["payload"]), "id": identifier, "issued_at": row["issued_at"]}
                if row
                else None
            )

    def bind_entry(self, identifier: str, session: str) -> str:
        with closing(self._connect()) as db, db:
            original = db.execute(
                "SELECT payload FROM forecasts WHERE id=?", (identifier,)
            ).fetchone()
            if original is None:
                raise ValueError("Cannot bind an unknown forecast entry.")
            known = json.loads(original["payload"]).get("entry_session")
            binding = db.execute(
                "SELECT session FROM entries WHERE prediction_id=?", (identifier,)
            ).fetchone()
            expected = known or (binding["session"] if binding else None)
            if expected is not None and expected != session:
                raise ValueError("An immutable forecast entry cannot move to another session.")
            if expected is None:
                db.execute(
                    "INSERT INTO entries VALUES (?,?,?)",
                    (identifier, session, datetime.now(UTC).isoformat()),
                )
            return expected or session

    def settle(self, identifier: str, outcome: dict):
        encoded = json.dumps(outcome, sort_keys=True, allow_nan=False)
        with closing(self._connect()) as db, db:
            original = db.execute(
                "SELECT payload FROM forecasts WHERE id=?", (identifier,)
            ).fetchone()
            if original is None:
                raise ValueError("Cannot settle an unknown forecast.")
            frozen = json.loads(original["payload"]).get("target_session")
            binding = db.execute(
                "SELECT session FROM targets WHERE prediction_id=?", (identifier,)
            ).fetchone()
            expected = frozen or (binding["session"] if binding else None)
            if expected is not None and expected != outcome["session"]:
                raise ValueError("An immutable forecast target cannot be moved to another session.")
            if expected is None:
                db.execute(
                    "INSERT INTO targets VALUES (?,?,?)",
                    (identifier, outcome["session"], datetime.now(UTC).isoformat()),
                )
            db.execute(
                "INSERT OR IGNORE INTO outcomes VALUES (?,?,?,?)",
                (
                    digest([identifier, outcome])[:32],
                    identifier,
                    datetime.now(UTC).isoformat(),
                    encoded,
                ),
            )

    def save_model(self, model: dict):
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT OR IGNORE INTO models VALUES (?,?,?)",
                (
                    model["model_id"],
                    datetime.now(UTC).isoformat(),
                    json.dumps(model, allow_nan=False),
                ),
            )

    def set_metadata(self, key: str, value: object):
        with closing(self._connect()) as db, db:
            db.execute(
                "INSERT INTO metadata VALUES (?,?) "
                "ON CONFLICT(key) DO UPDATE SET payload=excluded.payload",
                (key, json.dumps(value, allow_nan=False)),
            )

    def all_predictions(self):
        with closing(self._connect()) as db:
            return [
                {
                    **json.loads(row["payload"]),
                    "id": row["id"],
                    "issued_at": row["issued_at"],
                    "resolved_target_session": row["resolved_target_session"],
                    "resolved_entry_session": row["resolved_entry_session"],
                }
                for row in db.execute(
                    "SELECT forecasts.*, targets.session AS resolved_target_session, "
                    "entries.session AS resolved_entry_session FROM forecasts "
                    "LEFT JOIN targets ON forecasts.id=targets.prediction_id "
                    "LEFT JOIN entries ON forecasts.id=entries.prediction_id "
                    "ORDER BY issued_at DESC"
                )
            ]

    def snapshot(self):
        with closing(self._connect()) as db:
            return {
                "predictions": self.all_predictions()[:200],
                "outcomes": [
                    {
                        **json.loads(row["payload"]),
                        "prediction_id": row["prediction_id"],
                        "observed_at": row["observed_at"],
                    }
                    for row in db.execute(
                        "SELECT * FROM outcomes ORDER BY observed_at DESC LIMIT 500"
                    )
                ],
                "models": [
                    {**json.loads(row["payload"]), "created_at": row["created_at"]}
                    for row in db.execute("SELECT * FROM models ORDER BY created_at DESC LIMIT 20")
                ],
                "metadata": {
                    row["key"]: json.loads(row["payload"])
                    for row in db.execute("SELECT * FROM metadata")
                },
            }
