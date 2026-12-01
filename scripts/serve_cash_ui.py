"""One-process loopback entry point for the built Signal Room UI and cash API."""

from __future__ import annotations

import argparse
import os
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from starlette.responses import Response
from starlette.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "ALPHASENTRY_UPSTOX_ANALYTICS_TOKEN"


class ProductionAssets(StaticFiles):
    async def get_response(self, path, scope):
        parts = Path(path).parts
        if path not in (".", "index.html", "icon.svg") and not (
            parts and parts[0] in {"assets", "fonts"} and not any(p.startswith(".") for p in parts)
        ):
            return Response(status_code=404)
        return await super().get_response(path, scope)


class _EntryModules(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls: list[str] = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "script" and attributes.get("type") == "module":
            self.urls.append(attributes.get("src") or "")


def validate_build(build: Path) -> None:
    index = build / "index.html"
    if index.resolve() != index.absolute() or not index.is_file():
        raise ValueError("Production UI missing or linked. Build frontend/dist before starting.")
    modules = _EntryModules()
    modules.feed(index.read_text(encoding="utf-8"))
    modules.close()
    if not modules.urls:
        raise ValueError("Production UI build has no module entry. Rebuild the frontend.")
    for url in modules.urls:
        if not re.fullmatch(r"/assets/[A-Za-z0-9_.-]+\.m?js", url):
            raise ValueError("Unexpected production UI module entry. Rebuild the frontend.")
        asset = build / url[1:]
        if asset.resolve() != asset.absolute() or not asset.is_file() or not asset.stat().st_size:
            raise ValueError("Production UI build is incomplete. Rebuild the frontend.")


def mount_ui(app: FastAPI, build: Path) -> None:
    validate_build(build)
    # Mount last: /api and its contracts always belong to FastAPI, never to the SPA.
    app.mount(
        "/",
        ProductionAssets(directory=build, html=True, follow_symlink=False),
        name="signal-room-ui",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--check-build", action="store_true")
    args = parser.parse_args()
    if args.check_build:
        try:
            validate_build(ROOT / "frontend/dist")
        except (OSError, ValueError) as exc:
            parser.exit(1, f"UI check failed: {exc}\n")
        return 0
    if (
        not 1024 <= args.port <= 65535
        or os.getenv("ALPHASENTRY_MARKET_SOURCE") != "upstox-research"
    ):
        parser.error("Use the local upstox-research launcher and an unprivileged port.")
    sys.path.insert(0, str(ROOT / "backend/src"))
    try:
        from alphasentry.api import app
    finally:
        # The adapter captured its process-only credential. Never pass it to a browser.
        os.environ.pop(TOKEN, None)
    try:
        status = app.state.prediction_service.status()
        if not status["history_configured"]:
            raise ValueError(
                "Chart history is not configured; check the selected basis and local setup."
            )
        mount_ui(app, ROOT / "frontend/dist")
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Signal Room did not start: {exc}\n")
    url = f"http://127.0.0.1:{args.port}/"

    class DesktopServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            if self.started:
                print(f"Signal Room: {url}  (Ctrl+C to stop)", flush=True)
                if not args.no_browser and sys.platform == "win32":
                    try:
                        os.startfile(url)
                    except OSError:
                        print("Open the local URL above in your browser.", flush=True)

    DesktopServer(uvicorn.Config(app, host="127.0.0.1", port=args.port)).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
