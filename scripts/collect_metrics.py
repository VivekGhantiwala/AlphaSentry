"""Measure working-tree metrics using backend report tools and frontend dev dependencies."""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
METRICS = Path("docs/evidence/metrics.json")
DOC_ROOT_FILES = ("README.md", "PRODUCT.md", "SECURITY.md")
DOC_EXCLUDES = ("docs/_work", "docs/superpowers")
CODE_DIRS = (
    "backend/src",
    "backend/tests",
    "frontend/src",
    "frontend/demo",
    "frontend/e2e",
    "scripts",
)
CODE_SUFFIXES = (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".css", ".html", ".ps1")
GENERATED_SCHEMA = "frontend/src/api/schema.ts"
README_COUNTS = re.compile(
    rb"^(# )\d+( Python tests, )\d+( frontend unit tests, "
    rb"production build, demo typecheck/build\r?)$",
    re.MULTILINE,
)
DEFINITIONS = {
    "py_collected": (
        "Testcase outcomes in the successful backend/tests + scripts/tests pytest JUnit "
        "run, excluding module-level collection skips (not collected tests)."
    ),
    "py_passed": "Collected pytest cases without a skip outcome in that successful run.",
    "py_skipped": (
        "Collected pytest cases reported as skipped by JUnit, "
        "including expected failures reported as skips."
    ),
    "fe_units": (
        "Passing Vitest cases in npm test --prefix frontend (unit "
        "run only; excludes skipped/todo and browser runs)."
    ),
    "docs_words": (
        "Whitespace-separated tokens in the scoped UTF-8 Markdown, "
        "including Markdown syntax and code blocks."
    ),
    "code_lines": (
        "Physical lines in scoped UTF-8 source and tests, including "
        "blank and comment lines and a final unterminated line."
    ),
}


def pytest_counts(path: Path) -> dict[str, int]:
    report = ET.parse(path).getroot()
    suites = [report] if report.tag == "testsuite" else report.findall("testsuite")
    collected = skipped = 0
    for suite in suites:
        cases = suite.findall("testcase")
        skips = [skip for case in cases for skip in case.findall("skipped")]
        if (
            suite.get("tests") != str(len(cases))
            or suite.get("skipped") != str(len(skips))
            or suite.get("failures") != "0"
            or suite.get("errors") != "0"
            or suite.find(".//failure") is not None
            or suite.find(".//error") is not None
        ):
            raise ValueError("pytest JUnit contains failures, errors, or inconsistent totals")
        # pytest represents skipped modules as extra JUnit records, not collected tests.
        collection_skips = sum(
            s.get("type") is None and s.get("message") == "collection skipped" for s in skips
        )
        collected += len(cases) - collection_skips
        skipped += len(skips) - collection_skips
    if not collected or skipped > collected:
        raise ValueError("pytest JUnit contains no collected tests or invalid skip totals")
    return {"py_collected": collected, "py_passed": collected - skipped, "py_skipped": skipped}


def vitest_passes(path: Path) -> int:
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        files = report["testResults"]
        counts = Counter(case["status"] for file in files for case in file["assertionResults"])
        total = sum(counts.values())
        passed = counts["passed"]
        if (
            report["success"] is True
            and all(file["status"] == "passed" for file in files)
            and counts.keys() <= {"passed", "skipped", "todo"}
            and total > 0
            and report["numTotalTests"] == total
            and report["numPassedTests"] == passed
            and report["numFailedTests"] == report["numFailedTestSuites"] == 0
        ):
            return passed
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError("invalid Vitest JSON report") from error
    raise ValueError("Vitest JSON contains failures, unfinished tests, or inconsistent totals")


def git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "--no-optional-locks", "-C", str(root), *args])


