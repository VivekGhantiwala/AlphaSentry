from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

JUNIT = b"""<testsuites><testsuite name="pytest" tests="4" errors="0" failures="0" skipped="2">
<testcase name="test_one"/><testcase name="test_two"/>
<testcase name="test_skip"><skipped type="pytest.skip" message="optional"/></testcase>
<testcase name="test_optional_module"><skipped message="collection skipped"/></testcase>
</testsuite></testsuites>"""
VITEST = {
    "success": True,
    "numTotalTests": 5,
    "numPassedTests": 4,
    "numFailedTests": 0,
    "numFailedTestSuites": 0,
    "testResults": [
        {
            "status": "passed",
            "assertionResults": [
                *[{"status": "passed"}] * 4,
                {"status": "skipped"},
            ],
        }
    ],
}
QUICKSTART = b"# 238 Python tests, 52 frontend unit tests, production build, demo typecheck/build"
README = (
    b"```powershell\r\n" + QUICKSTART + b"\r\nnpm run verify\r\n```\r\n"
    b"## Historical local verification\r\n"
    b"238 Python, 52 frontend, 23 production Chromium and 1 offline-demo Chromium passed.\r\n"
)


def test_junit_counts_tests_not_collection_skip_records(tmp_path):
    from scripts.collect_metrics import pytest_counts

    report = tmp_path / "pytest.xml"
    report.write_bytes(JUNIT)
    assert pytest_counts(report) == {"py_collected": 3, "py_passed": 2, "py_skipped": 1}


@pytest.mark.parametrize(
    "payload",
    [
        b"<testsuites/>",
        JUNIT.replace(b'errors="0"', b'errors="1"'),
        JUNIT.replace(b'tests="4"', b'tests="7"'),
        JUNIT.replace(
            b'<testcase name="test_one"/>', b'<testcase name="test_one"><error/></testcase>'
        ),
    ],
)
def test_junit_rejects_empty_failed_or_inconsistent_report(tmp_path, payload):
    from scripts.collect_metrics import pytest_counts

    report = tmp_path / "pytest.xml"
    report.write_bytes(payload)
    with pytest.raises(ValueError, match="pytest"):
        pytest_counts(report)


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "work tree"
    root.mkdir()
    subprocess.run(["git", "init", "-q", "--template=", str(root)], check=True)
    files = {
        ".gitignore": b"/.local/\n/docs/_work/\n/docs/superpowers/\n/docs/private.md\n",
        "README.md": README,
        "PRODUCT.md": b"two words\n",
        "docs/evidence/public.md": b"three more words\n",
        "docs/private.md": b"\xff",
        "docs/_work/private.md": b"\xff",
        "docs/superpowers/private.md": b"\xff",
        ".local/private.md": b"\xff",
        "other/private.md": b"\xff",
        "backend/src/application.py": b"one\r\n\r\nthree",
        "frontend/src/view.tsx": b"one\n",
        "frontend/src/api/schema.ts": b"generated\n",
        "scripts/tests/test_thing.py": b"one\n",
        "prototype/old.py": b"outside\n",
    }
    for name, contents in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)
    monkeypatch.setenv("ALPHASENTRY_STATE_DIR", str(root / ".local"))
    monkeypatch.setenv("ALPHASENTRY_MARKET_SOURCE", "upstox")
    monkeypatch.setenv("ALPHASENTRY_BARS_PATH", str(root / ".local/private.csv"))
    monkeypatch.setenv("ALPHASENTRY_PREDICTION_SCHEDULE", "1")
    monkeypatch.setenv("PYTEST_ADDOPTS", "--collect-only")
    monkeypatch.setenv("HTTP_PROXY", "http://fixture.invalid:8080")
    monkeypatch.setenv("NO_PROXY", "example.invalid")
    return root


def fake_test_runs(monkeypatch, root, *, vitest=VITEST, fail_pytest=False, corrupt_candidate=False):
    run = subprocess.run

    def fake(command, *args, **kwargs):
        if command[0] == "git":
            if "rev-parse" in command:
                return subprocess.CompletedProcess(command, 0, stdout=b"a" * 40 + b"\n")
            return run(command, *args, **kwargs)
        assert kwargs["cwd"] == root
        assert kwargs["check"] is True
        env = kwargs["env"]
        if command[0] == sys.executable:
            assert command[1:5] == ["-m", "pytest", "backend/tests", "scripts/tests"]
            assert env["ALPHASENTRY_MARKET_SOURCE"] == "files"
            assert not Path(env["ALPHASENTRY_STATE_DIR"]).is_relative_to(root)
            assert "ALPHASENTRY_BARS_PATH" not in env
            assert "ALPHASENTRY_PREDICTION_SCHEDULE" not in env
            assert "PYTEST_ADDOPTS" not in env
            assert "HTTP_PROXY" not in env and env["NO_PROXY"] == "*"
            assert Path(env["ALPHASENTRY_INTELLIGENCE_STATE_DIR"]).parent == Path(env["TMPDIR"])
            assert Path(env["PATH"].split(os.pathsep)[0]) == Path(sys.executable).parent
            if "--collect-only" in command:
                if fail_pytest:
                    raise subprocess.CalledProcessError(2, command)
                return subprocess.CompletedProcess(command, 0, stdout="3 tests collected in 0.10s")
            report = Path(
                next(arg.split("=", 1)[1] for arg in command if arg.startswith("--junitxml="))
            )
            assert not report.is_relative_to(root) and not report.exists()
            for arg in command:
                if arg.startswith("--metrics-readme-candidate="):
                    candidate = Path(arg.split("=", 1)[1])
                    assert not candidate.is_relative_to(root)
                    assert candidate.read_bytes() == README.replace(
                        QUICKSTART, QUICKSTART.replace(b"238", b"3").replace(b"52", b"4")
                    )
                    if corrupt_candidate:
                        candidate.write_bytes(b"bad candidate")
            report.write_bytes(JUNIT)
            if fail_pytest:
                raise subprocess.CalledProcessError(2, command)
        else:
            assert not fail_pytest  # Do not run npm after pytest collection fails.
            assert Path(command[0]).name == ("npm.cmd" if os.name == "nt" else "npm")
            assert command[1:6] == ["test", "--prefix", "frontend", "--", "--reporter=json"]
            report = Path(
                next(arg.split("=", 1)[1] for arg in command if arg.startswith("--outputFile="))
            )
            assert not report.is_relative_to(root) and not report.exists()
            if vitest is not None:
                report.write_text(json.dumps(vitest), encoding="utf-8")
            # npm's preamble is not part of Vitest's JSON report.
            print("> alphasentry-frontend test\n> vitest run --reporter=json")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(subprocess, "run", fake)


