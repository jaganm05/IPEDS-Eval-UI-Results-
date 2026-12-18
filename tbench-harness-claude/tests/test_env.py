"""Reading `.env`. Nothing here touches a real token or a real server."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from tbench.env import load


def env_file(tmp_path: Path, text: str) -> Path:
    path = tmp_path / ".env"
    path.write_text(text)
    return path


def test_a_value_is_read_into_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("US_EDU_MCP_URL", raising=False)
    assert load(env_file(tmp_path, "US_EDU_MCP_URL=https://example/mcp\n")) == [
        "US_EDU_MCP_URL"
    ]
    assert os.environ["US_EDU_MCP_URL"] == "https://example/mcp"


def test_the_shell_wins_over_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The file is a default, not an override. A value exported deliberately,
    # or injected by CI, must not be replaced by whatever is stale on disk -
    # that is how a run against one server gets recorded as another.
    monkeypatch.setenv("US_EDU_MCP_URL", "https://exported/mcp")
    assert load(env_file(tmp_path, "US_EDU_MCP_URL=https://ondisk/mcp\n")) == []
    assert os.environ["US_EDU_MCP_URL"] == "https://exported/mcp"


@pytest.mark.parametrize(
    "text,value",
    (
        ("A=plain\n", "plain"),
        ("export A=exported\n", "exported"),
        ('A="double"\n', "double"),
        ("A='single'\n", "single"),
        ("  A = spaced \n", "spaced"),
        ("# comment\n\nA=after-noise\n", "after-noise"),
        ("A=sk-ant-oat01-a=b=c\n", "sk-ant-oat01-a=b=c"),
    ),
)
def test_line_shapes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str, value: str
) -> None:
    monkeypatch.delenv("A", raising=False)
    load(env_file(tmp_path, text))
    assert os.environ["A"] == value


def test_a_malformed_line_is_loud_and_names_its_line(tmp_path: Path) -> None:
    # Silently setting nothing is the failure this file exists to remove.
    with pytest.raises(ValueError, match=r"\.env:2: expected NAME=value"):
        load(env_file(tmp_path, "A=1\nnot a variable\n"))


def test_no_file_is_not_an_error(tmp_path: Path) -> None:
    assert load(tmp_path / "absent") == []
