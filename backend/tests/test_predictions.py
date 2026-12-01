import json
from datetime import UTC, datetime

import numpy as np
import pandas as pd
import pytest
from alphasentry.predictions import PredictionStore, digest, long_return, train_candidate


def panel():
    rng = np.random.default_rng(9)
    dates = pd.bdate_range("2024-01-01", periods=320)
    rows = []
    for symbol in ("NSE:ALPHA", "NSE:BETA"):
        close = 100.0
        for session in dates:
            opened = close
            close = opened * (1 + rng.normal(0, 0.012))
            rows.append(
                dict(
                    symbol=symbol,
                    session=session,
                    open=opened,
                    high=max(opened, close) * 1.01,
                    low=min(opened, close) * 0.99,
                    close=close,
                    volume=10000 + rng.integers(10000),
                )
            )
    return pd.DataFrame(rows), dates


def test_model_uses_real_input_values_and_reports_chronological_evidence():
    bars, dates = panel()
    result = train_candidate(bars, list(dates.date), cost_bps=20)
    assert result["forecasts"]
    assert all(0 <= row["probability"] <= 1 for row in result["forecasts"])
    assert result["metrics"]["sample_count"] > 0
    assert result["metrics"]["maximum_drawdown"] <= 0
    assert result["train_end"] < result["validation_start"] < result["test_start"]
    assert result["status"] == "research_only"
    assert all(row["as_of"] == dates[-1].date().isoformat() for row in result["forecasts"])


def test_missing_holdout_outcome_remains_visible_in_metrics():
    bars, dates = panel()
    selected = bars.loc[bars.symbol.eq("NSE:ALPHA") & bars.session.ne(dates[-20])]
    result = train_candidate(selected, list(dates.date), cost_bps=20)
    assert result["metrics"]["missing_selected_outcomes"] == 1
    assert result["metrics"]["unavailable_label_count"] == 1


def test_corrected_evaluation_gets_new_persisted_model_identity(tmp_path):
    bars, dates = panel()
    selected = bars.loc[bars.symbol.eq("NSE:ALPHA") & bars.session.ne(dates[-20])]
    corrected = train_candidate(selected, list(dates.date), cost_bps=20)
    legacy_record = {**corrected["model_record"], "schema_version": 2}
    legacy = {
        **corrected,
        "model_record": legacy_record,
        "model_id": digest(legacy_record),
        "metrics": {**corrected["metrics"], "missing_selected_outcomes": 0},
    }
    legacy["model_id"] = digest(legacy_record)[:24]
    store = PredictionStore(tmp_path / "predictions.sqlite3")
    store.save_model(legacy)
    store.save_model(corrected)
    models = store.snapshot()["models"]
    assert len(models) == 2
    current = next(model for model in models if model["model_id"] == corrected["model_id"])
    assert current["metrics"]["missing_selected_outcomes"] == 1


def test_terminal_missing_symbol_is_counted_and_not_forecast_again():
    bars, dates = panel()
    bars = bars.loc[~(bars.symbol.eq("NSE:ALPHA") & bars.session.eq(dates[-1]))]
    result = train_candidate(
        bars, list(dates.date), cost_bps=20, observation_as_of=dates[-1].date()
    )
    assert result["metrics"]["missing_selected_outcomes"] == 1
    assert result["metrics"]["unavailable_label_count"] == 1
    assert [row["symbol"] for row in result["forecasts"]] == ["NSE:BETA"]
    assert result["as_of"] == dates[-1].date().isoformat()


def test_insufficient_data_does_not_make_probabilities():
    bars, dates = panel()
    with pytest.raises(ValueError, match="history"):
        train_candidate(bars[bars.session.isin(dates[:30])], list(dates[:30].date), cost_bps=20)


def test_option_total_loss_and_non_executable_entries_are_distinct():
    assert long_return(10, 0, 100, kind="option", cost_bps=100)["net_return"] == -1.01
    assert long_return(0, 10, 100, kind="option", cost_bps=100)["status"] == "unfilled"
    assert long_return(100, 110, 0, kind="future", cost_bps=10)["status"] == "unfilled"
    assert long_return(100, 110, 100, kind="future", cost_bps=10)["return_basis"] == "notional"


