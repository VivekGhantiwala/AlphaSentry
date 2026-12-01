from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scripts import start_demo
from scripts.demo_harness import build_demo_app, prepare_demo


def test_demo_is_deterministic_offline_and_truthfully_synthetic(
    tmp_path: Path, monkeypatch
) -> None:
    def blocked(*_args, **_kwargs):
        raise AssertionError("Demo attempted outbound network access.")

    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setenv("ALPHASENTRY_BARS_PATH", "ignored-private-path.csv")
    monkeypatch.setenv("ALPHASENTRY_MANIFEST_PATH", "ignored-private-manifest.json")
    first = prepare_demo(tmp_path / "first", seed=20261120)
    second = prepare_demo(tmp_path / "second", seed=20261120)

    assert first.provenance == second.provenance
    assert first.bars.read_bytes() == second.bars.read_bytes()
    assert first.catalog.read_bytes() == second.catalog.read_bytes()
    assert first.provenance["data_mode"] == "synthetic"
    assert first.provenance["generator"] == "alphasentry-demo-v1"
    assert first.provenance["planted_signal"] is False

    with TestClient(build_demo_app(first)) as client:
        status = client.get("/api/market/status").json()
        bars = client.get("/api/bars/NSE:ALPHA", params={"as_of": "2026-09-30"}).json()
        research = client.get("/api/research/NSE:ALPHA", params={"as_of": "2026-09-30"}).json()
        predictions = client.get("/api/predictions").json()
        schedule = client.post("/api/predictions/schedule", json={"enabled": True})
        context = client.get("/api/stocks/NSE:ALPHA/context", params={"as_of": "2026-09-30"}).json()
        chain = client.post(
            "/api/options/chain",
            json={
                "instrument": "NSE:ALPHA",
                "as_of": "2026-09-30",
                "spot": 100,
                "volatility": 0.2,
                "rate": 0.06,
            },
        ).json()

    assert status["history_configured"] is True
    assert status["live_connected"] is False
    assert bars["status"] == "available"
    assert bars["data_mode"] == "synthetic"
    assert bars["source"] == "AlphaSentry independently generated demo fixture"
    assert bars["warnings"][0] == "DEMO DATA — synthetic; not market evidence."
    assert bars["retrieved_at"] is None
    assert research["data_mode"] == "synthetic"
    assert (
        research["unavailable_reason"]
        == "Offline demo uses generated pipeline forecasts in Prediction; "
        "no market experiment is claimed here."
    )
    assert "Generated weekday calendar is not exchange-certified." in research["assumptions"]
    assert all(
        "verified exchange-session" not in assumption for assumption in research["assumptions"]
    )
    assert predictions["schedule"]["enabled"] is False
    assert schedule.status_code == 409
    assert schedule.json()["detail"] == "Daily refresh is disabled in offline demo mode."
    assert predictions["predictions"]
    assert predictions["metadata"]["cash"]["status"] == "ready"
    assert context["technical"]["status"] == "unavailable"
    assert context["fundamentals"]["status"] == "unavailable"
    assert context["news"]["status"] == "unavailable"
    assert "offline demo" in context["warnings"][0].lower()
    assert chain["data_mode"] == "synthetic"
    assert chain["contracts"]


