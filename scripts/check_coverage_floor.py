"""Enforce the exact statement coverage floor for every AlphaSentry Python module."""

import argparse
import json
from pathlib import Path

MIN_PERCENT = 70


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="Coverage.py JSON report")
    report = parser.parse_args().report
    root = Path(__file__).resolve().parents[1]
    modules = sorted((root / "backend/src/alphasentry").rglob("*.py"))
    if not modules:
        parser.error("no AlphaSentry modules found")

    try:
        files = json.loads(report.read_text(encoding="utf-8"))["files"]
        summaries = {root / name: entry["summary"] for name, entry in files.items()}
    except (AttributeError, KeyError, OSError, TypeError, ValueError) as exc:
        parser.error(f"invalid coverage report: {exc}")

    failed = False
    for module in modules:
        name = module.relative_to(root).as_posix()
        if module not in summaries:
            print(f"{name}: missing from coverage report")
            failed = True
            continue
        try:
            summary = summaries[module]
            covered, statements = summary["covered_lines"], summary["num_statements"]
        except (KeyError, TypeError):
            parser.error(f"{name}: missing statement counts")
        if (
            type(covered) is not int
            or type(statements) is not int
            or not 0 <= covered <= statements
        ):
            parser.error(f"{name}: invalid statement counts")
        if covered * 100 < statements * MIN_PERCENT:
            print(f"{name}: {covered}/{statements} statements covered ({MIN_PERCENT}% required)")
            failed = True

    if not failed:
        print(f"All {len(modules)} modules met the {MIN_PERCENT}% statement coverage floor.")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