def test_forecasts_are_idempotent_and_outcomes_do_not_rewrite_original(tmp_path):
    store = PredictionStore(tmp_path / "predictions.sqlite3")
    row = dict(
        symbol="NSE:ALPHA",
        kind="cash",
        as_of="2026-11-03",
        model_id="model-a",
        probability=0.7,
        cost_bps=20,
        source_hash="data-a",
    )
    identifier = store.record(row, issued_at="2026-11-04T02:00:00+00:00")
    assert store.record(row, issued_at="2026-11-04T03:00:00+00:00") == identifier
    revised = {**row, "probability": 0.99}
    with pytest.raises(ValueError, match="immutable"):
        store.record(revised)
    store.settle(
        identifier,
        {
            "session": "2026-11-04",
            "status": "observed",
            "net_return": -0.02,
            "source_hash": "bar-a",
        },
    )
    store.settle(
        identifier,
        {
            "session": "2026-11-04",
            "status": "observed",
            "net_return": -0.02,
            "source_hash": "bar-a",
        },
    )
    saved = store.snapshot()
    assert len(saved["predictions"]) == 1
    assert saved["predictions"][0]["probability"] == 0.7
    assert saved["predictions"][0]["issued_at"] == "2026-11-04T02:00:00+00:00"
    assert len(saved["outcomes"]) == 1


def test_service_records_candidates_without_calling_them_validated(tmp_path, monkeypatch):
    from alphasentry.prediction_service import PredictionService
    from alphasentry.repository import LocalRepository

    bars, dates = panel()
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"cash": [["NSE", "ALPHA", "Alpha"], ["NSE", "BETA", "Beta"]]}))
    repo = LocalRepository(catalog, tmp_path / "experiments")

    def history(symbol, as_of, limit):
        selected = bars[bars.symbol.eq(symbol)]
        return dict(
            status="available",
            source="Test fixture",
            warnings=[],
            last_session=str(dates[-1].date()),
            bars=[
                {
                    "time": int(row.session.timestamp()),
                    **{
                        key: float(getattr(row, key))
                        for key in ("open", "high", "low", "close", "volume")
                    },
                }
                for row in selected.itertuples()
            ],
        )

    monkeypatch.setattr(repo, "historical_bars", history)
    service = PredictionService(repo)
    result = service.refresh("cash", ["NSE:ALPHA", "NSE:BETA"])
    assert len(result["predictions"]) == 2
    assert result["models"][0]["status"] == "research_only"
    assert result["metadata"]["cash"]["calendar_verified"] is False
    assert len(result["metadata"]["cash"]["gainers"]) == 2
    assert len(service.refresh("cash", ["NSE:BETA", "NSE:ALPHA"])["predictions"]) == 2


def test_promotion_never_uses_profit_alone():
    from alphasentry.prediction_service import promotion_verdict

    metrics = {
        "brier_score": 0.1,
        "prevalence_brier": 0.25,
        "precision_at_k": 0.8,
        "prior_return_precision_at_k": 0.4,
        "double_cost_mean_return": 0.1,
        "missing_selected_outcomes": 0,
    }
    assert (
        promotion_verdict(metrics, calendar_verified=False, forward_count=1000) == "research_only"
    )
    assert promotion_verdict(metrics, calendar_verified=True, forward_count=0) == "research_only"


def test_prediction_api_has_real_asset_gates_and_rejects_bad_identifiers(tmp_path):
    from alphasentry.api import create_app
    from alphasentry.repository import LocalRepository
    from fastapi.testclient import TestClient

    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"cash": [["NSE", "ALPHA", "Alpha"]]}))
    client = TestClient(create_app(LocalRepository(catalog, tmp_path / "experiments")))
    assert client.get("/api/predictions").status_code == 200
    response = client.post("/api/predictions/refresh", json={"kind": "option"})
    assert response.status_code == 200
    assert response.json()["predictions"] == []
    assert response.json()["metadata"]["option"]["status"] == "unavailable"
    assert (
        client.post(
            "/api/predictions/refresh", json={"kind": "cash", "symbols": ["https://other.example"]}
        ).status_code
        == 422
    )


def test_only_flat_zero_volume_rows_outside_reference_calendar_can_be_excluded():
    from alphasentry.prediction_service import reconcile_observed_calendar

    frame = pd.DataFrame(
        [
            dict(
                symbol="NSE:A",
                session=pd.Timestamp("2026-01-14"),
                open=10,
                high=11,
                low=9,
                close=10,
                volume=100,
            ),
            dict(
                symbol="NSE:A",
                session=pd.Timestamp("2026-01-15"),
                open=10,
                high=10,
                low=10,
                close=10,
                volume=0,
            ),
        ]
    )
    cleaned, excluded = reconcile_observed_calendar(frame, [pd.Timestamp("2026-01-14").date()])
    assert len(cleaned) == 1
    assert excluded == ["2026-01-15"]
    frame.loc[1, "volume"] = 100
    with pytest.raises(ValueError, match="reference calendar"):
        reconcile_observed_calendar(frame, [pd.Timestamp("2026-01-14").date()])


