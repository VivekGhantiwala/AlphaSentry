"""Private release-candidate audit for AlphaSentry's tracked public surface."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import unquote, urldefrag, urlparse, urlsplit

_PRIVATE_PARTS = {
    ".local",
    ".mypy_cache",
    ".pytest_cache",
    ".venv",
    "__pycache__",
    "build",
    "coverage",
    "dist",
    "demo-dist",
    "node_modules",
    "playwright-report",
    "test-results",
}
_PRIVATE_NAMES = {
    "DESIGN.md",
    "START_HERE.md",
    "alphasentry-design-research.md",
    "alphasentry-research.md",
    "alphasentry_feature_research.md",
    "alphasentry_quant_signals_research.md",
    "credentials.json",
    "dom-review.mjs",
    "shot-review.mjs",
}


def _without_fenced_code(markdown: str) -> str:
    output = []
    fence: str | None = None
    for line in markdown.splitlines(keepends=True):
        stripped = line.lstrip()
        marker = stripped[:3]
        if fence is None and marker in ("```", "~~~"):
            fence = marker
            output.append("\n")
        elif fence is not None:
            if stripped.startswith(fence):
                fence = None
            output.append("\n")
        else:
            output.append(line)
    return "".join(output)


def _destination_value(content: str) -> str | None:
    value = content.strip()
    if not value:
        return None
    if value.startswith("<"):
        end = value.find(">", 1)
        return value[1:end] if end > 1 else None
    escaped = False
    for index, character in enumerate(value):
        if escaped:
            escaped = False
        elif character == "\\":
            escaped = True
        elif character.isspace():
            return value[:index].replace("\\ ", " ")
    return value


def _inline_destinations(markdown: str) -> list[str]:
    values = []
    cursor = 0
    while True:
        opening = markdown.find("](", cursor)
        if opening < 0:
            return values
        position = opening + 2
        depth = 1
        escaped = False
        while position < len(markdown) and depth:
            character = markdown[position]
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == "(":
                depth += 1
            elif character == ")":
                depth -= 1
            position += 1
        if depth == 0:
            destination = _destination_value(markdown[opening + 2 : position - 1])
            if destination:
                values.append(destination)
        cursor = max(position, opening + 2)


def _destinations(markdown: str) -> list[str]:
    visible = _without_fenced_code(markdown)
    values = _inline_destinations(visible)
    reference = re.compile(
        r"^[ \t]{0,3}\[[^]]+\]:[ \t]*(?:<([^>\n]+)>|([^\s]+))",
        flags=re.MULTILINE,
    )
    values.extend(
        next(value for value in match.groups() if value) for match in reference.finditer(visible)
    )
    without_inline_code = re.sub(r"`[^`\n]*`", "", visible)
    values.extend(
        value.rstrip(".,;:")
        for value in re.findall(r"(?<!\()https?://[^\s)>`'\"]+", without_inline_code)
    )
    return list(dict.fromkeys(values))


def _heading_fragments(markdown: str) -> set[str]:
    fragments = set()
    counts: dict[str, int] = {}
    visible = _without_fenced_code(markdown)
    for heading in re.findall(r"^#{1,6}\s+(.+?)\s*$", visible, flags=re.MULTILINE):
        slug = re.sub(r"[^\w\- ]", "", heading.lower()).strip().replace(" ", "-")
        slug = re.sub(r"-+", "-", slug)
        duplicate = counts.get(slug, 0)
        counts[slug] = duplicate + 1
        fragments.add(slug if duplicate == 0 else f"{slug}-{duplicate}")
    return fragments


def _git_paths(root: Path, pattern: str | None = None) -> list[Path]:
    command = ["git", "-C", str(root), "ls-files", "-z"]
    if pattern:
        command.extend(["--", pattern])
    output = subprocess.check_output(command)
    return [
        Path(value.decode("utf-8", errors="surrogateescape"))
        for value in output.split(b"\0")
        if value
    ]


def _is_private(path: Path) -> bool:
    parts = set(path.parts)
    name = path.name
    return (
        bool(parts & _PRIVATE_PARTS)
        or path.as_posix() == "prototype/terminal/catalog.json"
        or (
            len(path.parts) >= 2
            and path.parts[0] == "docs"
            and path.parts[1] in {"_work", "superpowers"}
        )
        or name in _PRIVATE_NAMES
        or (name == ".env" or (name.startswith(".env.") and name != ".env.example"))
    )


def _request_external(url: str, method: str):
    headers = {"User-Agent": "AlphaSentry-link-audit/1"}
    if method == "GET":
        headers["Range"] = "bytes=0-0"
    request = urllib.request.Request(url, method=method, headers=headers)
    return urllib.request.urlopen(request, timeout=12)


def _check_external(url: str) -> dict[str, object]:
    target, _ = urldefrag(url)
    for method in ("HEAD", "GET"):
        try:
            with _request_external(target, method) as response:
                return {
                    "url": url,
                    "status": response.status,
                    "ok": 200 <= response.status < 400,
                    "method": method,
                }
        except urllib.error.HTTPError as error:
            if method == "HEAD" and error.code in (405, 501):
                continue
            if error.code in (401, 403, 429):
                return {
                    "url": url,
                    "status": error.code,
                    "ok": False,
                    "inconclusive": True,
                    "method": method,
                }
            return {"url": url, "status": error.code, "ok": False, "method": method}
        except (OSError, ValueError) as error:
            return {"url": url, "status": None, "ok": False, "method": method, "error": str(error)}
    return {"url": url, "status": None, "ok": False, "error": "no request completed"}


def audit_repository(
    root: Path,
    *,
    markdown_files: list[Path] | None = None,
    check_external: bool = False,
) -> dict[str, object]:
    root = root.resolve()
    git_repository = (root / ".git").exists()
    tracked = _git_paths(root) if git_repository else []
    tracked_set = {path.as_posix() for path in tracked}
    issues: list[str] = []
    if markdown_files is None:
        if not git_repository:
            issues.append(f"Audit root is not a Git repository root: {root}")
            files = []
        else:
            files = [path for path in tracked if path.suffix.lower() == ".md"]
            if not files:
                issues.append("Git repository has no tracked Markdown files to audit.")
    else:
        files = markdown_files
    external_urls: list[str] = []
    owner_markers: list[str] = []
    internal_checked = 0

    for relative in files:
        source = root / relative
        if not source.is_file():
            issues.append(f"tracked Markdown missing: {relative.as_posix()}")
            continue
        text = source.read_text(encoding="utf-8")
        for line_number, line in enumerate(text.splitlines(), 1):
            if "TODO(VIVEK)" in line or "CONFIRM WITH VIVEK" in line:
                owner_markers.append(f"{relative.as_posix()}:{line_number}")
        for destination in _destinations(text):
            if re.match(r"(?:https?|mailto):", destination):
                if destination.startswith("http") and urlparse(destination).hostname not in {
                    "127.0.0.1",
                    "localhost",
                }:
                    external_urls.append(destination)
                continue
            split = urlsplit(destination)
            path_text = unquote(split.path)
            fragment = unquote(split.fragment)
            target = (source.parent / path_text).resolve() if path_text else source
            internal_checked += 1
            try:
                target_relative = target.relative_to(root).as_posix()
            except ValueError:
                issues.append(f"{relative.as_posix()}: link escapes repository {destination}")
                continue
            if not target.is_file():
                issues.append(f"{relative.as_posix()}: missing link {destination}")
                continue
            if git_repository and target_relative not in tracked_set:
                issues.append(f"{relative.as_posix()}: untracked link target {destination}")
                continue
            if fragment:
                if target.suffix.lower() != ".md":
                    issues.append(
                        f"{relative.as_posix()}: unchecked non-Markdown fragment {destination}"
                    )
                elif fragment.lower() not in _heading_fragments(target.read_text(encoding="utf-8")):
                    issues.append(f"{relative.as_posix()}: missing fragment {destination}")

    tracked_private = [path.as_posix() for path in tracked if _is_private(path)]
    issues.extend(f"tracked private path: {path}" for path in tracked_private)

    for relative in [path for path in tracked if path.suffix.lower() == ".json"]:
        try:
            json.loads((root / relative).read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            issues.append(f"invalid tracked JSON {relative.as_posix()}: {error}")

    media_result = None
    media_directory = root / "docs" / "assets" / "demo"
    if media_directory.is_dir():
        try:
            from scripts.verify_media import verify_assets

            media_result = verify_assets(media_directory)
        except (ImportError, OSError, ValueError) as error:
            issues.append(f"media verification failed: {error}")

    unique_external = sorted(set(external_urls))
    external_results = [_check_external(url) for url in unique_external] if check_external else []
    issues.extend(
        f"external link failed: {result['url']} ({result.get('status') or result.get('error')})"
        for result in external_results
        if not result["ok"] and not result.get("inconclusive")
    )
    return {
        "status": "pass" if not issues else "fail",
        "issues": issues,
        "markdown_files_checked": len(files),
        "internal_links_checked": internal_checked,
        "external_urls": unique_external,
        "external_results": external_results,
        "external_inconclusive": [
            result for result in external_results if result.get("inconclusive")
        ],
        "owner_markers": owner_markers,
        "tracked_private_paths": tracked_private,
        "media": media_result,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit AlphaSentry's public candidate.")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--check-external", action="store_true")
    parser.add_argument("--log", type=Path)
    arguments = parser.parse_args()
    result = audit_repository(arguments.root, check_external=arguments.check_external)
    payload = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if arguments.log:
        arguments.log.parent.mkdir(parents=True, exist_ok=True)
        arguments.log.write_text(payload, encoding="utf-8")
    print(payload, end="")
    raise SystemExit(0 if result["status"] == "pass" else 1)


if __name__ == "__main__":
    main()
