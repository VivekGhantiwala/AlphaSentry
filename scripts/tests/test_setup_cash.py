import asyncio
import gzip
import json
import socket
import sys

import pytest

from scripts import setup_cash


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("Setup tests must not connect to a network.")

    # Windows creates loopback IPC for the loop itself, before entering the test.
    loop = asyncio.new_event_loop()
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    if sys.platform == "win32":
        from asyncio.windows_events import IocpProactor

        monkeypatch.setattr(IocpProactor, "connect", blocked)
    try:
        yield loop
    finally:
        loop.close()


def test_operator_import_supports_more_than_inline_limit(tmp_path, monkeypatch):
    rows = []
    for i in range(600):
        isin = f"INX{i:09d}"
        rows.append(
            dict(
                trading_symbol=f"S{i}",
                segment="NSE_EQ",
                instrument_type="EQ",
                isin=isin,
                instrument_key=f"NSE_EQ|{isin}",
                name=f"Fixture {i}",
            )
        )
    assert len(json.dumps(rows)) > 32767
    source = tmp_path / "fixture.json.gz"
    source.write_bytes(gzip.compress(json.dumps(rows).encode()))
    home = tmp_path / "private"
    monkeypatch.setattr(sys, "argv", ["setup_cash", "--file", str(source), "--home", str(home)])
    setup_cash.main()
    catalog = json.loads((home / "catalog.json").read_bytes())
    assert catalog["meta"]["accepted"] == len(catalog["cash_keys"]) == 600
    assert list(home.iterdir()) == [home / "catalog.json"]


@pytest.mark.parametrize("status", [200, 302, 429])
def test_master_download_uses_fixed_public_url_without_credentials_or_retry(
    monkeypatch, status, no_network
):
    import httpx

    requests = []
    client = httpx.AsyncClient
    payload = gzip.compress(b"[]")

    def reply(request):
        requests.append(request)
        return httpx.Response(status, stream=httpx.ByteStream(payload))

    def mock_client(**kwargs):
        assert not kwargs["trust_env"] and not kwargs["follow_redirects"]
        return client(transport=httpx.MockTransport(reply), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", mock_client)
    if status == 200:
        assert no_network.run_until_complete(setup_cash.download()) == payload
    else:
        with pytest.raises(ValueError, match=str(status)):
            no_network.run_until_complete(setup_cash.download())
    assert len(requests) == 1 and str(requests[0].url) == setup_cash.MASTER_URL
    assert "authorization" not in requests[0].headers
