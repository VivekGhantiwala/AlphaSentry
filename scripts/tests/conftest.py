import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend" / "src"), str(ROOT)]


def pytest_addoption(parser):
    parser.addoption(
        "--metrics-readme-candidate",
        type=Path,
        help="Check the README proposed by the metrics writer instead of the on-disk markers.",
    )