def regular_path(root: Path, path: Path) -> bool:
    """Do not follow symlinks or Windows reparse points while counting or writing."""
    current = root
    for part in path.parts:
        current /= part
        try:
            info = current.lstat()
        except FileNotFoundError:
            # A tracked deletion is not counted; a missing output path can be created.
            return False
        if (
            stat.S_ISLNK(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError(f"refusing linked path: {path.as_posix()}")
    return stat.S_ISREG(info.st_mode)


def worktree_counts(root: Path) -> dict[str, int]:
    scopes = (*DOC_ROOT_FILES, "docs", *CODE_DIRS, *(f":(exclude){path}" for path in DOC_EXCLUDES))
    visible = git(
        root, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *scopes
    )
    ignored = git(
        root, "ls-files", "-z", "--cached", "--ignored", "--exclude-standard", "--", *scopes
    )
    counts = {"docs_words": 0, "code_lines": 0}
    for name in sorted(set(visible.split(b"\0")) - set(ignored.split(b"\0")) - {b""}):
        path = Path(os.fsdecode(name))
        relative = path.as_posix()
        if path.suffix == ".md" and (relative in DOC_ROOT_FILES or relative.startswith("docs/")):
            metric = "docs_words"
        elif (
            path.suffix in CODE_SUFFIXES
            and relative != GENERATED_SCHEMA
            and relative.startswith(tuple(f"{directory}/" for directory in CODE_DIRS))
        ):
            metric = "code_lines"
        else:
            continue
        if regular_path(root, path):
            text = (root / path).read_text(encoding="utf-8")
            counts[metric] += len(text.split() if metric == "docs_words" else text.splitlines())
    return counts


def render_readme_counts(raw: bytes, counts: dict[str, int]) -> bytes:
    updated, matches = README_COUNTS.subn(
        lambda m: b"".join(
            (
                m[1],
                str(counts["py_collected"]).encode("ascii"),
                m[2],
                str(counts["fe_units"]).encode("ascii"),
                m[3],
            )
        ),
        raw,
    )
    if matches != 1:
        raise ValueError("expected one Quickstart verification count line in README.md")
    return updated


def offline_env(root: Path, scratch: Path) -> dict[str, str]:
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.upper().startswith("ALPHASENTRY_") and not key.upper().endswith("_PROXY")
    }
    env.pop("PYTEST_ADDOPTS", None)
    env.pop("PYTEST_PLUGINS", None)
    env.update(
        ALPHASENTRY_MARKET_SOURCE="files",
        ALPHASENTRY_STATE_DIR=str(scratch / "state"),
        ALPHASENTRY_INTELLIGENCE_STATE_DIR=str(scratch / "intelligence"),
        LOCALAPPDATA=str(scratch / "appdata"),
        NO_PROXY="*",
        ALPHASENTRY_CATALOG_PATH=str(scratch / "catalog.json"),
        # The Windows demo launcher test invokes `python` by name.
        PATH=os.pathsep.join((str(Path(sys.executable).parent), env.get("PATH", ""))),
        PYTHONPATH=os.pathsep.join((str(root / "backend/src"), str(root))),
        PYTHONDONTWRITEBYTECODE="1",
        TEMP=str(scratch),
        TMP=str(scratch),
        TMPDIR=str(scratch),
        NPM_CONFIG_OFFLINE="true",
        NPM_CONFIG_UPDATE_NOTIFIER="false",
        NPM_CONFIG_CACHE=str(scratch / "npm-cache"),
    )
    return env


def frontend_count(root: Path, vitest: Path, env: dict[str, str]) -> int:
    # npm prints a preamble even with the JSON reporter; read the dedicated file instead.
    npm = "npm.cmd" if os.name == "nt" else "npm"
    subprocess.run(
        [
            npm,
            "test",
            "--prefix",
            "frontend",
            "--",
            "--reporter=json",
            f"--outputFile={vitest}",
            "--allowOnly=false",
            "--no-cache",
            "--no-fsModuleCache",
        ],
        cwd=root,
        env=env,
        check=True,
    )
    return vitest_passes(vitest)


def live_marker_counts(root: Path, scratch: Path) -> dict[str, int]:
    env = offline_env(root, scratch)
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "backend/tests",
            "scripts/tests",
            "--collect-only",
            "-q",
            "--color=no",
            "-p",
            "no:cacheprovider",
        ],
        cwd=root,
        env=env,
        stdout=subprocess.PIPE,
        text=True,
        check=True,
    )
    totals = re.findall(r"^(\d+) tests? collected\b", run.stdout, re.MULTILINE)
    if len(totals) != 1:
        raise ValueError(f"invalid pytest collection summary: {run.stdout[-500:]}")
    return {
        "py_collected": int(totals[0]),
        "fe_units": frontend_count(root, scratch / "units.json", env),
    }


