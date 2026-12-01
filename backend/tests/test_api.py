from __future__ import annotations

import json
from pathlib import Path

import pytest
from alphasentry.api import create_app
from alphasentry.repository import LocalRepository
from fastapi.testclient import TestClient

PROVENANCE_FIELDS = {
    "data_mode",
    "as_of",
    "dataset_id",
    "experiment_id",
    "model_id",
    "score_semantics",
    "assumptions",
    "unavailable_reason",
}


@pytest.fixture
def catalog_path(tmp_path: Path) -> Path:
    path = tmp_path / "catalog.json"
    path.write_text(
        json.dumps(
            {
                "meta": {"source": "synthetic-test-catalog"},
                "cash": [
                    ["NSE", "ALPHA", "Alpha Industries"],
                    ["NSE", "BETA", "Beta Systems"],
                ],
                "indices": [["NSE", "NIFTY 50", "Nifty 50"]],
                "derivatives": [["NFO", "ALPHA26DEC100CE", "ALPHA", "2026-12-31", 100, 25, "CE"]],
            }
        ),
        encoding="utf-8",
    )
    return path


def make_client(
    tmp_path: Path,
    catalog_path: Path,
    *,
    dataset_id: str | None = None,
    model_id: str | None = None,
    research_experiment_id: str | None = None,
) -> TestClient:
    repository = LocalRepository(
        catalog_path=catalog_path,
        artifacts_directory=tmp_path / "experiments",
        dataset_id=dataset_id,
        model_id=model_id,
        research_experiment_id=research_experiment_id,
    )
    return TestClient(create_app(repository))


def test_health_and_instrument_pagination(tmp_path: Path, catalog_path: Path) -> None:
    client = make_client(tmp_path, catalog_path)

    assert client.get("/api/health").json() == {"status": "ok"}
    first = client.get("/api/instruments", params={"query": "a", "limit": 1})
    second = client.get(
        "/api/instruments",
        params={"query": "a", "limit": 1, "cursor": first.json()["next_cursor"]},
    )

    assert first.status_code == 200
    assert len(first.json()["items"]) == 1
    assert first.json()["next_cursor"] == "1"
    assert second.status_code == 200
    assert second.json()["items"][0]["id"] != first.json()["items"][0]["id"]


@pytest.mark.parametrize("limit", [0, 101])
def test_rejects_pagination_bounds(tmp_path: Path, catalog_path: Path, limit: int) -> None:
    client = make_client(tmp_path, catalog_path)

    assert client.get("/api/instruments", params={"limit": limit}).status_code == 422


def test_rejects_malformed_cursor(tmp_path: Path, catalog_path: Path) -> None:
    client = make_client(tmp_path, catalog_path)

    response = client.get("/api/instruments", params={"cursor": "next"})

    assert response.status_code == 400


def test_rejects_malformed_identifier_and_date(tmp_path: Path, catalog_path: Path) -> None:
    client = make_client(tmp_path, catalog_path)

    assert client.get("/api/research/BAD", params={"as_of": "2024-01-01"}).status_code == 422
    assert client.get("/api/research/NSE:ALPHA", params={"as_of": "not-a-date"}).status_code == 422


def test_unsupported_instrument_returns_not_found(tmp_path: Path, catalog_path: Path) -> None:
    client = make_client(tmp_path, catalog_path)

    response = client.get("/api/research/NSE:UNKNOWN", params={"as_of": "2024-01-01"})

    assert response.status_code == 404
    assert response.json()["detail"] == "Instrument not found."


def test_missing_model_returns_unavailable_not_prediction(
    tmp_path: Path, catalog_path: Path
) -> None:
    client = make_client(tmp_path, catalog_path, dataset_id="daily-bars-test")

    response = client.get("/api/research/NSE:ALPHA", params={"as_of": "2024-01-01"})
    payload = response.json()

    assert response.status_code == 200
    assert payload["status"] == "unavailable"
    assert payload["prediction"] is None
    assert payload["unavailable_reason"] == "No saved model experiment is configured."
    assert PROVENANCE_FIELDS.issubset(payload)


def test_missing_experiment_returns_not_found(tmp_path: Path, catalog_path: Path) -> None:
    client = make_client(tmp_path, catalog_path)

    response = client.get("/api/experiments/aaaaaaaaaaaaaaaa")

    assert response.status_code == 404
    assert response.json()["detail"] == "Experiment not found."
    assert client.get("/api/experiments/not-valid").status_code == 422


