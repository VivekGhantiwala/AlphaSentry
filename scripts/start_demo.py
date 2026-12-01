from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from contextlib import ExitStack, closing
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from uuid import uuid4


def _check_ports(*ports: int) -> None:
    with ExitStack() as stack:
        for port in ports:
            probe = stack.enter_context(socket.socket())
            if os.name == "nt":
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                probe.bind(("127.0.0.1", port))
            except OSError as exc:
                raise ValueError(f"Demo port {port} is not free.") from exc


def _wait(port: int, processes: tuple[subprocess.Popen, ...], run_id: str) -> None:
    for _ in range(60):
        if any(process.poll() is not None for process in processes):
            raise RuntimeError(f"Demo process exited before readiness on port {port}")
        try:
            with closing(HTTPConnection("127.0.0.1", port, timeout=1)) as conn:
                conn.request("GET", "/__demo_api/identity")
                response = conn.getresponse()
                if response.status == 200:
                    marker = json.loads(response.read(1025))
                    if marker != {"profile": "synthetic-demo", "run_id": run_id}:
                        raise RuntimeError("Loopback service does not belong to this demo launch.")
                    return
        except (OSError, HTTPException):
            pass
        time.sleep(0.5)
    raise RuntimeError(f"Demo service did not become ready on port {port}")


def start(state_dir: Path, *, api_port: int = 8000, web_port: int = 4175) -> tuple[int, int]:
    if not (1024 <= api_port <= 65535 and 1024 <= web_port <= 65535 and api_port != web_port):
        raise ValueError("Two distinct unprivileged loopback ports are required.")
    _check_ports(api_port, web_port)
    run_id = uuid4().hex
    root = Path(__file__).resolve().parents[1]
    state_dir.mkdir(parents=True, exist_ok=True)
    environment = {
        key: value for key, value in os.environ.items() if not key.startswith("ALPHASENTRY_")
    }
    environment["PYTHONPATH"] = str(root / "backend" / "src")
    environment["ALPHASENTRY_DEMO_API_PORT"] = str(api_port)
    creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    api = None
    web = None
    api_log = None
    web_log = None
    ready = False
    try:
        api_log = (state_dir / "api.log").open("w", encoding="utf-8")
        web_log = (state_dir / "web.log").open("w", encoding="utf-8")
        api = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "scripts.demo_harness",
                "--run-id",
                run_id,
                "--state-dir",
                str(state_dir),
                "--port",
                str(api_port),
            ],
            cwd=root,
            env=environment,
            stdout=api_log,
            stderr=subprocess.STDOUT,
            creationflags=creation_flags,
        )
        web = subprocess.Popen(
            [
                "node",
                "node_modules/vite/bin/vite.js",
                "--config",
                "vite.demo.config.ts",
                "--port",
                str(web_port),
                "--strictPort",
                "--host",
                "127.0.0.1",
            ],
            cwd=root / "frontend",
            env=environment,
            stdout=web_log,
            stderr=subprocess.STDOUT,
            creationflags=creation_flags,
        )
        _wait(api_port, (api, web), run_id)
        _wait(web_port, (api, web), run_id)
        ready = True
        return api.pid, web.pid
    finally:
        if not ready:
            for process in (web, api):
                if process is not None and process.poll() is None:
                    process.terminate()
            for process in (web, api):
                if process is None:
                    continue
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
        for stream in (web_log, api_log):
            if stream is not None:
                stream.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Start AlphaSentry's host-only offline demo.")
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--api-port", type=int, default=8000)
    parser.add_argument("--web-port", type=int, default=4175)
    arguments = parser.parse_args()
    api_pid, web_pid = start(
        arguments.state_dir, api_port=arguments.api_port, web_port=arguments.web_port
    )
    print(f"Demo API PID {api_pid}; web PID {web_pid}")
    print(f"Open http://127.0.0.1:{arguments.web_port}/demo.html")
    print(f"Stop with: Stop-Process -Id {api_pid},{web_pid}")


if __name__ == "__main__":
    main()