def test_counts(root: Path, *, refresh_readme: bool = False) -> dict[str, int]:
    # gettempdir() probes candidates by writing; reject repository paths first.
    configured = next((os.environ[k] for k in ("TMPDIR", "TEMP", "TMP") if os.environ.get(k)), None)
    default = (
        Path(os.environ.get("SYSTEMROOT", "C:/Windows")) / "Temp"
        if os.name == "nt"
        else Path("/tmp")
    )
    temp_parent = Path(os.path.abspath(configured or default))
    if temp_parent.is_relative_to(root) or temp_parent.resolve().is_relative_to(root):
        raise ValueError("the system temporary directory must be outside the working tree")
    with tempfile.TemporaryDirectory(prefix="alphasentry-metrics-", dir=temp_parent) as directory:
        scratch = Path(directory)
        junit, vitest = scratch / "pytest.xml", scratch / "vitest.json"
        env = offline_env(root, scratch)
        candidate = scratch / "README.md"
        if refresh_readme:
            regular_path(root, Path("README.md"))
            proposed = live_marker_counts(root, scratch)
            candidate.write_bytes(render_readme_counts((root / "README.md").read_bytes(), proposed))
        pytest_tmp = scratch / "pytest"
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "backend/tests",
                "scripts/tests",
                "-q",
                "-p",
                "no:cacheprovider",
                f"--junitxml={junit}",
                f"--basetemp={pytest_tmp}",
                *([f"--metrics-readme-candidate={candidate}"] if refresh_readme else []),
            ],
            cwd=root,
            env=env,
            check=True,
        )
        counts = pytest_counts(junit)
        counts["fe_units"] = (
            proposed["fe_units"] if refresh_readme else frontend_count(root, vitest, env)
        )
        if refresh_readme and candidate.read_bytes() != render_readme_counts(
            (root / "README.md").read_bytes(), counts
        ):
            raise ValueError("README candidate differs from completed test reports")
        return counts


def main(argv: list[str] | None = None, *, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write-readme", action="store_true", help="also refresh the Quickstart unit-test counts"
    )
    args = parser.parse_args(argv)
    root = root.resolve()
    try:
        head = git(root, "rev-parse", "--verify", "HEAD").decode("ascii").strip()
        dirty = bool(
            git(
                root,
                "status",
                "--porcelain=v1",
                "--untracked-files=normal",
                "--",
                ".",
                ":(exclude).local",
            )
        )
        counts = worktree_counts(root)
        counts.update(test_counts(root, refresh_readme=args.write_readme))
        payload = {
            **counts,
            "definitions": DEFINITIONS,
            "scopes": {
                "docs_words": {
                    "root_files": DOC_ROOT_FILES,
                    "directory": "docs",
                    "suffix": ".md",
                    "exclude": DOC_EXCLUDES,
                },
                "code_lines": {
                    "directories": CODE_DIRS,
                    "suffixes": CODE_SUFFIXES,
                    "exclude": [GENERATED_SCHEMA],
                },
            },
            "provenance": {
                "head": head,
                "dirty": dirty,
                "basis": (
                    "Current working-tree files and test runs, not a staged or committed checkout. "
                    "HEAD and Git dirtiness (excluding .local) are recorded before running "
                    "tests or writing outputs. "
                    "File counts use tracked and unignored untracked paths, excluding ignored "
                    "paths and absent working-tree files."
                ),
            },
        }
        readme = root / "README.md"
        updated = None
        if args.write_readme:
            regular_path(root, Path("README.md"))
            updated = render_readme_counts(readme.read_bytes(), counts)
        regular_path(root, METRICS)
        output = root / METRICS
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
        )
        if updated is not None:
            readme.write_bytes(updated)
    except (OSError, ValueError, ET.ParseError, subprocess.CalledProcessError) as error:
        print(f"Metrics refresh failed: {error}", file=sys.stderr)
        return 1
    print(
        f"Wrote {METRICS.as_posix()}"
        + (" and refreshed README.md counts" if args.write_readme else "")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
