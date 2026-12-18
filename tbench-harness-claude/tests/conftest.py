"""Shared inputs. No fixtures that patch anything - only values and fakes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def real_stream() -> str:
    """The tail of an actual Claude Code run, recorded 2026-08-20."""
    return (FIXTURES / "real_stream_tail.jsonl").read_text()


@pytest.fixture
def tasks_dir() -> Path:
    return REPO / "ipeds-tbench" / "tasks"


@pytest.fixture
def a_task(tasks_dir: Path) -> Path:
    return tasks_dir / "trend-01-admissions-admitted-student-enrollment-rate"


@pytest.fixture
def oracle_answer(a_task: Path) -> bytes:
    """The published table as the agent is told to write it: JSON Lines."""
    table = json.loads((a_task / "tests" / "expected.json").read_text())["table"]
    return jsonl(sorted(table["rows"]))


def jsonl(rows: list[list[str]]) -> bytes:
    lines = (
        json.dumps({"year": year, "value": json.loads(value)})
        for year, value in rows
    )
    return ("\n".join(lines) + "\n").encode()
