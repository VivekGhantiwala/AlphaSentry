from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote


def _opening_paragraph(lines: list[str]) -> str:
    start = next(index for index, line in enumerate(lines[1:], 1) if line.strip())
    paragraph = []
    for line in lines[start:]:
        if not line.strip():
            break
        paragraph.append(line.strip())
    return " ".join(paragraph)


def _destinations(markdown: str) -> list[str]:
    image = re.compile(r"!\[[^]]*\]\((?:<([^>]+)>|([^\s)]+))(?:\s+['\"][^'\"]*['\"])?\)")
    destinations = [
        next(value for value in match.groups() if value) for match in image.finditer(markdown)
    ]
    without_images = image.sub("IMAGE", markdown)
    link = re.compile(r"(?<!!)\[[^]]+\]\((?:<([^>]+)>|([^\s)]+))(?:\s+['\"][^'\"]*['\"])?\)")
    destinations.extend(
        next(value for value in match.groups() if value) for match in link.finditer(without_images)
    )
    return destinations


def _heading_fragments(markdown: str) -> set[str]:
    fragments = set()
    counts: dict[str, int] = {}
    for heading in re.findall(r"^#{1,6}\s+(.+?)\s*$", markdown, flags=re.MULTILINE):
        slug = re.sub(r"[^\w\- ]", "", heading.lower()).strip().replace(" ", "-")
        slug = re.sub(r"-+", "-", slug)
        duplicate = counts.get(slug, 0)
        counts[slug] = duplicate + 1
        fragments.add(slug if duplicate == 0 else f"{slug}-{duplicate}")
    return fragments


def _assert_local_links(root: Path, readme: str) -> None:
    for destination in _destinations(readme):
        if re.match(r"(?:https?|mailto):", destination):
            continue
        path_text, _, fragment = unquote(destination).partition("#")
        target = (root / path_text).resolve() if path_text else root / "README.md"
        assert target.is_file(), destination
        if fragment:
            assert target.suffix.lower() == ".md", destination
            assert fragment.lower() in _heading_fragments(target.read_text(encoding="utf-8")), (
                destination
            )


def test_readme_is_current_reproducible_and_truthful() -> None:
    root = Path(__file__).resolve().parents[2]
    readme = (root / "README.md").read_text(encoding="utf-8")
    lines = readme.splitlines()
    package = json.loads((root / "package.json").read_text(encoding="utf-8"))
    frontend = json.loads((root / "frontend" / "package.json").read_text(encoding="utf-8"))
    summary = json.loads(
        (root / "docs" / "assets" / "evaluation" / "evaluation-summary.json").read_text(
            encoding="utf-8"
        )
    )
    data_card = (root / "docs" / "data-card.md").read_text(encoding="utf-8")
    provenance = json.loads(
        (root / "demo" / "fixture" / "provenance.json").read_text(encoding="utf-8")
    )

    assert len(re.findall(r"\b[\w'-]+\b", _opening_paragraph(lines))) <= 25
    assert len(lines) <= 120
    assert lines.index("## What you can do in 60 seconds") < len(lines) / 3
    assert (
        lines[4]
        == "> **Machine-prepared · pending owner walkthrough.** Independent portfolio project. "
        "Not an employer product, trading service, or validated market model."
    )
    assert "Python >= 3.11.5" in readme
    assert "Node 22.13.x or newer even-numbered LTS" in readme
    assert "docs/assets/demo/social-preview.png" in readme
    assert "```mermaid" in readme
    for heading in (
        "Architecture",
        "The honest result",
        "Verify it yourself",
        "Engineering decisions",
        "Limitations",
        "License and security",
    ):
        assert f"## {heading}" in lines
    assert (
        "AlphaSentry is the product name; the published evaluation finds no measured edge."
        in readme
    )
    assert (
        "No measured edge on this dataset; the pipeline is built to report exactly that." in readme
    )
    assert "pipeline behavior, not market skill" in readme
    assert "production Chromium" in readme and "offline-demo Chromium" in readme
    coverage = summary["coverage"]
    metrics = summary["primary_run"]["metrics"]
    assert (
        f"{coverage['symbols']} fictional symbols \u00d7 "
        f"{coverage['sessions']} generated weekdays = {coverage['rows']} input rows" in readme
    )
    assert f"{metrics['sample_count']} scored symbol-session rows" in readme
    assert (
        f"| Precision@1: model vs prior-return baseline | {metrics['precision_at_k']:.2%} vs "
        f"{metrics['prior_return_precision_at_k']:.2%}; difference "
        f"**{100 * metrics['baseline_delta_precision_at_k']:.2f}pp** |"
    ) in lines
    for field in ("Confidence interval on the difference", "Smallest detectable effect"):
        assert f"{field} | not measured" in readme
    assert "63,665" not in readme
    assert "Five-stock real-data forecasts are stored locally" not in readme

    for command in ("setup", "demo", "verify", "test:demo", "capture:demo"):
        assert f"npm run {command}" in readme
        assert command in package["scripts"]
    assert "npm run test:e2e --prefix frontend" in readme
    assert "test:e2e" in frontend["scripts"]
    _assert_local_links(root, readme)

    for name in ("bars", "catalog"):
        generator_hash = provenance[f"{name}_sha256"]
        blob = subprocess.check_output(
            ["git", "show", f"HEAD:demo/fixture/{name}.{'csv' if name == 'bars' else 'json'}"]
        )
        blob_hash = hashlib.sha256(blob).hexdigest()
        assert generator_hash in data_card
        assert blob_hash in data_card
    assert "line-ending normalization" in data_card


def test_readme_markers_match_live_counts(pytestconfig, tmp_path) -> None:
    from scripts import collect_metrics as collector

    root = Path(__file__).resolve().parents[2]
    document = root / "README.md"
    candidate = pytestconfig.getoption("--metrics-readme-candidate", default=None)
    if candidate is not None:
        args = pytestconfig.invocation_params.args
        assert list(pytestconfig.args) == ["backend/tests", "scripts/tests"] and all(
            arg in args
            for arg in (
                f"--metrics-readme-candidate={candidate}",
                f"--junitxml={candidate.parent / 'pytest.xml'}",
                f"--basetemp={candidate.parent / 'pytest'}",
            )
        ), "candidate mode requires an explicit full metrics run"
        document = candidate
    raw = document.read_bytes()
    live = collector.live_marker_counts(root, tmp_path)
    markers = re.findall(
        r"^# (\d+) Python tests, (\d+) frontend unit tests,", raw.decode("utf-8"), re.MULTILINE
    )
    assert len(markers) == 1, "expected one README marker pair: py_collected, fe_units"
    for name, printed in zip(("py_collected", "fe_units"), markers[0], strict=True):
        assert int(printed) == live[name], f"{name}: README={printed}, live={live[name]}"
    print(f"{sys.executable}: py_collected={live['py_collected']}, fe_units={live['fe_units']}")
