"""Check the test harness without contacting a remote host."""

import asyncio
import socket

import pytest


@pytest.mark.parametrize("operation", ["connect", "connect_ex"])
def test_external_connect_is_rejected_before_transport(operation):
    with socket.socket() as sock, pytest.raises(AssertionError, match="External connect blocked"):
        # Invalid port also prevents a real connection if the fixture regresses.
        getattr(sock, operation)(("192.0.2.1", 65536))


def test_async_loopback_round_trip():
    async def round_trip():
        with socket.socket() as listener, socket.socket() as client:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            client.setblocking(False)
            await asyncio.wait_for(
                asyncio.get_running_loop().sock_connect(client, listener.getsockname()), 2
            )
            with listener.accept()[0] as peer:
                assert peer.getpeername()[0] == "127.0.0.1"

    asyncio.run(round_trip())


def test_external_name_rejected_before_resolution():
    # AI_NUMERICHOST keeps even the unguarded failure offline.
    with pytest.raises(AssertionError, match="External"):
        socket.getaddrinfo("fixture.invalid", 0, flags=socket.AI_NUMERICHOST)


def test_async_external_address_rejected_before_transport():
    async def rejected():
        with socket.socket() as client:
            client.setblocking(False)
            with pytest.raises(AssertionError, match="External"):
                await asyncio.get_running_loop().sock_connect(client, ("192.0.2.1", 65536))

    asyncio.run(rejected())