def test_rejects_private_temp_before_stdlib_probes(project, monkeypatch):
    from scripts import collect_metrics

    monkeypatch.setenv("TMPDIR", str(project / ".local"))
    monkeypatch.setattr(
        collect_metrics.tempfile, "gettempdir", lambda: pytest.fail("probed temp paths")
    )
    with pytest.raises(ValueError, match="outside the working tree"):
        collect_metrics.test_counts(project)


@pytest.mark.parametrize("write_readme", [False, True])
def test_metrics_from_reports_and_only_opt_in_readme_counts(project, monkeypatch, write_readme):
    from scripts.collect_metrics import main

    fake_test_runs(monkeypatch, project)
    argv = ["--write-readme"] if write_readme else []
    assert main(argv, root=project) == 0
    output = project / "docs/evidence/metrics.json"
    snapshot = output.read_bytes()
    metrics = json.loads(snapshot)
    assert {
        key: metrics[key]
        for key in (
            "py_collected",
            "py_passed",
            "py_skipped",
            "fe_units",
            "docs_words",
            "code_lines",
        )
    } == {
        "py_collected": 3,
        "py_passed": 2,
        "py_skipped": 1,
        "fe_units": 4,
        "docs_words": 38,
        "code_lines": 5,
    }
    assert metrics["provenance"]["head"] == "a" * 40
    assert metrics["provenance"]["dirty"] is True
    expected = (
        README.replace(QUICKSTART, QUICKSTART.replace(b"238", b"3").replace(b"52", b"4"))
        if write_readme
        else README
    )
    assert (project / "README.md").read_bytes() == expected
    assert main(argv, root=project) == 0
    assert output.read_bytes() == snapshot


@pytest.mark.parametrize(
    "failure",
    [
        "collection",
        "missing-vitest",
        "failed-vitest",
        "unrun-vitest",
        "readme-anchor",
        "wrong-candidate",
    ],
)
def test_failed_refresh_leaves_existing_metrics_and_readme_untouched(project, monkeypatch, failure):
    from scripts.collect_metrics import main

    output = project / "docs/evidence/metrics.json"
    output.write_bytes(b'{"previous": 100}\n')
    readme = project / "README.md"
    if failure == "readme-anchor":
        readme.write_bytes(b"An unrelated README\n")
    before = readme.read_bytes()
    vitest = {
        "missing-vitest": None,
        "failed-vitest": {**VITEST, "success": False},
        "unrun-vitest": {**VITEST, "numTotalTests": 6},
    }.get(failure, VITEST)
    fake_test_runs(
        monkeypatch,
        project,
        vitest=vitest,
        fail_pytest=failure == "collection",
        corrupt_candidate=failure == "wrong-candidate",
    )
    assert main(["--write-readme"], root=project) != 0
    assert output.read_bytes() == b'{"previous": 100}\n'
    assert readme.read_bytes() == before


@pytest.mark.parametrize(("covered", "expected"), [(699, 1), (700, 0), (None, 1), (True, 2)])
def test_individual_module_coverage_floor(tmp_path, monkeypatch, covered, expected):
    from scripts import check_coverage_floor as gate

    name = "backend/src/alphasentry/module.py"
    (tmp_path / name).parent.mkdir(parents=True)
    (tmp_path / name).touch()
    report = tmp_path / "coverage.json"
    summary = {"covered_lines": covered, "num_statements": 1000, "percent_covered_display": "70"}
    files = {} if covered is None else {name: {"summary": summary}}
    report.write_text(json.dumps({"files": files}), encoding="utf-8")
    monkeypatch.setattr(gate, "__file__", str(tmp_path / "scripts/check_coverage_floor.py"))
    monkeypatch.setattr(sys, "argv", [gate.__file__, str(report)])
    if expected == 2:
        with pytest.raises(SystemExit) as exc:
            gate.main()
        assert exc.value.code == 2
    else:
        assert gate.main() == expected
