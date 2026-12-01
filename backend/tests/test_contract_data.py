"""Contract import checks use publication-safe fixtures, never market evidence."""

import json

import pytest
from alphasentry.data import sha256_file
from alphasentry.repository import LocalRepository


def bundle(tmp_path):
    catalog = tmp_path / "catalog.json"
    payload = {
        "cash": [["NSE", "ALPHA", "Alpha"]],
        "derivatives": [
            ["NFO", "ALPHA26NOV100CE", "ALPHA", "2026-11-27", 100, 25, "CE"],
            ["NFO", "ALPHA26NOVFUT", "ALPHA", "2026-11-27", 0, 25, "FUT"],
        ],
    }
    catalog.write_text(json.dumps(payload), encoding="utf-8")
    bars = tmp_path / "daily.csv"
    bars.write_text(
        "symbol,session,open,high,low,close,volume\n"
        "NSE:ALPHA,2026-11-12,100,110,90,105,1000\n"
        "NFO:ALPHA26NOV100CE,2026-11-12,10,12,9,11,50\n"
        "NFO:ALPHA26NOVFUT,2026-11-12,100,110,90,105,50\n",
        encoding="utf-8",
    )
    metadata = {
        "source": "Synthetic import fixture",
        "data_mode": "historical",
        "retrieved_at": "2026-11-13T00:00:00+00:00",
        "licence_notes": "Software test only",
        "price_adjustment": "Fixture",
        "universe_policy": "Three fixtures, not market evidence",
        "sha256": sha256_file(bars),
        "coverage_start": "2026-11-12",
        "coverage_end": "2026-11-12",
    }
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(metadata), encoding="utf-8")
    return LocalRepository(catalog, tmp_path / "never-created"), bars, manifest, payload, metadata


def test_explicit_local_paths_do_not_depend_on_or_change_environment(tmp_path, monkeypatch):
    repo, bars, manifest, *_ = bundle(tmp_path)
    monkeypatch.setenv("ALPHASENTRY_BARS_PATH", "unrelated.csv")
    monkeypatch.setenv("ALPHASENTRY_MANIFEST_PATH", "unrelated.json")
    import os

    before = dict(os.environ)
    _, frame = repo.load_local_history(bars_path=bars, manifest_path=manifest)
    assert set(frame.symbol) == {"NSE:ALPHA", "NFO:ALPHA26NOV100CE", "NFO:ALPHA26NOVFUT"}
    assert dict(os.environ) == before
    assert not repo.artifacts_directory.exists()


@pytest.mark.parametrize("explicit", ["bars", "manifest"])
def test_partial_explicit_paths_cannot_borrow_environment(tmp_path, monkeypatch, explicit):
    repo, bars, manifest, *_ = bundle(tmp_path)
    monkeypatch.setenv("ALPHASENTRY_BARS_PATH", str(bars))
    monkeypatch.setenv("ALPHASENTRY_MANIFEST_PATH", str(manifest))
    kwargs = {"bars_path": bars} if explicit == "bars" else {"manifest_path": manifest}
    with pytest.raises(ValueError, match="Both"):
        repo.load_local_history(**kwargs)


@pytest.mark.parametrize("defect", ["unknown", "post_expiry"])
def test_local_history_rejects_unroutable_or_post_expiry_rows(tmp_path, monkeypatch, defect):
    repo, bars, manifest, _, metadata = bundle(tmp_path)
    text = bars.read_text(encoding="utf-8")
    if defect == "unknown":
        text = text.replace("NSE:ALPHA,", "NSE:UNKNOWN,")
    else:
        text = text.replace("2026-11-12", "2026-11-30")
        metadata.update(coverage_start="2026-11-30", coverage_end="2026-11-30")
    bars.write_text(text, encoding="utf-8")
    metadata["sha256"] = sha256_file(bars)
    manifest.write_text(json.dumps(metadata), encoding="utf-8")
    monkeypatch.setenv("ALPHASENTRY_BARS_PATH", str(bars))
    monkeypatch.setenv("ALPHASENTRY_MANIFEST_PATH", str(manifest))
    with pytest.raises(ValueError, match=r"catalog|expiry"):
        repo.load_local_history()


@pytest.mark.parametrize(
    "column,value",
    [
        (0, "NSE"),
        (1, ""),
        (2, ""),
        (3, "2026-11-27T00:00:00"),
        (3, "not-a-date"),
        (4, 0),
        (4, -1),
        (4, float("inf")),
        (4, True),
        (5, 0),
        (5, -1),
        (5, 2.5),
        (5, True),
        (5, float("nan")),
        (6, "BAD"),
    ],
)
def test_malformed_contract_metadata_never_creates_an_instrument(tmp_path, column, value):
    repo, _, _, payload, _ = bundle(tmp_path)
    payload["derivatives"][0][column] = value
    repo.catalog_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError):
        repo.get_instrument("NFO:ALPHA26NOV100CE")


def test_duplicate_catalog_ids_cannot_ambiguously_route_contracts(tmp_path):
    repo, _, _, payload, _ = bundle(tmp_path)
    payload["derivatives"].append(payload["derivatives"][0].copy())
    repo.catalog_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        repo.get_instrument("NFO:ALPHA26NOV100CE")


def test_catalog_preserves_official_index_display_names_with_colons(tmp_path):
    repo, _, _, payload, _ = bundle(tmp_path)
    payload["indices"] = [["BSE", "BSE SENSEX SIXTY 65:35", "Index display name"]]
    repo.catalog_path.write_text(json.dumps(payload), encoding="utf-8")
    record = repo.get_instrument("BSE:BSE SENSEX SIXTY 65:35")
    assert record.kind == "index"
    assert record.symbol == "BSE SENSEX SIXTY 65:35"


@pytest.mark.parametrize("defect", ["removed_symbol", "invalid_lot"])
def test_updated_catalog_is_revalidated_with_each_local_bundle(tmp_path, defect):
    repo, bars, manifest, payload, _ = bundle(tmp_path)
    assert repo.get_instrument("NFO:ALPHA26NOV100CE").lot_size == 25
    if defect == "removed_symbol":
        payload["derivatives"] = payload["derivatives"][1:]
    else:
        payload["derivatives"][0][5] = 0
    repo.catalog_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError):
        repo.load_local_history(bars_path=bars, manifest_path=manifest)


@pytest.mark.parametrize(
    "row,column,value",
    [
        (0, 4, "100"),
        (0, 5, "25"),
        (1, 4, {}),
        (1, 4, 100),
        (1, 4, True),
        (0, 4, None),
        (0, 5, None),
    ],
)
def test_contract_numeric_fields_require_json_numbers(tmp_path, row, column, value):
    repo, _, _, payload, _ = bundle(tmp_path)
    payload["derivatives"][row][column] = value
    repo.catalog_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError):
        repo.get_instrument("NFO:ALPHA26NOVFUT")


@pytest.mark.parametrize(
    "section,name", [("cash", {}), ("cash", None), ("indices", []), ("indices", 5)]
)
def test_catalog_display_names_must_be_strings(tmp_path, section, name):
    repo, _, _, payload, _ = bundle(tmp_path)
    payload[section] = [["NSE", "INDEX" if section == "indices" else "ALPHA", name]]
    repo.catalog_path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError):
        repo.get_instrument("NSE:ALPHA")
