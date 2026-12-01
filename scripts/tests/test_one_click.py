"""Desktop launcher contracts; never read the operator's credential file or contact a provider."""

from __future__ import annotations

import asyncio
import os
import socket
import subprocess
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from scripts.collect_metrics import ROOT, offline_env


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    # Windows needs its private socketpair to construct the event loop, before the test.
    loop = asyncio.new_event_loop()

    def blocked(*args, **kwargs):
        raise AssertionError("Launcher tests must not connect to a network.")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    try:
        yield loop
    finally:
        loop.close()


@pytest.fixture
def shell(tmp_path):
    env = offline_env(ROOT, tmp_path)
    env["LOCALAPPDATA"] = str(tmp_path / "isolated local app data")
    env["TEST_TOKEN_HELPER"] = str(ROOT / "scripts/windows_analytics_token.ps1")
    scope = [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-Command",
    ]

    def run(command, *, ok=True):
        result = subprocess.run(
            [*scope, "$ErrorActionPreference='Stop'; . $env:TEST_TOKEN_HELPER; " + command],
            cwd=tmp_path,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        output = result.stdout + result.stderr
        assert "private.fixture.token" not in output
        assert "replacement.fixture.token" not in output
        if ok:
            assert result.returncode == 0, output
        else:
            assert result.returncode != 0, output
        return output

    return run, Path(env["LOCALAPPDATA"]) / "AlphaSentry" / "credentials" / "upstox-analytics.dpapi"


@pytest.mark.skipif(os.name != "nt", reason="Current-user Windows DPAPI contract")
def test_remember_replace_forget_across_powershell_processes(shell):
    run, path = shell
    run(
        "$t=ConvertTo-SecureString 'private.fixture.token' -AsPlainText -Force; "
        "Save-SignalRoomToken -Token $t"
    )
    ciphertext = path.read_bytes()
    assert (
        ciphertext
        and b"private.fixture.token" not in ciphertext
        and "private.fixture.token".encode("utf-16le") not in ciphertext
    )
    read_value = "$t=Read-SignalRoomToken; $v=[Net.NetworkCredential]::new('', $t).Password; "
    run(read_value + "if ($v -cne 'private.fixture.token'){throw 'Wrong fixture'}")
    replace = "Save-SignalRoomToken -Token $t -Replace"
    run(
        "$t=ConvertTo-SecureString 'bad token with spaces' -AsPlainText -Force; " + replace,
        ok=False,
    )
    assert path.read_bytes() == ciphertext
    run("$t=ConvertTo-SecureString 'replacement.fixture.token' -AsPlainText -Force; " + replace)
    run(read_value + "if ($v -cne 'replacement.fixture.token'){throw 'Replacement missing'}")
    neighbor = path.with_name("keep.txt")
    neighbor.write_text("keep")
    run("Remove-SignalRoomToken; Remove-SignalRoomToken")
    assert not path.exists() and neighbor.read_text() == "keep"


@pytest.mark.skipif(os.name != "nt", reason="Current-user Windows DPAPI contract")
def test_local_save_consent_and_corruption_fail_closed(shell):
    run, path = shell
    prompt = (
        "function Read-Host {param($Prompt,[switch]$AsSecureString) "
        "if($AsSecureString){return (ConvertTo-SecureString 'private.fixture.token' "
        "-AsPlainText -Force)}; return 'ANSWER'}; "
    )
    use = "$t=Get-SignalRoomLaunchToken; if($t.Length -lt 1){throw 'Empty fixture'}; $t.Dispose()"
    run(prompt.replace("ANSWER", "n") + use)
    assert not path.exists()
    run(prompt.replace("ANSWER", "y") + use)
    assert path.exists()
    path.write_text("fixture-corrupt-secret-blob")
    message = run("Read-SignalRoomToken | Out-Null", ok=False)
    assert "ReplaceToken" in message and "fixture-corrupt-secret-blob" not in message
    assert path.read_text() == "fixture-corrupt-secret-blob"


def test_partial_build_cannot_open_a_blank_browser_tab(tmp_path):
    from scripts.serve_cash_ui import mount_ui

    (tmp_path / "index.html").write_text('<script type="module" src="/assets/missing.js"></script>')
    with pytest.raises(ValueError, match=r"[Bb]uild"):
        mount_ui(FastAPI(), tmp_path)


def test_desktop_ui_mount_keeps_api_and_private_files_separate(tmp_path, no_network):
    from scripts.serve_cash_ui import mount_ui

    app = FastAPI()

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    build = tmp_path / "dist"
    build.mkdir()
    (build / "index.html").write_text(
        '<h1>Fixture app</h1><script type="module" src="/assets/fixture.js"></script>'
    )
    (build / "assets").mkdir()
    (build / "assets/fixture.js").write_text("/* fixture */")
    (tmp_path / "catalog.json").write_text("private test data")
    mount_ui(app, build)

    async def verify():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://fixture.invalid"
        ) as client:
            assert (await client.get("/api/health")).json() == {"status": "ok"}
            assert "Fixture app" in (await client.get("/")).text
            assert (await client.get("/assets/fixture.js")).status_code == 200
            for target in ("/api/unknown", "/catalog.json", "/demo.html"):
                assert (await client.get(target)).status_code == 404

    no_network.run_until_complete(verify())


