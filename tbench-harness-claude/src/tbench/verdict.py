"""Two independent judgements about a finished trial.

`classify` reads only what the agent's own runtime reported, and never the
answer. `grade` reads only the answer, and never the runtime. They meet once,
in Trial.reward, and keeping them apart is what stops "our container died"
from being recorded as "the model scored zero".
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from tbench.types import Grade, Stop

_MAX_TURNS = {"error_max_turns"}
_REFUSAL = {"refusal", "stop_sequence"}
# A warning past 75% of the plan's limit is still allowed: the turn carries on.
# Any status not listed here stops the trial.
_ALLOWED = {None, "allowed", "allowed_warning"}


def _result_record(stream: str) -> dict[str, Any] | None:
    for line in reversed(stream.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if record.get("type") == "result":
            return record
    return None


def _rate_limited(stream: str) -> bool:
    for line in stream.splitlines():
        line = line.strip()
        if '"rate_limit_event"' not in line:
            continue
        try:
            info = json.loads(line).get("rate_limit_info") or {}
        except json.JSONDecodeError:
            continue
        if info.get("status") not in _ALLOWED:
            return True
    return False


def classify(stream: str, exit_code: int, has_answer: bool) -> Stop:
    """Why the turn ended, from Claude Code's own report rather than a regex.

    The harness this replaces inferred timeouts by pattern-matching log text,
    which is where its false verdicts came from. Every fact below is a field.
    """
    if exit_code == 124:
        return Stop.TIMEOUT
    if _rate_limited(stream):
        return Stop.RATE_LIMITED
    record = _result_record(stream)
    if record is None:
        return Stop.HARNESS_ERROR
    if record.get("subtype") in _MAX_TURNS:
        return Stop.MAX_TURNS
    if record.get("api_error_status"):
        return Stop.API_ERROR
    if record.get("is_error"):
        return Stop.HARNESS_ERROR
    if record.get("stop_reason") in _REFUSAL:
        return Stop.REFUSED
    return Stop.ANSWERED if has_answer else Stop.NO_ANSWER_FILE


def grade(task_directory: Path, answer: bytes,
          answer_name: str = "answer.jsonl") -> Grade:
    """Run the task's own grader. ipeds-tbench stays the authority on scoring."""
    grader = task_directory / "tests" / "grade.py"
    with tempfile.TemporaryDirectory() as work:
        temporary = Path(work)
        (temporary / answer_name).write_bytes(answer)
        subprocess.run(  # noqa: S603 - a committed grader, not user input
            [
                "python3", str(grader),
                "--expected", str(task_directory / "tests" / "expected.json"),
                "--answer", str(temporary / answer_name),
                "--reward", str(temporary / "reward.txt"),
                "--report", str(temporary / "grade.json"),
            ],
            capture_output=True, text=True, check=False,
        )
        report = json.loads((temporary / "grade.json").read_text())
    return Grade(
        reward=float(report["reward"]),
        passed=bool(report["passed"]),
        grader=hashlib.sha256(grader.read_bytes()).hexdigest()[:12],
        detail={k: v for k, v in report.items() if k != "found"},
    )
