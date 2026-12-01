"""Multi-session labels keep exact calendar and independent model identities."""

from datetime import UTC

import pandas as pd
import pytest
from test_predictions import panel


def single():
    frame, dates = panel()
    return frame[frame.symbol.eq("NSE:ALPHA")].reset_index(drop=True), dates


def test_week_label_uses_next_open_and_exact_fifth_close():
    from alphasentry.predictions import _research_panel

    frame, dates = single()
    research = _research_panel(frame, list(dates.date), 20, "cash", horizon_sessions=5)
    row = research.loc[research.session.eq(dates[50])].iloc[0]
    assert row.entry_session == dates[51]
    assert row.next_session == dates[55]
    assert row.net_return == pytest.approx(frame.iloc[55].close / frame.iloc[51].open - 1 - 0.002)


@pytest.mark.parametrize("missing", [51, 55])
def test_week_missing_entry_or_exit_never_shifts_to_available_price(missing):
    from alphasentry.predictions import _research_panel

    frame, dates = single()
    frame = frame.loc[~frame.session.eq(dates[missing])]
    row = (
        _research_panel(frame, list(dates.date), 20, "cash", horizon_sessions=5)
        .loc[lambda x: x.session.eq(dates[50])]
        .iloc[0]
    )
    assert pd.isna(row.net_return)


def test_option_horizon_cannot_run_past_recorded_expiry():
    from alphasentry.predictions import _research_panel

    frame, dates = single()
    row = (
        _research_panel(
            frame,
            list(dates.date),
            100,
            "option",
            {"NSE:ALPHA": str(dates[54].date())},
            horizon_sessions=5,
        )
        .loc[lambda x: x.session.eq(dates[50])]
        .iloc[0]
    )
    assert pd.isna(row.net_return)


def test_month_model_purges_label_ends_at_both_fit_boundaries(monkeypatch):
    import alphasentry.predictions as module

    frame, dates = single()
    original = module._fit
    calls = []

    def checked(train, calibration):
        assert train.next_session.max() < calibration.session.min()
        calls.append((train, calibration))
        return original(train, calibration)

    monkeypatch.setattr(module, "_fit", checked)
    result = module.train_candidate(frame, list(dates.date), cost_bps=20, horizon_sessions=21)
    assert len(calls) == 2
    assert calls[0][1].next_session.max() < pd.Timestamp(result["test_start"])
    assert result["metrics"]["maximum_drawdown"] is None
    assert result["forecasts"][0]["horizon_sessions"] == 21
    assert result["forecasts"][0]["risk_plan"]["as_of"] == str(dates[-1].date())


def test_distinct_horizons_have_distinct_model_and_forecast_identity(tmp_path):
    from alphasentry.predictions import PredictionStore, train_candidate

    frame, dates = single()
    a = train_candidate(frame, list(dates.date), cost_bps=20, horizon_sessions=1)
    b = train_candidate(frame, list(dates.date), cost_bps=20, horizon_sessions=5)
    assert a["model_id"] != b["model_id"]
    store = PredictionStore(tmp_path / "pred.sqlite3")
    row = dict(
        symbol="NSE:ALPHA",
        kind="cash",
        as_of="2026-11-12",
        model_id="same",
        source_hash="same",
        probability=0.6,
        cost_bps=20,
    )
    assert store.record({**row, "horizon_sessions": 1}) != store.record(
        {**row, "horizon_sessions": 5}
    )


def test_forward_counts_never_pool_different_horizons():
    from alphasentry.prediction_service import count_forward_outcomes

    rows = [
        dict(
            id=f"p{h}",
            symbol="NSE:A",
            kind="cash",
            cost_bps=20,
            as_of="2026-11-02",
            target_session="2026-11-03",
            horizon_sessions=h,
        )
        for h in (1, 5)
    ]
    outcomes = [dict(prediction_id=f"p{h}", status="observed", forward=True) for h in (1, 5)]
    assert count_forward_outcomes(rows, outcomes, "cash", 20) == 1
    assert count_forward_outcomes(rows, outcomes, "cash", 20, horizon_sessions=5) == 1


