from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

SYMBOLS = ("NSE:ALPHA", "NSE:BETA", "NSE:GAMMA")
SOURCE = "AlphaSentry independently generated demo fixture"


def generate_demo_fixture(directory: Path, seed: int = 20261120) -> dict[str, object]:
    directory.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(seed)
    sessions = pd.bdate_range(end="2026-09-30", periods=300)
    rows: list[dict[str, object]] = []
    for index, symbol in enumerate(SYMBOLS):
        close = 80.0 + index * 25
        for session in sessions:
            opened = close * (1 + rng.normal(0, 0.004))
            closed = opened * (1 + rng.normal(0, 0.015))
            high = max(opened, closed) * (1 + abs(rng.normal(0, 0.006)))
            low = min(opened, closed) * (1 - abs(rng.normal(0, 0.006)))
            rows.append(
                {
                    "symbol": symbol,
                    "session": session.date().isoformat(),
                    "open": round(opened, 4),
                    "high": round(high, 4),
                    "low": round(low, 4),
                    "close": round(closed, 4),
                    "volume": int(rng.integers(100_000, 2_000_001)),
                }
            )
            close = closed

    bars_path = directory / "bars.csv"
    with bars_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=("symbol", "session", "open", "high", "low", "close", "volume"),
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)

    derivatives = []
    for strike in (70, 80, 90, 100, 110, 120, 130):
        for option_type in ("CE", "PE"):
            derivatives.append(
                [
                    "NFO",
                    f"ALPHA26DEC{strike}{option_type}",
                    "ALPHA",
                    "2026-12-31",
                    strike,
                    25,
                    option_type,
                ]
            )
    catalog = {
        "meta": {"source": "alphasentry-demo-v1", "retrievedAt": "2026-10-01T00:00:00+00:00"},
        "cash": [
            ["NSE", "ALPHA", "Alpha Demo Industries"],
            ["NSE", "BETA", "Beta Demo Systems"],
            ["NSE", "GAMMA", "Gamma Demo Labs"],
        ],
        "indices": [],
        "derivatives": derivatives,
    }
    catalog_path = directory / "catalog.json"
    catalog_path.write_text(
        json.dumps(catalog, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8"
    )

    provenance = {
        "data_mode": "synthetic",
        "generator": "alphasentry-demo-v1",
        "seed": seed,
        "planted_signal": False,
        "calendar": "300 generated weekdays ending 2026-09-30; not an exchange calendar",
        "source": SOURCE,
        "bars_sha256": hashlib.sha256(bars_path.read_bytes()).hexdigest(),
        "catalog_sha256": hashlib.sha256(catalog_path.read_bytes()).hexdigest(),
        "limitations": [
            "Independent random walks are software fixtures, not market evidence.",
            "Weekdays are not a certified exchange calendar.",
            "Model outputs do not establish predictive skill.",
        ],
    }
    (directory / "provenance.json").write_text(
        json.dumps(provenance, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return provenance


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate deterministic AlphaSentry demo data.")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--seed", type=int, default=20261120)
    arguments = parser.parse_args()
    generate_demo_fixture(arguments.directory, arguments.seed)


if __name__ == "__main__":
    main()
