"""Run k trials of each task, n containers in flight."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from tbench.types import Settings, Task, Trial
from tbench.verdict import grade


def executor(settings: Settings, run_dir: Path, token: str):
    """Build the callable that turns one (task, index) into a finished Trial.

    A closure rather than a parameter, so the token never enters Settings and
    therefore never reaches run.json.
    """
    from tbench.runner import run_trial

    def execute(task: Task, index: int) -> Trial:
        logs = run_dir / "trials" / f"{index:03d}"
        logs.mkdir(parents=True, exist_ok=True)
        run = run_trial(task, settings, logs, token)
        scored = (
            grade(task.directory, run.answer, Path(task.answer_path).name)
            if run.answer is not None
            else None
        )
        return Trial(index, task.slug, settings.arm, run, scored)

    return execute


def plan(tasks: list[Task], k: int) -> list[tuple[Task, int]]:
    """Every (task, attempt) pair, numbered from one, in a stable order."""
    repeated = [task for task in tasks for _ in range(k)]
    return [(task, index) for index, task in enumerate(repeated, start=1)]


def run_all(
    work: list[tuple[Task, int]],
    settings: Settings,
    n: int,
    execute: Callable[[Task, int], Trial],
) -> Iterator[Trial]:
    """Yield trials as they finish. n is the number of containers in flight."""
    if n <= 1:
        for task, index in work:
            yield execute(task, index)
        return
    # As they finish, not in submission order. One slow trial otherwise holds
    # back every result behind it, and a run that is working looks stalled.
    with ThreadPoolExecutor(max_workers=n) as pool:
        futures = [pool.submit(execute, task, index) for task, index in work]
        for future in as_completed(futures):
            yield future.result()
