from __future__ import annotations

import importlib
import subprocess
import urllib.error
from pathlib import Path


def _git(root: Path, *arguments: str) -> None:
    subprocess.run(["git", "-C", str(root), *arguments], check=True, capture_output=True)


def _repo(tmp_path: Path, files: dict[str, str | bytes]) -> Path:
    _git(tmp_path, "init", "-q")
    for relative, content in files.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
    _git(tmp_path, "add", ".")
    return tmp_path


def test_audit_rejects_missing_internal_link(tmp_path: Path) -> None:
    audit = importlib.import_module("scripts.audit_portfolio")
    (tmp_path / "README.md").write_text("[missing](docs/nope.md)\n", encoding="utf-8")

    result = audit.audit_repository(tmp_path, markdown_files=[Path("README.md")])

    assert result["status"] == "fail"
    assert any("docs/nope.md" in issue for issue in result["issues"])


def test_current_public_candidate_passes_static_audit() -> None:
    audit = importlib.import_module("scripts.audit_portfolio")
    root = Path(__file__).resolve().parents[2]

    result = audit.audit_repository(root)

    assert result["status"] == "pass", result["issues"]
    assert result["internal_links_checked"] > 0
    assert result["tracked_private_paths"] == []
    assert result["owner_markers"]
    assert result["external_urls"]


def test_bare_url_parser_strips_prose_and_excludes_loopback(tmp_path: Path) -> None:
    audit = importlib.import_module("scripts.audit_portfolio")
    (tmp_path / "README.md").write_text(
        "Open `http://127.0.0.1:4173`. See https://example.com/docs.\n",
        encoding="utf-8",
    )

    result = audit.audit_repository(tmp_path, markdown_files=[Path("README.md")])

    assert result["external_urls"] == ["https://example.com/docs"]


def test_private_paths_are_detected_at_any_depth(tmp_path: Path) -> None:
    audit = importlib.import_module("scripts.audit_portfolio")
    root = _repo(
        tmp_path,
        {
            "README.md": "ok\n",
            "frontend/node_modules/pkg/index.js": "private\n",
            ".env.production": "SECRET=value\n",
            ".env.example": "SAFE=placeholder\n",
            "DESIGN.md": "private\n",
            "docs/superpowers/plans/private.md": "private\n",
            "frontend/demo-dist/index.html": "private\n",
        },
    )

    result = audit.audit_repository(root)

    assert "frontend/node_modules/pkg/index.js" in result["tracked_private_paths"]
    assert ".env.production" in result["tracked_private_paths"]
    assert "DESIGN.md" in result["tracked_private_paths"]
    assert "docs/superpowers/plans/private.md" in result["tracked_private_paths"]
    assert "frontend/demo-dist/index.html" in result["tracked_private_paths"]
    assert ".env.example" not in result["tracked_private_paths"]


def test_links_require_tracked_targets_and_support_reference_parentheses(tmp_path: Path) -> None:
    audit = importlib.import_module("scripts.audit_portfolio")
    root = _repo(
        tmp_path,
        {
            "README.md": "[guide][g]\n[untracked](image.png)\n\n[g]: <docs/guide(v2).md> 'title'\n",
            "docs/guide(v2).md": "# Guide\n",
        },
    )
    (root / "image.png").write_bytes(b"untracked")

    result = audit.audit_repository(root)

    assert any("untracked link" in issue and "image.png" in issue for issue in result["issues"])
    assert not any("guide(v2).md" in issue for issue in result["issues"])


def test_fenced_comments_are_not_headings(tmp_path: Path) -> None:
    audit = importlib.import_module("scripts.audit_portfolio")
    root = _repo(
        tmp_path,
        {"README.md": "[fake](#not-a-heading)\n\n```python\n# Not a heading\n```\n"},
    )

    result = audit.audit_repository(root)

    assert any("missing fragment" in issue for issue in result["issues"])


def test_encoded_and_query_paths_resolve_before_filesystem_check(tmp_path: Path) -> None:
    audit = importlib.import_module("scripts.audit_portfolio")
    root = _repo(
        tmp_path,
        {
            "README.md": "![one](chart%23one.png)\n![two](chart.png?raw=true)\n",
            "chart#one.png": b"one",
            "chart.png": b"two",
        },
    )

    result = audit.audit_repository(root)

    assert result["status"] == "pass", result["issues"]


def test_git_paths_support_unicode_filenames(tmp_path: Path) -> None:
    audit = importlib.import_module("scripts.audit_portfolio")
    root = _repo(
        tmp_path,
        {
            "README.md": "[evidence](docs/évaluation.md)\n",
            "docs/évaluation.md": "# Évaluation\n",
        },
    )

    result = audit.audit_repository(root)

    assert result["status"] == "pass", result["issues"]


def test_invalid_automatic_audit_root_fails_closed(tmp_path: Path) -> None:
    audit = importlib.import_module("scripts.audit_portfolio")

    result = audit.audit_repository(tmp_path)

    assert result["status"] == "fail"
    assert any("Git repository root" in issue for issue in result["issues"])


def test_head_405_falls_back_to_get_and_preserves_404(monkeypatch) -> None:
    audit = importlib.import_module("scripts.audit_portfolio")
    methods = []

    def open_url(request, timeout):
        method = request.get_method()
        methods.append(method)
        code = 405 if method == "HEAD" else 404
        raise urllib.error.HTTPError(request.full_url, code, "failure", {}, None)

    monkeypatch.setattr(audit.urllib.request, "urlopen", open_url)

    result = audit._check_external("https://example.invalid/missing")

    assert methods == ["HEAD", "GET"]
    assert result["ok"] is False
    assert result["status"] == 404
