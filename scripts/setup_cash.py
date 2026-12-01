"""Install a local, dated NSE cash instrument catalog. Never receives an analytics token."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from alphasentry.cash_inputs import MASTER_URL, MAX_MASTER, install_master, private_home, read_bytes


async def download() -> bytes:
    import httpx

    async with (
        asyncio.timeout(30),
        httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=15) as client,
        client.stream("GET", MASTER_URL) as response,
    ):
        if response.status_code != 200:
            raise ValueError(
                f"Public master returned HTTP {response.status_code}; stopped without retry."
            )
        body = bytearray()
        async for block in response.aiter_raw():
            if len(body) + len(block) > MAX_MASTER:
                raise ValueError("Public master exceeds size limit.")
            body.extend(block)
    return bytes(body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    args = parser.add_mutually_exclusive_group(required=True)
    args.add_argument("--file", type=Path)
    args.add_argument("--download", action="store_true")
    parser.add_argument("--home", type=Path)
    opts = parser.parse_args()
    home = private_home(opts.home)
    try:
        data = asyncio.run(download()) if opts.download else read_bytes(opts.file, MAX_MASTER)
        print(json.dumps(install_master(data, home), indent=2))
    except (OSError, ValueError, ImportError, EOFError, RuntimeError) as exc:
        parser.exit(1, f"Cash catalog not installed: {type(exc).__name__}: {exc}\n")
    print("Restart the local API with ALPHASENTRY_MARKET_SOURCE=upstox-research.")


if __name__ == "__main__":
    main()