def test_unresolved_week_target_waits_for_fifth_reference_session(tmp_path):
    import json

    from alphasentry.prediction_service import PredictionService
    from alphasentry.repository import LocalRepository

    frame, dates = single()
    frame = frame.iloc[:6]
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"cash": [["NSE", "ALPHA", "Alpha"]]}))
    service = PredictionService(LocalRepository(catalog, tmp_path / "experiments"))
    service.store.record(
        dict(
            symbol="NSE:ALPHA",
            kind="cash",
            as_of=str(dates[0].date()),
            model_id="m",
            source_hash="s",
            cost_bps=20,
            probability=0.6,
            horizon_sessions=5,
            calendar_id="c",
        ),
        issued_at="2023-01-01T00:00:00Z",
    )
    service._settle(frame.iloc[:4], list(dates[:4].date), "cash", False)
    assert not service.store.snapshot()["outcomes"]
    service._settle(frame, list(dates[:6].date), "cash", False)
    outcome = service.store.snapshot()["outcomes"][0]
    assert outcome["session"] == str(dates[5].date())
    assert outcome["net_return"] == pytest.approx(
        frame.iloc[5].close / frame.iloc[1].open - 1 - 0.002
    )
    assert service.store.all_predictions()[0]["resolved_target_session"] == outcome["session"]


def test_future_calendar_session_keeps_outcome_pending(tmp_path):
    import json
    from datetime import datetime, timedelta

    from alphasentry.market_data import IST
    from alphasentry.prediction_service import PredictionService
    from alphasentry.repository import LocalRepository

    yesterday = datetime.now(IST).date() - timedelta(days=1)
    tomorrow = yesterday + timedelta(days=2)
    bars = pd.DataFrame(
        [
            {
                "symbol": "NSE:ALPHA",
                "session": pd.Timestamp(yesterday),
                "open": 100,
                "high": 110,
                "low": 90,
                "close": 105,
                "volume": 1000,
            }
        ]
    )
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"cash": [["NSE", "ALPHA", "Alpha"]]}), encoding="utf-8")
    service = PredictionService(LocalRepository(catalog, tmp_path / "experiments"))
    service.store.record(
        {
            "symbol": "NSE:ALPHA",
            "kind": "cash",
            "as_of": yesterday.isoformat(),
            "entry_session": tomorrow.isoformat(),
            "target_session": tomorrow.isoformat(),
            "model_id": "m",
            "source_hash": "s",
            "cost_bps": 20,
            "probability": 0.6,
            "horizon_sessions": 1,
            "calendar_id": "c",
            "calendar_verified": True,
        }
    )
    service._settle(bars, [yesterday, tomorrow], "cash", True)
    assert service.store.snapshot()["outcomes"] == []


def test_calendar_advance_records_missing_terminal_outcome(tmp_path):
    import json

    from alphasentry.prediction_service import PredictionService
    from alphasentry.repository import LocalRepository

    frame, dates = single()
    observed = frame.loc[frame.session.le(dates[3])]
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"cash": [["NSE", "ALPHA", "Alpha"]]}), encoding="utf-8")
    service = PredictionService(LocalRepository(catalog, tmp_path / "experiments"))
    service.store.record(
        {
            "symbol": "NSE:ALPHA",
            "kind": "cash",
            "as_of": str(dates[2].date()),
            "entry_session": str(dates[3].date()),
            "target_session": str(dates[4].date()),
            "model_id": "m",
            "source_hash": "s",
            "cost_bps": 20,
            "probability": 0.6,
            "horizon_sessions": 1,
            "calendar_id": "c",
            "calendar_verified": False,
        }
    )
    service._settle(observed, list(dates[:5].date), "cash", False)
    outcome = service.store.snapshot()["outcomes"][0]
    assert outcome["session"] == str(dates[4].date())
    assert outcome["status"] == "missing"
    assert outcome["net_return"] is None


