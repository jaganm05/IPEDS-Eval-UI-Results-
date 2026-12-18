"""Every noun this harness uses, declared once.

The vocabulary lives here and nowhere else. The harness this one replaces
declared its five outcomes in two modules and its seven step names in two
more, and the copies had already drifted into different English by the time
anyone noticed. One file, imported everywhere, is the whole defence.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any


class Stop(StrEnum):
    """Why the agent's turn ended, read from Claude Code's own report."""

    ANSWERED = "answered"
    NO_ANSWER_FILE = "no_answer_file"
    REFUSED = "refused"
    MAX_TURNS = "max_turns"          # not imposed by us; only if the agent hits its own
    TIMEOUT = "timeout"
    RATE_LIMITED = "rate_limited"
    API_ERROR = "api_error"
    HARNESS_ERROR = "harness_error"


#: The agent had its turn and we can hold it responsible for the result.
#: Everything else is our conditions interfering, and must never be scored.
MEASURABLE = frozenset({Stop.ANSWERED, Stop.NO_ANSWER_FILE, Stop.REFUSED})

WHY: dict[Stop, str] = {
    Stop.ANSWERED: "the agent finished and wrote an answer file",
    Stop.NO_ANSWER_FILE: "the agent finished without writing an answer file",
    Stop.REFUSED: "the agent declined the task",
    Stop.MAX_TURNS: "our turn limit stopped the agent mid-task",
    Stop.TIMEOUT: "our clock stopped the agent mid-task",
    Stop.RATE_LIMITED: "the subscription rate limit stopped the agent",
    Stop.API_ERROR: "the model provider returned an error",
    Stop.HARNESS_ERROR: "this harness broke before the agent could answer",
}


@dataclass(frozen=True)
class Task:
    slug: str
    prompt: str
    answer_path: str
    directory: Path


@dataclass(frozen=True)
class Grade:
    """What the task's own grader said, and which grader said it.

    The digest travels with the score rather than with the run. A grader
    edited between two trials would otherwise leave both stamped with the
    same identifier, and the ledger would claim one reward regime where two
    applied.
    """

    reward: float
    passed: bool
    grader: str = ""
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Run:
    """Raw facts from one container. No judgement, no grading.

    `server` identifies the data server this trial faced, for the same reason
    Grade carries its own grader digest: the server can be redeployed between
    two trials of one run, and a single run-level stamp would claim one set of
    conditions where two applied.
    """

    stop: Stop
    model: str | None
    answer: bytes | None
    answer_sha256: str | None
    turns: int
    cost_usd: float
    seconds: float
    note: str = ""
    server: str = ""


@dataclass(frozen=True)
class Trial:
    """One attempt, joined from what happened and what it scored."""

    index: int
    task: str
    arm: str
    run: Run
    grade: Grade | None

    @property
    def measured(self) -> bool:
        return self.run.stop in MEASURABLE

    @property
    def reward(self) -> float | None:
        """None means no score exists - never zero.

        A trial our own machinery ended has no reward. Substituting zero is
        how a run that never happened becomes a run the model failed, and it
        is the single defect this harness exists to not repeat.
        """
        if not self.measured:
            return None
        return self.grade.reward if self.grade else 0.0


@dataclass(frozen=True)
class Settings:
    """Everything the runner needs that is not the task."""

    model: str
    image: str = "tbench-claude:2.1.237"
    mcp_url: str = ""
    mcp_server: str = "us-edu-mcp"
    skill_dir: Path | None = None
    timeout_seconds: int = 1800

    @property
    def arm(self) -> str:
        return self.skill_dir.name if self.skill_dir else "noskill"
