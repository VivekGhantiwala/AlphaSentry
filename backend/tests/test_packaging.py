import tomllib
from pathlib import Path


def test_documented_server_is_an_install_dependency() -> None:
    package = tomllib.loads(
        (Path(__file__).parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    )
    assert any(item.startswith("uvicorn==") for item in package["project"]["dependencies"])