def test_week_entry_is_bound_before_exit_and_survives_calendar_correction(tmp_path):
    import json

    from alphasentry.prediction_service import PredictionService
    from alphasentry.repository import LocalRepository

    frame, dates = single()
    frame = frame.iloc[:10]
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"cash": [["NSE", "ALPHA", "Alpha"]]}))
    service = PredictionService(LocalRepository(catalog, tmp_path / "experiments"))
    service.store.record(
        dict(
            symbol="NSE:ALPHA",
            kind="cash",
            as_of=str(dates[4].date()),
            model_id="m",
            source_hash="s",
            cost_bps=20,
            probability=0.6,
            horizon_sessions=5,
            calendar_id="c",
        ),
        issued_at="2023-01-01T00:00:00Z",
    )
    service._settle(frame.iloc[:8], list(dates[:8].date), "cash", False)
    assert not service.store.snapshot()["outcomes"]
    assert service.store.all_predictions()[0]["resolved_entry_session"] == str(dates[5].date())
    corrected = sorted([*list(dates[:10].date), pd.Timestamp("2024-01-06").date()])
    service._settle(frame, corrected, "cash", False)
    result = service.store.snapshot()["outcomes"][0]
    assert result["session"] == str(dates[9].date())
    assert result["net_return"] == pytest.approx(
        frame.iloc[9].close / frame.iloc[5].open - 1 - 0.002
    )


def test_week_issued_after_entry_open_is_not_forward_evidence(tmp_path):
    import json

    from alphasentry.prediction_service import PredictionService
    from alphasentry.repository import LocalRepository

    frame, dates = single()
    frame = frame.iloc[:10]
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"cash": [["NSE", "ALPHA", "Alpha"]]}))
    service = PredictionService(LocalRepository(catalog, tmp_path / "experiments"))
    service.store.record(
        dict(
            symbol="NSE:ALPHA",
            kind="cash",
            as_of=str(dates[4].date()),
            entry_session=str(dates[5].date()),
            target_session=str(dates[9].date()),
            model_id="m",
            source_hash="s",
            cost_bps=20,
            probability=0.6,
            horizon_sessions=5,
            calendar_id="c",
            calendar_verified=True,
        ),
        issued_at="2024-01-09T00:00:00Z",
    )
    service._settle(frame, list(dates[:10].date), "cash", True)
    assert service.store.snapshot()["outcomes"][0]["forward"] is False


def test_daily_worker_refreshes_only_configured_horizons_sequentially(tmp_path, monkeypatch):
    from datetime import datetime

    from alphasentry.prediction_service import PredictionService
    from alphasentry.repository import LocalRepository

    catalog = tmp_path / "catalog.json"
    catalog.write_text('{"cash":[]}')
    service = PredictionService(LocalRepository(catalog, tmp_path / "experiments"))
    service.configure_schedule(True)
    service.store.set_metadata("cash:5", {"symbols": ["NSE:ALPHA"]})
    calls = []
    monkeypatch.setattr(
        service,
        "refresh",
        lambda kind, symbols=None, **kwargs: calls.append(
            (kind, kwargs.get("horizon_sessions", 1))
        ),
    )
    service.run_scheduled(now=datetime(2026, 11, 13, 2, tzinfo=UTC))
    assert calls == [("cash", 1), ("cash", 5)]