@pytest.mark.skipif(os.name != "nt", reason="PowerShell launcher contract is Windows-specific")
def test_run_script_supports_spaced_state_path(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    state = tmp_path / "state with spaces"
    with socket.socket() as api, socket.socket() as web:
        api.bind(("127.0.0.1", 0))
        web.bind(("127.0.0.1", 0))
        api_port, web_port = api.getsockname()[1], web.getsockname()[1]
    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(root / "scripts" / "run.ps1"),
            "-StateDir",
            str(state),
            "-ApiPort",
            str(api_port),
            "-WebPort",
            str(web_port),
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=90,
    )
    output = result.stdout + result.stderr
    identifiers = [int(value) for value in re.findall(r"PID (\d+)", output)]
    try:
        assert result.returncode == 0, output
        assert len(identifiers) == 2, output
        for url in (
            f"http://127.0.0.1:{api_port}/api/health",
            f"http://127.0.0.1:{web_port}/demo.html",
        ):
            for _ in range(60):
                try:
                    with urllib.request.urlopen(url, timeout=1) as response:
                        assert response.status == 200
                    break
                except OSError:
                    time.sleep(0.25)
            else:
                raise AssertionError(f"Demo service did not start: {url}\n{output}")
    finally:
        if identifiers:
            subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    f"Stop-Process -Id {','.join(map(str, identifiers))} -Force "
                    "-ErrorAction SilentlyContinue",
                ],
                check=False,
            )


def test_launcher_cleans_api_when_web_process_cannot_start(tmp_path: Path, monkeypatch) -> None:
    processes = []

    class Process:
        def __init__(self):
            self.pid = 123
            self.terminated = False

        def poll(self):
            return None

        def terminate(self):
            self.terminated = True

        def wait(self, timeout=None):
            return 0

    def popen(command, **_kwargs):
        if command[0] == "node":
            raise FileNotFoundError("node missing")
        process = Process()
        processes.append(process)
        return process

    monkeypatch.setattr(start_demo.subprocess, "Popen", popen)
    with socket.socket() as api, socket.socket() as web:
        api.bind(("127.0.0.1", 0))
        web.bind(("127.0.0.1", 0))
        ports = api.getsockname()[1], web.getsockname()[1]
    with pytest.raises(FileNotFoundError, match="node missing"):
        start_demo.start(tmp_path, api_port=ports[0], web_port=ports[1])
    assert processes[0].terminated is True
    assert (tmp_path / "api.log").open("a", encoding="utf-8").close() is None


def test_demo_typecheck_and_root_redirect_are_configured() -> None:
    root = Path(__file__).resolve().parents[2]
    package = json.loads((root / "frontend" / "package.json").read_text(encoding="utf-8"))
    assert "tsconfig.demo.json" in package["scripts"]["demo:build"]
    config = (root / "frontend" / "vite.demo.config.ts").read_text(encoding="utf-8")
    assert "redirect" in config
    assert "demo.html" in config


def test_direct_demo_launcher_rejects_occupied_port_before_starting_children(tmp_path, monkeypatch):
    monkeypatch.setattr(
        subprocess, "Popen", lambda *a, **k: pytest.fail("Started a child on occupied ports")
    )
    with socket.socket() as occupied, socket.socket() as other:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen()
        other.bind(("127.0.0.1", 0))
        web_port = other.getsockname()[1]
        other.close()
        with pytest.raises((OSError, ValueError), match="port"):
            start_demo.start(
                tmp_path / "not-started", api_port=occupied.getsockname()[1], web_port=web_port
            )
    assert not (tmp_path / "not-started").exists()


def test_only_synthetic_app_serves_its_namespaced_data(tmp_path, monkeypatch):
    from alphasentry.api import create_app

    monkeypatch.setenv("ALPHASENTRY_MARKET_SOURCE", "files")
    demo = build_demo_app(prepare_demo(tmp_path / "fixture"))
    with TestClient(demo) as client:
        identity = client.get("/__demo_api/identity").json()
        assert identity["profile"] == "synthetic-demo"
        run = identity["run_id"]
        assert re.fullmatch("[a-f0-9]{32}", run)
        assert client.get(f"/__demo_api/{run}/api/market/status").json()["catalog_count"] > 0
        assert client.get("/__demo_api/wrong/api/market/status").status_code == 404
    with TestClient(create_app(run_scheduler=False)) as client:
        assert client.get("/__demo_api/identity").status_code == 404
        assert client.get(f"/__demo_api/{run}/api/market/status").status_code == 404
