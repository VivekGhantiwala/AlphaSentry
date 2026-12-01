"""Local Windows evidence runner for verify_all.ps1. No installs, retries or publication."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import socket
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from uuid import uuid4

from scripts.collect_metrics import ROOT, git, offline_env, regular_path

REPORT = Path("docs/evidence/latest-verification.json")


def qa_counts(text: str, modules: set[str]) -> dict[str, int]:
    parts = re.split(r"^## `([^`\n]+\.py)`[ \t]*$", text, flags=re.M)
    names = parts[1::2]
    if not modules or len(names) != len(set(names)) or set(names) != modules:
        raise ValueError(f"QA module mismatch or duplicate: {sorted(modules ^ set(names))}")
    counts = {}
    for name, body in zip(names, parts[2::2], strict=True):
        items = re.findall(r"^(\d+)\. (.+\?) — (\S[^\n]*)$", body, flags=re.M)
        if (
            len(items) < 10
            or len({q.casefold() for _, q, _ in items}) != len(items)
            or [int(i) for i, _, _ in items] != list(range(1, len(items) + 1))
        ):
            raise ValueError(
                f"{name}: need ten distinct numbered questions with expected substance"
            )
        counts[name] = len(items)
    return counts


def check_docs() -> None:
    for name in ("docs/evidence/README.md", "docs/WALKTHROUGH.md", "scripts/verify_all.ps1"):
        if not (ROOT / name).read_text(encoding="utf-8").strip():
            raise ValueError(f"Empty: {name}")
    words = len((ROOT / "docs/portfolio-case-study.md").read_text(encoding="utf-8").split())
    if not 700 <= words <= 1000:
        raise ValueError(f"Case study: {words} words, need 700-1000")
    package = ROOT / "backend/src/alphasentry"
    counts = qa_counts(
        (ROOT / "docs/OWNER-QA.md").read_text(encoding="utf-8"),
        {p.relative_to(package).as_posix() for p in package.rglob("*.py")},
    )
    print(json.dumps(counts, sort_keys=True))
    print(
        f"modules={len(counts)} questions={sum(counts.values())} "
        f"minimum={min(counts.values())} case_words={words}"
    )


def check_evaluation() -> None:
    from scripts.generate_report import generate_report

    with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp) / "reproduction"
        generate_report(output)
        name = "assets/evaluation/evaluation-summary.json"
        generated = json.loads((output / name).read_bytes())
        if generated != json.loads((ROOT / "docs" / name).read_bytes()):
            raise ValueError("Regenerated evaluation summary differs from stored evidence")
        if (output / "evaluation-report.md").read_text(encoding="utf-8") != (
            ROOT / "docs/evaluation-report.md"
        ).read_text(encoding="utf-8"):
            raise ValueError("Regenerated evaluation report differs from stored evidence")
        print(f"Matched report and full summary across {len(generated['runs'])} synthetic runs.")


def preflight() -> None:
    # Vite must not proxy an unmatched fixture request to an operator's existing backend.
    for port in (4175, 8000):
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            probe.bind(("127.0.0.1", port))
    from alphasentry.api import create_app

    if create_app(run_scheduler=False).openapi() != json.loads(
        (ROOT / "backend/openapi.json").read_bytes()
    ):
        raise ValueError("FastAPI schema differs from backend/openapi.json")
    print("Loopback ports available; files-mode OpenAPI matches snapshot.")


def run_gates(gates: dict[str, list[str]], logs: Path, env: dict[str, str]) -> list[dict]:
    rows = []
    blocked = False
    for name, argv in gates.items():
        command = ["python" if arg == sys.executable else arg for arg in argv]
        row = {"name": name, "argv": command, "status": "not_run", "exit_code": None}
        rows.append(row)
        if blocked:
            continue
        log = logs / f"{name}.log"
        with log.open("xb") as stream:
            try:
                result = subprocess.run(
                    argv, cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT, check=False
                )
                row.update(
                    status="passed" if result.returncode == 0 else "failed",
                    exit_code=result.returncode,
                )
            except OSError as exc:
                stream.write(f"{type(exc).__name__}: {exc}\n".encode())
                row.update(status="error")
        row["log_sha256"] = hashlib.sha256(log.read_bytes()).hexdigest()
        print(f"{name}: {row['status']} exit={row['exit_code']} ({log.name})", flush=True)
        blocked = row["status"] != "passed"
    return rows


def tool_versions(npm: str) -> dict:
    tools = {"python": platform.python_version()}
    for name in (
        "pytest",
        "pytest-cov",
        "ruff",
        "mypy",
        "pandas",
        "numpy",
        "scikit-learn",
        "fastapi",
        "httpx",
        "httpx2",
    ):
        try:
            tools[name] = version(name)
        except PackageNotFoundError:
            tools[name] = None
    for name, exe in (("node", "node"), ("npm", npm), ("git", "git")):
        try:
            tools[name] = subprocess.check_output([exe, "--version"], cwd=ROOT, text=True).strip()
        except (OSError, subprocess.CalledProcessError):
            tools[name] = None
    for name in ("vitest", "vite", "typescript", "@playwright/test"):
        manifest = ROOT / "frontend/node_modules" / name / "package.json"
        tools[name] = json.loads(manifest.read_bytes())["version"] if manifest.is_file() else None
    return tools


def write_report(data: dict) -> None:
    regular_path(ROOT, REPORT)  # Refuse a linked output path.
    target = ROOT / REPORT
    with tempfile.NamedTemporaryFile(
        dir=target.parent, delete=False, mode="w", encoding="utf-8", newline="\n"
    ) as out:
        json.dump(data, out, indent=2, ensure_ascii=False)
        out.write("\n")
    os.replace(out.name, target)


def verify(ps_version: str) -> int:
    if os.name != "nt":
        raise ValueError(
            "Use the Windows host: demo launcher and visual references are Windows-specific."
        )
    py, npm = sys.executable, "npm.cmd"
    tool = [py, "-m", "scripts.verify_evidence"]
    config = ["--config", "backend/pyproject.toml", "backend/src", "backend/tests", "scripts"]
    run_dir = Path("docs/_work/verification") / uuid4().hex
    logs = ROOT / run_dir
    regular_path(ROOT, run_dir / "preflight.log")
    logs.mkdir(parents=True, exist_ok=False)
    coverage, generated = ((run_dir / name).as_posix() for name in ("coverage.json", "schema.ts"))
    gates = {
        "documents": [*tool, "--docs"],
        "preflight": [*tool, "--preflight"],
        "dependencies": [
            py,
            "-c",
            "import httpx, httpx2, feedparser, nse, yfinance, curl_cffi, PIL, matplotlib; "
            "print('full offline profile available')",
        ],
        "lint": [py, "-m", "ruff", "check", *config],
        "format": [py, "-m", "ruff", "format", "--check", *config],
        "types": [
            py,
            "-m",
            "mypy",
            "--config-file",
            "backend/pyproject.toml",
            "backend/src/alphasentry",
        ],
        "backend": [
            py,
            "-m",
            "pytest",
            "backend/tests",
            "-q",
            "-rs",
            "--cov=alphasentry",
            "--cov-report=term",
            f"--cov-report=json:{coverage}",
            f"--junitxml={run_dir.as_posix()}/backend.xml",
        ],
        "coverage-floor": [py, "scripts/check_coverage_floor.py", coverage],
        "scripts": [
            py,
            "-m",
            "pytest",
            "scripts/tests",
            "-q",
            f"--junitxml={run_dir.as_posix()}/scripts.xml",
        ],
        "evaluation": [*tool, "--evaluation"],
        "api-types": [
            "node",
            "frontend/node_modules/openapi-typescript/bin/cli.js",
            "backend/openapi.json",
            "-o",
            generated,
        ],
        "api-types-match": [
            py,
            "-c",
            "import sys; from pathlib import Path as P; "
            "read = lambda p: P(p).read_text(encoding='utf-8'); "
            "sys.exit(read(sys.argv[1]) != read('frontend/src/api/schema.ts'))",
            generated,
        ],
        "frontend-units": [npm, "run", "test:coverage", "--prefix", "frontend"],
        "production-build": [npm, "run", "build", "--prefix", "frontend"],
        "demo-build": [npm, "run", "demo:build", "--prefix", "frontend"],
        "chromium": [
            npm,
            "run",
            "test:e2e",
            "--prefix",
            "frontend",
            "--",
            "--grep-invert",
            "@visual",
            "--workers=1",
        ],
        "demo-journey": [npm, "run", "test:demo"],
        "visual": [
            npm,
            "run",
            "test:e2e",
            "--prefix",
            "frontend",
            "--",
            "--config",
            "playwright.visual.config.ts",
            "--grep",
            "@visual",
            "--update-snapshots=none",
        ],
    }
    data = {
        "sha": git(ROOT, "rev-parse", "HEAD").decode().strip(),
        "working_tree_dirty": bool(
            git(
                ROOT,
                "status",
                "--porcelain",
                "--",
                ".",
                ":(exclude).local",
                f":(exclude){REPORT.as_posix()}",
            )
        ),
        "basis": (
            "Local working tree at start; excludes ignored paths, .local and the report itself. "
            "Not hosted CI or owner sign-off."
        ),
        "platform": sys.platform,
        "started_utc": datetime.now(UTC).isoformat(),
        "status": "running",
        "tool_versions": {**tool_versions(npm), "powershell": ps_version},
        "log_directory": run_dir.as_posix(),
        "gates": [],
    }
    write_report(data)
    print(f"Python: {py}\nRaw logs: {run_dir.as_posix()}", flush=True)
    parent = Path(os.environ.get("TEMP") or os.environ.get("TMP") or "C:/Windows/Temp").absolute()
    if (
        parent.is_relative_to(ROOT)
        or ".local" in (p.lower() for p in parent.parts)
        or parent.resolve().is_relative_to(ROOT)
    ):
        raise ValueError("Verification requires an external temporary directory")
    with tempfile.TemporaryDirectory(prefix="alphasentry-verify-", dir=parent) as tmp:
        env = offline_env(ROOT, Path(tmp))
        env.update(
            CI="1",
            COVERAGE_FILE=str(Path(tmp) / "coverage.db"),
            PYTHONIOENCODING="utf-8",
            PLAYWRIGHT_BROWSERS_PATH=os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
            or str(Path(os.environ["LOCALAPPDATA"]) / "ms-playwright"),
        )
        env.pop("VISUAL_EXACT", None)  # This gate uses the documented 0.001 threshold.
        data["gates"] = run_gates(gates, logs, env)
    ok = all(row["status"] == "passed" for row in data["gates"])
    data.update(status="passed" if ok else "failed", finished_utc=datetime.now(UTC).isoformat())
    write_report(data)
    print(f"{REPORT.as_posix()}: {data['status']}")
    return int(not ok)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--powershell-version")
    mode.add_argument("--docs", action="store_true")
    mode.add_argument("--evaluation", action="store_true")
    mode.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.powershell_version:
        return verify(args.powershell_version)
    if args.docs:
        check_docs()
    elif args.evaluation:
        check_evaluation()
    else:
        preflight()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