@pytest.mark.parametrize(
    ("horizon_sessions", "failure", "expected_status"),
    [(5, "raised", "error"), (21, "unavailable", "unavailable")],
)
def test_scheduled_horizon_keeps_configuration_after_provider_failure(
    tmp_path, monkeypatch, horizon_sessions, failure, expected_status
):
    import json
    from datetime import datetime

    from alphasentry.prediction_service import PredictionService
    from alphasentry.repository import LocalRepository

    bars, dates = panel()
    symbols = ["NSE:ALPHA", "NSE:BETA"]
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"cash": [["NSE", "ALPHA", "Alpha"], ["NSE", "BETA", "Beta"]]}))
    repository = LocalRepository(catalog, tmp_path / "experiments")
    mode = {"failure": None}
    calls = []

    def history(symbol, as_of, limit):
        calls.append(symbol)
        if mode["failure"] == "raised" and symbol == "NSE:BETA":
            raise RuntimeError("Provider failed.")
        if mode["failure"] == "unavailable":
            return {"status": "unavailable", "unavailable_reason": "Provider cooldown."}
        selected = bars[bars.symbol.eq(symbol)]
        return {
            "status": "available",
            "source": "Test fixture",
            "last_session": str(dates[-1].date()),
            "bars": [
                {
                    "time": int(row.session.timestamp()),
                    **{
                        key: float(getattr(row, key))
                        for key in ("open", "high", "low", "close", "volume")
                    },
                }
                for row in selected.itertuples()
            ],
        }

    monkeypatch.setattr(repository, "historical_bars", history)
    service = PredictionService(repository)
    key = f"cash:{horizon_sessions}"
    ready = service.refresh("cash", list(reversed(symbols)), horizon_sessions=horizon_sessions)
    assert ready["metadata"][key]["status"] == "ready"
    assert ready["metadata"][key]["symbols"] == symbols
    assert ready["metadata"][key]["horizon_sessions"] == horizon_sessions
    with pytest.raises(ValueError, match="At most eight"):
        service.refresh(
            "cash", [f"NSE:{index}" for index in range(9)], horizon_sessions=horizon_sessions
        )
    assert service.snapshot()["metadata"][key]["symbols"] == symbols
    service.configure_schedule(True)
    mode["failure"] = failure
    calls.clear()

    first = datetime(2026, 11, 13, 2, tzinfo=UTC)
    service.run_scheduled(now=first)
    failed = service.snapshot()["metadata"][key]
    assert failed["status"] == expected_status
    assert failed["symbols"] == symbols
    assert failed["horizon_sessions"] == horizon_sessions
    assert calls == symbols
    if failure == "unavailable":
        assert failed["sources"] == []
        assert failed["errors"] == [
            "NSE:ALPHA: Provider cooldown.",
            "NSE:BETA: Provider cooldown.",
        ]
        assert failed["gainers"] == []
    else:
        assert failed["errors"] == ["Provider failed."]

    service.run_scheduled(now=first)
    assert calls == symbols
    service.run_scheduled(now=datetime(2026, 11, 14, 2, tzinfo=UTC))
    assert calls == symbols + symbols


