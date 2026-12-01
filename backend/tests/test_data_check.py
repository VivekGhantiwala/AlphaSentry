"""Offline preflight must not create predictions or certify data rights."""

import json
import os
from datetime import UTC, datetime

import pytest
from alphasentry.data import sha256_file
from alphasentry.data_check import inspect_local_data, main
from test_contract_data import bundle

NOW = datetime(2026, 11, 13, 1, tzinfo=UTC)


def inspect(repo, bars, manifest, **kwargs):
    return inspect_local_data(repo, bars_path=bars, manifest_path=manifest, now=NOW, **kwargs)


def test_preflight_reports_actual_asset_counts_without_writes(tmp_path):
    repo, bars, manifest, *_ = bundle(tmp_path)
    before_files = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    before_env = dict(os.environ)
    report = inspect(repo, bars, manifest)
    assert report["status"] == "inputs_valid"
    assert report["closed_row_count"] == 3
    for kind in ("cash", "future", "option"):
        assert report["assets"][kind]["bar_count"] == 1
        assert report["assets"][kind]["instrument_count"] == 1
        assert report["assets"][kind]["session_count"] == 1
    assert report["calendar"]["status"] == "unverified"
    assert report["training_checked"] is False
    assert report["forward_evidence_verified"] is False
    assert report["sha256"] == sha256_file(bars)
    assert report["licence_notes"] == "Software test only"
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == before_files
    assert dict(os.environ) == before_env


def test_preflight_excludes_today_and_future_but_hashes_whole_file(tmp_path):
    repo, bars, manifest, _, metadata = bundle(tmp_path)
    with bars.open("a", encoding="utf-8") as target:
        target.write(
            "NSE:ALPHA,2026-11-13,100,110,90,105,1000\nNSE:ALPHA,2026-11-16,100,110,90,105,1000\n"
        )
    metadata.update(coverage_end="2026-11-16", sha256=sha256_file(bars))
    manifest.write_text(json.dumps(metadata), encoding="utf-8")
    report = inspect(repo, bars, manifest)
    assert report["closed_row_count"] == 3
    assert report["excluded_nonfinal_row_count"] == 2
    assert report["last_closed_session"] == "2026-11-12"
    assert report["coverage_end"] == "2026-11-16"
    assert report["sha256"] == sha256_file(bars)


@pytest.mark.parametrize(
    "defect", ["duplicate", "time", "timezone", "coverage", "source", "unverified"]
)
def test_preflight_rejects_bad_supplied_calendar(tmp_path, defect):
    repo, bars, manifest, *_ = bundle(tmp_path)
    payload = {
        "source": "Operator test declaration",
        "verified": True,
        "sessions": ["2026-11-12", "2026-11-13"],
    }
    if defect == "duplicate":
        payload["sessions"].append("2026-11-13")
    if defect == "time":
        payload["sessions"][0] = "2026-11-12T09:15:00"
    if defect == "timezone":
        payload["sessions"][0] = "2026-11-12T00:00:00+05:30"
    if defect == "coverage":
        payload["sessions"] = ["2026-11-13"]
    if defect == "source":
        payload["source"] = ""
    if defect == "unverified":
        payload["verified"] = False
    calendar = tmp_path / "calendar.json"
    calendar.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError):
        inspect(repo, bars, manifest, calendar_path=calendar)
    assert not repo.artifacts_directory.exists()


def test_operator_calendar_is_not_independent_evidence(tmp_path):
    repo, bars, manifest, *_ = bundle(tmp_path)
    calendar = tmp_path / "calendar.json"
    calendar.write_text(
        json.dumps(
            {
                "source": "Test declaration",
                "verified": True,
                "sessions": ["2026-11-12", "2026-11-13", "2026-11-16"],
            }
        ),
        encoding="utf-8",
    )
    report = inspect(repo, bars, manifest, calendar_path=calendar)
    assert report["calendar"]["status"] == "operator_verified"
    assert report["calendar"]["next_session"] == "2026-11-13"
    assert report["forward_evidence_verified"] is False
    assert report["training_checked"] is False


def test_no_closed_history_is_not_marked_ready(tmp_path):
    repo, bars, manifest, _, metadata = bundle(tmp_path)
    bars.write_text(
        bars.read_text(encoding="utf-8").replace("2026-11-12", "2026-11-13"), encoding="utf-8"
    )
    metadata.update(
        coverage_start="2026-11-13", coverage_end="2026-11-13", sha256=sha256_file(bars)
    )
    manifest.write_text(json.dumps(metadata), encoding="utf-8")
    report = inspect(repo, bars, manifest)
    assert report["status"] == "needs_closed_history"
    assert report["last_closed_session"] is None
    assert report["assets"]["option"]["bar_count"] == 0


def test_cli_json_success_and_failures_leave_no_output_state(tmp_path, capsys):
    repo, bars, manifest, *_ = bundle(tmp_path)
    args = ["--catalog", str(repo.catalog_path), "--bars", str(bars), "--manifest", str(manifest)]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["training_checked"] is False
    manifest.write_text("{}", encoding="utf-8")
    assert main(args) == 2
    failure = json.loads(capsys.readouterr().out)
    assert failure["status"] == "invalid"
    assert failure["error"]
    assert not repo.artifacts_directory.exists()


def test_naive_preflight_clock_is_rejected(tmp_path):
    repo, bars, manifest, *_ = bundle(tmp_path)
    with pytest.raises(ValueError, match="offset"):
        inspect_local_data(
            repo, bars_path=bars, manifest_path=manifest, now=NOW.replace(tzinfo=None)
        )


def test_mixed_timezone_dates_return_json_error_without_writes(tmp_path, capsys):
    repo, bars, manifest, _, metadata = bundle(tmp_path)
    bars.write_text(
        "symbol,session,open,high,low,close,volume\n"
        "NSE:ALPHA,2026-11-11T00:00:00+05:30,100,110,90,105,1000\n"
        "NSE:ALPHA,2026-11-12T00:00:00+04:00,100,110,90,105,1000\n",
        encoding="utf-8",
    )
    metadata.update(coverage_start="2026-11-11", sha256=sha256_file(bars))
    manifest.write_text(json.dumps(metadata), encoding="utf-8")
    assert (
        main(
            ["--catalog", str(repo.catalog_path), "--bars", str(bars), "--manifest", str(manifest)]
        )
        == 2
    )
    assert json.loads(capsys.readouterr().out)["status"] == "invalid"
    assert not repo.artifacts_directory.exists()