def test_daily_learning_is_opt_in_and_runs_at_most_once_per_day(tmp_path, monkeypatch):
    from alphasentry.prediction_service import PredictionService
    from alphasentry.repository import LocalRepository

    catalog = tmp_path / "catalog.json"
    catalog.write_text('{"cash":[]}')
    service = PredictionService(LocalRepository(catalog, tmp_path / "experiments"))
    calls = []
    monkeypatch.setattr(service, "refresh", lambda kind, symbols=None: calls.append(kind))
    now = datetime(2026, 11, 4, 2, tzinfo=UTC)
    service.run_scheduled(now=now)
    assert calls == []
    service.configure_schedule(True)
    service.run_scheduled(now=now)
    service.run_scheduled(now=now)
    assert calls == ["cash"]
    assert service.snapshot()["schedule"]["enabled"] is True


def test_options_train_on_pooled_contract_history_not_only_selected_expiry(tmp_path, monkeypatch):
    from alphasentry.data import sha256_file
    from alphasentry.prediction_service import PredictionService
    from alphasentry.repository import LocalRepository

    bars, dates = panel()
    old = bars[bars.symbol.eq("NSE:ALPHA") & bars.session.le(dates[270])].copy()
    new = bars[bars.symbol.eq("NSE:BETA") & bars.session.ge(dates[220])].copy()
    old["symbol"] = "NFO:OLD25DEC100CE"
    new["symbol"] = "NFO:NEW26DEC100CE"
    data = pd.concat([old, new]).sort_values(["session", "symbol"])
    csv = tmp_path / "daily.csv"
    data.to_csv(csv, index=False, date_format="%Y-%m-%d")
    catalog = tmp_path / "catalog.json"
    catalog.write_text(
        json.dumps(
            {
                "derivatives": [
                    ["NFO", "OLD25DEC100CE", "ALPHA", "2025-12-31", 100, 50, "CE"],
                    ["NFO", "NEW26DEC100CE", "ALPHA", "2026-12-31", 100, 50, "CE"],
                ]
            }
        )
    )
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            dict(
                source="Test contract data",
                data_mode="historical",
                retrieved_at="2026-11-04T00:00:00+00:00",
                licence_notes="Test only",
                price_adjustment="Test",
                universe_policy="Test",
                coverage_start=str(dates[0].date()),
                coverage_end=str(dates[-1].date()),
                sha256=sha256_file(csv),
            )
        )
    )
    monkeypatch.setenv("ALPHASENTRY_BARS_PATH", str(csv))
    monkeypatch.setenv("ALPHASENTRY_MANIFEST_PATH", str(manifest))
    service = PredictionService(LocalRepository(catalog, tmp_path / "experiments"))
    state = service.refresh("option", ["NFO:NEW26DEC100CE"])
    assert state["metadata"]["option"]["training_instrument_count"] == 2
    assert len(state["predictions"]) == 1
    assert state["predictions"][0]["return_basis"] == "premium"


def test_zero_option_close_is_a_label_only_for_matching_expiry():
    from alphasentry.predictions import _research_panel

    bars, dates = panel()
    bars = bars[bars.symbol.eq("NSE:ALPHA")].copy()
    bars.loc[bars.session.eq(dates[-1]), ["close", "low"]] = 0
    verified = _research_panel(
        bars, list(dates.date), 100, "option", {"NSE:ALPHA": str(dates[-1].date())}
    )
    assert verified.iloc[-1].net_return == -1.01
    unknown = _research_panel(bars, list(dates.date), 100, "option", {})
    assert pd.isna(unknown.iloc[-1].net_return)


def test_forward_gate_deduplicates_outcome_revisions_and_separates_assets():
    from alphasentry.prediction_service import count_forward_outcomes

    forecasts = [
        {
            "id": "a",
            "kind": "cash",
            "cost_bps": 20,
            "symbol": "NSE:A",
            "as_of": "2026-11-03",
            "target_session": "2026-11-04",
        },
        {
            "id": "b",
            "kind": "option",
            "cost_bps": 100,
            "symbol": "NFO:B",
            "as_of": "2026-11-03",
            "target_session": "2026-11-04",
        },
    ]
    outcomes = [
        {"prediction_id": "a", "forward": True, "status": "observed"},
        {"prediction_id": "a", "forward": True, "status": "observed"},
        {"prediction_id": "b", "forward": True, "status": "observed"},
    ]
    assert count_forward_outcomes(forecasts, outcomes, "cash", 20) == 1


