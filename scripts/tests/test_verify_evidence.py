import os
import socket
import sys

import pytest


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("Verification tests must not connect to a network.")

    monkeypatch.setattr(socket.socket, "connect", blocked)


def test_failure_is_recorded_and_later_gate_is_not_reported_as_passed(tmp_path):
    from scripts.verify_evidence import run_gates

    gates = {
        "red": [sys.executable, "-c", "print('failing fixture'); raise SystemExit(7)"],
        "later": [sys.executable, "-c", "raise AssertionError('must not run')"],
    }
    result = run_gates(gates, tmp_path, os.environ.copy())
    assert [(r["status"], r["exit_code"]) for r in result] == [("failed", 7), ("not_run", None)]
    assert b"failing fixture" in (tmp_path / "red.log").read_bytes()


def test_missing_executable_has_no_invented_exit_code(tmp_path):
    from scripts.verify_evidence import run_gates

    [row] = run_gates(
        {"missing": [str(tmp_path / "no-such-executable")]}, tmp_path, os.environ.copy()
    )
    assert (row["status"], row["exit_code"]) == ("error", None)


def test_qa_inventory_cannot_hide_missing_module_with_extra_questions():
    from scripts.verify_evidence import qa_counts

    section = "## `a.py`\n" + "\n".join(f"{i}. Why case {i}? — Evidence {i}." for i in range(1, 22))
    with pytest.raises(ValueError, match=r"b\.py"):
        qa_counts(section, {"a.py", "b.py"})