def test_synthetic_response_is_explicit(tmp_path: Path, catalog_path: Path) -> None:
    client = make_client(tmp_path, catalog_path)

    response = client.post(
        "/api/options/value",
        json={
            "as_of": "2026-10-31",
            "spot": 100,
            "strike": 105,
            "years": 0.25,
            "volatility": 0.2,
            "option_type": "CE",
            "rate": 0.06,
        },
    )
    payload = response.json()

    assert response.status_code == 200
    assert payload["data_mode"] == "synthetic"
    assert payload["model_id"] == "black-scholes-v1"
    assert payload["score_semantics"] == "Deterministic model value, not a market quote."
    assert payload["valuation"]["premium"] > 0
    assert PROVENANCE_FIELDS.issubset(payload)


def test_invalid_option_legs_are_rejected(tmp_path: Path, catalog_path: Path) -> None:
    client = make_client(tmp_path, catalog_path)
    payload = {
        "as_of": "2026-10-31",
        "underlying_price": 106,
        "legs": [
            {
                "underlying": "NSE:ALPHA",
                "expiry": "2026-12-31",
                "option_type": "CE",
                "strike": 100,
                "side": 0,
                "lot_size": 25,
                "lots": 1,
                "entry_premium": 10,
            }
        ],
    }

    assert client.post("/api/options/payoff", json=payload).status_code == 422


def test_mixed_option_underlyings_are_rejected(tmp_path: Path, catalog_path: Path) -> None:
    client = make_client(tmp_path, catalog_path)
    payload = {
        "as_of": "2026-10-31",
        "underlying_price": 106,
        "legs": [
            {
                "underlying": "NSE:ALPHA",
                "expiry": "2026-12-31",
                "option_type": "CE",
                "strike": 100,
                "side": 1,
                "lot_size": 25,
                "lots": 1,
                "entry_premium": 10,
            },
            {
                "underlying": "NSE:BETA",
                "expiry": "2026-12-31",
                "option_type": "CE",
                "strike": 110,
                "side": -1,
                "lot_size": 25,
                "lots": 1,
                "entry_premium": 4,
            },
        ],
    }

    response = client.post("/api/options/payoff", json=payload)

    assert response.status_code == 422
    assert "underlying" in response.json()["detail"]


def test_model_chain_uses_exact_underlying_and_python_valuation(
    tmp_path: Path, catalog_path: Path
) -> None:
    from datetime import date

    from alphasentry.options import price_european

    client = make_client(tmp_path, catalog_path)
    request = {
        "instrument": "NFO:ALPHA26DEC100CE",
        "as_of": "2026-10-31",
        "spot": 100,
        "volatility": 0.2,
        "rate": 0.06,
    }
    response = client.post("/api/options/chain", json=request)
    assert response.status_code == 200
    payload = response.json()
    assert payload["underlying"] == "NSE:ALPHA"
    assert payload["expiry"] == "2026-12-31"
    assert payload["data_mode"] == "synthetic"
    assert PROVENANCE_FIELDS.issubset(payload)
    assert len(payload["contracts"]) == 1
    contract = payload["contracts"][0]
    assert contract["id"] == request["instrument"]
    expected = price_european(
        100, 100, (date(2026, 12, 31) - date(2026, 10, 31)).days / 365, 0.2, "CE", 0.06
    )
    assert contract["valuation"]["premium"] == pytest.approx(expected.premium)
    assert contract["lot_size"] == 25
    request["instrument"] = "NSE:BETA"
    unavailable = client.post("/api/options/chain", json=request).json()
    assert unavailable["contracts"] == []
    assert unavailable["unavailable_reason"]
    request["instrument"] = "BSE:ALPHA"
    assert client.post("/api/options/chain", json=request).status_code == 404


def test_model_chain_rejects_invalid_inputs_and_expired_contract(
    tmp_path: Path, catalog_path: Path
) -> None:
    client = make_client(tmp_path, catalog_path)
    request = {
        "instrument": "NFO:ALPHA26DEC100CE",
        "as_of": "2027-01-01",
        "spot": 100,
        "volatility": 0.2,
    }
    expired = client.post("/api/options/chain", json=request)
    assert expired.status_code == 200
    assert expired.json()["contracts"] == []
    assert "expiry" in expired.json()["unavailable_reason"].lower()
    request["volatility"] = 0
    assert client.post("/api/options/chain", json=request).status_code == 422


def test_payoff_curve_contains_exact_strikes_and_breakevens(
    tmp_path: Path, catalog_path: Path
) -> None:
    from datetime import date

    from alphasentry.options import OptionLeg, expiry_payoff

    client = make_client(tmp_path, catalog_path)
    leg = {
        "underlying": "NSE:ALPHA",
        "expiry": "2026-12-31",
        "option_type": "CE",
        "strike": 100,
        "side": -1,
        "lot_size": 25,
        "lots": 2,
        "entry_premium": 10,
    }
    response = client.post(
        "/api/options/payoff", json={"as_of": "2026-10-31", "underlying_price": 106, "legs": [leg]}
    )
    assert response.status_code == 200
    result = response.json()
    assert result["bounds"]["maximum_loss"] is None
    assert result["payoff"] == 200
    assert {100, 106, 110}.issubset({point["price"] for point in result["curve"]})
    python_leg = OptionLeg(**{**leg, "expiry": date(2026, 12, 31)})
    for point in result["curve"]:
        assert point["payoff"] == expiry_payoff([python_leg], point["price"])