def test_verified_calendar_still_uses_public_reference_observation_watermark(tmp_path, monkeypatch):
    import json

    from alphasentry.prediction_service import PredictionService
    from alphasentry.repository import LocalRepository

    frame, dates = single()
    stale = frame.loc[frame.session.lt(dates[-1])]
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"cash": [["NSE", "ALPHA", "Alpha"]]}), encoding="utf-8")
    calendar = tmp_path / "calendar.json"
    calendar.write_text(
        json.dumps(
            {
                "source": "Verified fixture calendar",
                "verified": True,
                "sessions": [value.date().isoformat() for value in dates],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("ALPHASENTRY_CALENDAR_PATH", str(calendar))
    repository = LocalRepository(catalog, tmp_path / "experiments", public_history=True)
    calls = []

    def response(selected):
        return {
            "status": "available",
            "source": "Fixture",
            "last_session": str(selected.session.max().date()),
            "bars": [
                {
                    "time": int(row.session.timestamp()),
                    **{
                        key: float(getattr(row, key))
                        for key in ("open", "high", "low", "close", "volume")
                    },
                }
                for row in selected.itertuples()
            ],
        }

    def history(symbol, as_of, limit):
        calls.append(symbol)
        return response(stale)

    def reference(as_of, limit):
        calls.append("NSE:NIFTY 50")
        return response(frame)

    monkeypatch.setattr(repository, "historical_bars", history)
    monkeypatch.setattr(repository, "public_reference_bars", reference)
    service = PredictionService(repository)
    with pytest.raises(ValueError, match="Latest data lacks"):
        service.refresh("cash", ["NSE:ALPHA"])
    assert calls == ["NSE:ALPHA", "NSE:NIFTY 50"]
    assert service.store.snapshot()["predictions"] == []


@pytest.mark.parametrize("requested", [["NSE:ALPHA"], ["NSE:BETA"]])
def test_local_refresh_settles_missing_unrequested_same_kind_forecast(
    tmp_path, monkeypatch, requested
):
    import json

    from alphasentry.data import sha256_file
    from alphasentry.prediction_service import PredictionService
    from alphasentry.repository import LocalRepository

    frame, dates = single()
    catalog = tmp_path / "catalog.json"
    catalog.write_text(
        json.dumps({"cash": [["NSE", "ALPHA", "Alpha"], ["NSE", "BETA", "Beta"]]}), encoding="utf-8"
    )
    bars = tmp_path / "daily.csv"
    export = frame.assign(
        session=frame.session.dt.date.astype(str),
        high=frame.high.round(4),
        low=frame.low.round(4),
        open=frame.open.round(4),
        close=frame.close.round(4),
    )
    bars.write_text(
        export[["symbol", "session", "open", "high", "low", "close", "volume"]].to_csv(
            index=False, lineterminator="\n"
        ),
        encoding="utf-8",
    )
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "source": "Fixture",
                "data_mode": "historical",
                "retrieved_at": "2026-11-24T00:00:00+00:00",
                "licence_notes": "Software test only",
                "price_adjustment": "Fixture",
                "universe_policy": "Fixture",
                "sha256": sha256_file(bars),
                "coverage_start": export.session.min(),
                "coverage_end": export.session.max(),
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("ALPHASENTRY_BARS_PATH", str(bars))
    monkeypatch.setenv("ALPHASENTRY_MANIFEST_PATH", str(manifest))
    service = PredictionService(LocalRepository(catalog, tmp_path / "experiments"))
    service.store.record(
        {
            "symbol": "NSE:BETA",
            "kind": "cash",
            "as_of": str(dates[-3].date()),
            "entry_session": str(dates[-2].date()),
            "target_session": str(dates[-2].date()),
            "model_id": "old",
            "source_hash": "old",
            "cost_bps": 20,
            "probability": 0.6,
            "horizon_sessions": 1,
            "calendar_id": "old",
            "calendar_verified": False,
        }
    )
    service.refresh("cash", requested)
    outcome = service.store.snapshot()["outcomes"][0]
    assert outcome["status"] == "missing"
    assert outcome["session"] == str(dates[-2].date())


def test_local_bundle_uses_its_own_observed_sessions_not_a_remote_reference(tmp_path, monkeypatch):
    import json

    from alphasentry.data import sha256_file
    from alphasentry.prediction_service import PredictionService
    from alphasentry.repository import LocalRepository

    frame, dates = panel()
    missing_selected_session = dates[-50]
    frame = frame.loc[frame.session.le(dates[-2])]
    frame = frame.loc[~(frame.symbol.eq("NSE:ALPHA") & frame.session.eq(missing_selected_session))]
    catalog = tmp_path / "catalog.json"
    catalog.write_text(
        json.dumps({"cash": [["NSE", "ALPHA", "Alpha"], ["NSE", "BETA", "Beta"]]}), encoding="utf-8"
    )
    bars = tmp_path / "daily.csv"
    export = frame.assign(
        session=frame.session.dt.date.astype(str),
        high=frame.high.round(4),
        low=frame.low.round(4),
        open=frame.open.round(4),
        close=frame.close.round(4),
    )
    bars.write_text(
        export[["symbol", "session", "open", "high", "low", "close", "volume"]].to_csv(
            index=False, lineterminator="\n"
        ),
        encoding="utf-8",
    )
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "source": "Fixture",
                "data_mode": "historical",
                "retrieved_at": "2026-11-23T00:00:00+00:00",
                "licence_notes": "Software test only",
                "price_adjustment": "Fixture",
                "universe_policy": "Fixture",
                "sha256": sha256_file(bars),
                "coverage_start": export.session.min(),
                "coverage_end": export.session.max(),
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("ALPHASENTRY_BARS_PATH", str(bars))
    monkeypatch.setenv("ALPHASENTRY_MANIFEST_PATH", str(manifest))
    repository = LocalRepository(catalog, tmp_path / "state" / "experiments", public_history=True)
    monkeypatch.setattr(
        repository,
        "historical_bars",
        lambda *args, **kwargs: pytest.fail(
            "a local bundle must not request a remote reference calendar"
        ),
    )
    service = PredictionService(repository)
    state = service.refresh("cash", ["NSE:ALPHA"])
    metadata = state["metadata"]["cash"]
    assert metadata["status"] == "ready"
    assert "Observed dataset sessions" in metadata["calendar_source"]
    assert (
        missing_selected_session.date().isoformat()
        in state["models"][0]["calendar_snapshot"]["sessions"]
    )
    assert state["predictions"]