@pytest.mark.parametrize("defect", ["unordered", "time", "timezone", "source"])
def test_rejected_calendar_cannot_write_outcomes(tmp_path, monkeypatch, defect):
    from alphasentry.prediction_service import PredictionService
    from alphasentry.repository import LocalRepository

    bars, dates = panel()
    catalog = tmp_path / "catalog.json"
    catalog.write_text(json.dumps({"cash": [["NSE", "ALPHA", "Alpha"], ["NSE", "BETA", "Beta"]]}))
    repo = LocalRepository(catalog, tmp_path / "experiments")

    def history(symbol, as_of, limit):
        selected = bars[bars.symbol.eq(symbol)]
        return dict(
            status="available",
            source="Test",
            last_session=str(dates[-1].date()),
            bars=[
                {
                    "time": int(row.session.timestamp()),
                    **{
                        k: float(getattr(row, k))
                        for k in ("open", "high", "low", "close", "volume")
                    },
                }
                for row in selected.itertuples()
            ],
        )

    monkeypatch.setattr(repo, "historical_bars", history)
    calendar = tmp_path / "calendar.json"
    values = list(dates.strftime("%Y-%m-%d"))
    if defect == "unordered":
        values[-2:] = reversed(values[-2:])
    if defect == "time":
        values = [value + "T12:00:00" for value in values]
    if defect == "timezone":
        values = [value + "T00:00:00Z" for value in values]
    calendar.write_text(
        json.dumps(
            {
                "source": {"bad": "source"} if defect == "source" else "Test calendar",
                "verified": True,
                "sessions": values,
            }
        )
    )
    monkeypatch.setenv("ALPHASENTRY_CALENDAR_PATH", str(calendar))
    service = PredictionService(repo)
    service.store.record(
        dict(
            symbol="NSE:ALPHA",
            kind="cash",
            as_of=str(dates[-3].date()),
            target_session=str(dates[-2].date()),
            calendar_id="old",
            calendar_verified=True,
            model_id="old",
            source_hash="d",
            cost_bps=20,
            probability=0.7,
        )
    )
    with pytest.raises(ValueError):
        service.refresh("cash", ["NSE:ALPHA", "NSE:BETA"])
    assert service.store.snapshot()["outcomes"] == []


def test_target_and_calendar_version_are_immutable(tmp_path):
    store = PredictionStore(tmp_path / "db.sqlite3")
    row = dict(
        symbol="NSE:A",
        kind="cash",
        as_of="2026-11-03",
        target_session="2026-11-04",
        calendar_id="c1",
        calendar_verified=False,
        model_id="m",
        source_hash="d",
        cost_bps=20,
        probability=0.7,
    )
    one = store.record(row)
    two = store.record({**row, "calendar_id": "c2", "calendar_verified": True})
    assert one != two
    with pytest.raises(ValueError, match="target"):
        store.settle(
            one,
            {"session": "2026-11-05", "status": "observed", "net_return": 0.1, "source_hash": "b"},
        )
    assert store.snapshot()["outcomes"] == []


def test_observed_target_binding_cannot_move_after_calendar_correction(tmp_path):
    store = PredictionStore(tmp_path / "db.sqlite3")
    identifier = store.record(
        dict(
            symbol="NSE:A",
            kind="cash",
            as_of="2026-11-03",
            target_session=None,
            calendar_id="c1",
            calendar_verified=False,
            model_id="m",
            source_hash="d",
            cost_bps=20,
            probability=0.7,
        )
    )
    store.settle(
        identifier,
        {"session": "2026-11-04", "status": "observed", "net_return": 0.1, "source_hash": "b"},
    )
    with pytest.raises(ValueError, match="target"):
        store.settle(
            identifier,
            {"session": "2026-11-05", "status": "observed", "net_return": 0.2, "source_hash": "c"},
        )


def test_multiple_model_versions_do_not_multiply_forward_evidence():
    from alphasentry.prediction_service import count_forward_outcomes

    common = dict(
        symbol="NSE:A", as_of="2026-11-03", target_session="2026-11-04", kind="cash", cost_bps=20
    )
    forecasts = [dict(common, id="one"), dict(common, id="two")]
    outcomes = [
        dict(prediction_id="one", forward=True, status="observed"),
        dict(prediction_id="two", forward=True, status="observed"),
    ]
    assert count_forward_outcomes(forecasts, outcomes, "cash", 20) == 1