def saved_artifact(tmp_path: Path) -> None:
    directory = tmp_path / "experiments" / "aaaaaaaaaaaaaaaa"
    directory.mkdir(parents=True)
    artifact = {
        "experiment_id": "aaaaaaaaaaaaaaaa",
        "data": {
            "data_mode": "synthetic",
            "source": "generated fixture",
            "sha256": "b" * 64,
            "coverage_start": "2024-01-01",
            "coverage_end": "2024-01-31",
        },
        "config": {"model_kind": "logistic"},
        "hashes": {"data_sha256": "b" * 64},
    }
    (directory / "manifest.json").write_text(json.dumps(artifact), encoding="utf-8")
    (directory / "metrics.json").write_text("{}", encoding="utf-8")
    (directory / "predictions.csv").write_text(
        "symbol,session,probability\nNSE:ALPHA,2024-01-30,0.625\n", encoding="utf-8"
    )


def test_research_uses_explicit_artifact_provenance_not_hash_guess(
    tmp_path: Path, catalog_path: Path
) -> None:
    saved_artifact(tmp_path)
    client = make_client(
        tmp_path,
        catalog_path,
        dataset_id="b" * 64,
        model_id="logistic",
        research_experiment_id="aaaaaaaaaaaaaaaa",
    )
    research = client.get("/api/research/NSE:ALPHA", params={"as_of": "2024-01-30"}).json()
    experiment = client.get("/api/experiments/aaaaaaaaaaaaaaaa").json()
    assert research["status"] == "available"
    assert research["data_mode"] == experiment["data_mode"] == "synthetic"
    assert research["dataset_id"] == experiment["dataset_id"] == "b" * 64


@pytest.mark.parametrize(
    ("dataset_id", "model_id"), [("c" * 64, "logistic"), ("b" * 64, "another-model")]
)
def test_mismatched_research_identity_is_unavailable(
    tmp_path: Path, catalog_path: Path, dataset_id: str, model_id: str
) -> None:
    saved_artifact(tmp_path)
    client = make_client(
        tmp_path,
        catalog_path,
        dataset_id=dataset_id,
        model_id=model_id,
        research_experiment_id="aaaaaaaaaaaaaaaa",
    )
    payload = client.get("/api/research/NSE:ALPHA", params={"as_of": "2024-01-30"}).json()
    assert payload["status"] == "unavailable"
    assert payload["prediction"] is None
    assert "identity" in payload["unavailable_reason"].lower()


def test_legacy_artifact_without_explicit_mode_is_not_guessed(
    tmp_path: Path, catalog_path: Path
) -> None:
    saved_artifact(tmp_path)
    path = tmp_path / "experiments" / "aaaaaaaaaaaaaaaa" / "manifest.json"
    payload = json.loads(path.read_text())
    del payload["data"]["data_mode"]
    path.write_text(json.dumps(payload), encoding="utf-8")
    client = make_client(
        tmp_path,
        catalog_path,
        dataset_id="b" * 64,
        model_id="logistic",
        research_experiment_id="aaaaaaaaaaaaaaaa",
    )
    assert client.get("/api/experiments/aaaaaaaaaaaaaaaa").status_code == 422
    assert (
        client.get("/api/research/NSE:ALPHA", params={"as_of": "2024-01-30"}).json()["status"]
        == "unavailable"
    )


def test_index_symbol_with_spaces_survives_api_identity_validation(
    tmp_path: Path, catalog_path: Path
) -> None:
    client = make_client(tmp_path, catalog_path)
    response = client.get("/api/research/NSE:NIFTY%2050", params={"as_of": "2024-01-30"})
    assert response.status_code == 200
    assert response.json()["symbol"] == "NSE:NIFTY 50"


@pytest.mark.parametrize("bad_data", [None, [], {"source": "synthetic"}])
def test_malformed_artifact_provenance_is_rejected(
    tmp_path: Path, catalog_path: Path, bad_data
) -> None:
    saved_artifact(tmp_path)
    path = tmp_path / "experiments" / "aaaaaaaaaaaaaaaa" / "manifest.json"
    payload = json.loads(path.read_text())
    payload["data"] = bad_data
    path.write_text(json.dumps(payload), encoding="utf-8")
    client = make_client(tmp_path, catalog_path)
    assert client.get("/api/experiments/aaaaaaaaaaaaaaaa").status_code == 422
