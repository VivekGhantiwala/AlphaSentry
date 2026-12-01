"""Offline backend tests; default mode allows numeric loopback and AF_UNIX IPC."""

import socket
import sys
from functools import wraps
from ipaddress import ip_address
from threading import local

import pytest


def pytest_configure(config):
    config.addinivalue_line("markers", "network_allowed: opt out of the backend connect guard")
    config.addinivalue_line(
        "markers",
        "strict_offline(asgi=False): block all connects except Windows ASGI socketpair IPC",
    )


def _loopback(host):
    try:
        ip = ip_address(host.decode("ascii") if isinstance(host, bytes) else host)
    except ValueError:
        return False
    return (getattr(ip, "ipv4_mapped", None) or ip).is_loopback


def _check(sock, address):
    if sock.family == getattr(socket, "AF_UNIX", None):
        return
    if (
        sock.family in (socket.AF_INET, socket.AF_INET6)
        and isinstance(address, tuple)
        and _loopback(address[0])
    ):
        return
    raise AssertionError("External connect blocked by the offline test fixture")


@pytest.fixture(autouse=True)
def offline_connect_guard(request, monkeypatch):
    strict = request.node.get_closest_marker("strict_offline")
    if strict is None and request.node.get_closest_marker("network_allowed") is not None:
        return

    asgi = strict is not None and strict.kwargs.get("asgi", False)
    pair_state = None
    if asgi and sys.platform == "win32":
        pair_state = local()
        socketpair = socket.socketpair

        @wraps(socketpair)
        def guarded_pair(*args, **kwargs):
            # Windows asyncio uses stdlib socketpair's private loopback connection.
            pair_state.active = True
            try:
                return socketpair(*args, **kwargs)
            finally:
                pair_state.active = False

        monkeypatch.setattr(socket, "socketpair", guarded_pair)

    def check(sock, address, *, socketpair_connect=False):
        if strict is None:
            _check(sock, address)
        elif not (
            socketpair_connect
            and getattr(pair_state, "active", False)
            and isinstance(address, tuple)
            and address
            and address[0] in ("127.0.0.1", "::1")
        ):
            message = "Strict offline tests must not connect to sockets"
            if asgi:
                raise AssertionError(message)
            # Provider code catches Exception; a unit-test tripwire must escape it.
            pytest.fail(message)

    def guard_connect(name):
        original = getattr(socket.socket, name)

        @wraps(original)
        def guarded(sock, address):
            check(sock, address, socketpair_connect=name == "connect")
            return original(sock, address)

        return guarded

    for name in ("connect", "connect_ex"):
        monkeypatch.setattr(socket.socket, name, guard_connect(name))
    resolve = socket.getaddrinfo

    @wraps(resolve)
    def local_addresses(host, *args, **kwargs):
        if host is not None and not _loopback(host):
            raise AssertionError("External name resolution blocked by the offline test fixture")
        return resolve(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", local_addresses)
    if sys.platform == "win32":
        # The Windows event loop calls native ConnectEx instead of socket.connect.
        from asyncio.windows_events import IocpProactor

        connect = IocpProactor.connect

        @wraps(connect)
        def local_proactor(proactor, conn, address):
            check(conn, address)
            return connect(proactor, conn, address)

        monkeypatch.setattr(IocpProactor, "connect", local_proactor)
