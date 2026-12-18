"""The ledger: one line per trial, and the only path to a number.

Aggregation refuses a trial with no reward rather than substituting zero.
That refusal is the point of the module. Every mean in this project is
computed here, so there is exactly one place where an unmeasured trial could
be quietly counted, and it raises instead.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from tbench.types import WHY, Trial


class UnmeasuredTrial(RuntimeError):
    """Raised when a trial with no reward reaches an average."""


def as_record(trial: Trial, stamps: dict[str, str]) -> dict[str, Any]:
    run = trial.run
    return {
        "trial": f"{trial.index:03d}",
        "task": trial.task,
        "arm": trial.arm,
        "reward": trial.reward,
        "passed": bool(trial.grade.passed) if trial.grade else False,
        "measured": trial.measured,
        "stop": str(run.stop),
        "model": run.model,
        "turns": run.turns,
        "cost_usd": round(run.cost_usd, 6),
        "seconds": round(run.seconds, 1),
        "answer_sha256": run.answer_sha256,
        "note": run.note,
        "server": run.server,
        **stamps,
        # per trial, overriding the run-level stamp: the grader that actually
        # scored this answer, not the one present when the run started
        **({"grader": trial.grade.grader} if trial.grade else {}),
    }


def write_trial(run_dir: Path, trial: Trial, record: dict[str, Any]) -> None:
    """One file that answers "why did this trial get this score".

    The ledger line plus whatever the grader said about the answer. A reader
    should never have to open a second file to find out, which is the whole
    reason the grader's mismatches are copied in here rather than left in a
    report somewhere else.
    """
    detail = dict(trial.grade.detail) if trial.grade else {}
    path = run_dir / "trials" / f"{trial.index:03d}" / "trial.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(
        {**record, "why": WHY[trial.run.stop], "grade": detail},
        indent=2, sort_keys=True) + "\n")


def append(ledger: Path, record: dict[str, Any]) -> None:
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")


def read(ledger: Path) -> list[dict[str, Any]]:
    if not ledger.is_file():
        return []
    return [json.loads(line) for line in ledger.read_text().splitlines() if line]


def mean_reward(records: Iterable[dict[str, Any]]) -> float:
    """Average over measured trials. Unmeasured trials must be filtered first.

    Passing one in is a bug, so it raises. The alternative - treating a
    missing reward as zero - is how a run that never happened becomes a run
    the model failed, and it is the defect this harness exists to not repeat.
    """
    rewards = []
    for record in records:
        reward = record.get("reward")
        if reward is None:
            raise UnmeasuredTrial(
                f"{record.get('task')} trial {record.get('trial')} was not "
                f"measured ({record.get('stop')}); it has no reward to average"
            )
        rewards.append(float(reward))
    return sum(rewards) / len(rewards) if rewards else 0.0


def measured(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in records if r.get("reward") is not None]


def unmeasured(records: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return [r for r in records if r.get("reward") is None]