@pytest.mark.skipif(os.name != "nt", reason="Windows desktop launch contract")
def test_restart_reuses_saved_token_and_catalog_only_server_receives_token(tmp_path, shell):
    import shutil

    run, saved = shell
    run(
        "$t=ConvertTo-SecureString 'private.fixture.token' -AsPlainText -Force; "
        "Save-SignalRoomToken -Token $t"
    )
    checkout = tmp_path / "fixture checkout"
    scripts = checkout / "scripts"
    scripts.mkdir(parents=True)
    for name in ("__init__.py", "windows_analytics_token.ps1", "start_upstox_research.ps1"):
        shutil.copyfile(ROOT / "scripts" / name, scripts / name)
    shutil.copyfile(ROOT / "Start-SignalRoom.cmd", checkout / "Start-SignalRoom.cmd")
    dist = checkout / "frontend/dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("fixture")
    home = tmp_path / "data"
    home.mkdir()
    master = tmp_path / "fixture.gz"
    master.touch()
    (scripts / "setup_cash.py").write_text(
        "import os\nfrom pathlib import Path\n"
        "assert not os.getenv('ALPHASENTRY_UPSTOX_ANALYTICS_TOKEN')\n"
        "out=Path(os.environ['ALPHASENTRY_UPSTOX_HOME'])/'catalog.json'\n"
        "with out.open('x') as f: f.write('{}')\nprint('Imported once without token.')\n"
    )
    (scripts / "serve_cash_ui.py").write_text(
        "import os,sys\nassert 'private.fixture.token' not in str(sys.argv)\n"
        "if '--check-build' in sys.argv:\n"
        "    assert not os.getenv('ALPHASENTRY_UPSTOX_ANALYTICS_TOKEN');sys.exit(0)\n"
        "assert os.environ['ALPHASENTRY_MARKET_SOURCE']=='upstox-research'\n"
        "assert os.environ.get('ALPHASENTRY_UPSTOX_ANALYTICS_TOKEN')=='private.fixture.token'\n"
        "print('Only server received the fixture credential.')\n"
    )
    env = offline_env(ROOT, tmp_path)
    env["LOCALAPPDATA"] = str(saved.parents[2])
    env["ALPHASENTRY_UPSTOX_HOME"] = str(home)
    flags = [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(scripts / "start_upstox_research.ps1"),
        "-OneClick",
        "-NoBrowser",
    ]

    def invoke(port, *extra):
        res = subprocess.run(
            [*flags, "-Port", str(port), *extra],
            env=env,
            cwd=tmp_path,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert "private.fixture.token" not in res.stdout + res.stderr
        return res

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        probe.listen()
        port = probe.getsockname()[1]
        occupied = invoke(port)
        assert occupied.returncode != 0 and "No process was stopped" in occupied.stderr
    env["ALPHASENTRY_UPSTOX_ANALYTICS_TOKEN"] = "private.fixture.token"
    first = invoke(port, "-MasterFile", str(master))
    assert first.returncode == 0, first.stderr
    assert "Imported once without token." in first.stdout
    del env["ALPHASENTRY_UPSTOX_ANALYTICS_TOKEN"]
    again = invoke(port)
    assert again.returncode == 0, again.stderr
    assert "Only server received the fixture credential." in again.stdout
    assert "Imported once" not in again.stdout and (home / "catalog.json").is_file()
    removed = subprocess.run(
        ["cmd.exe", "/d", "/c", r".\Start-SignalRoom.cmd", "forget"],
        cwd=checkout,
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert removed.returncode == 0, removed.stderr
    assert not saved.exists() and (home / "catalog.json").exists()
