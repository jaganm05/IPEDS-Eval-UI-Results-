"""Read tasks from ipeds-tbench, in place. This module never writes."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

from tbench.types import Task

ANSWER_LINE = re.compile(r"Write the answer to `([^`]+)`")


def load_task(directory: Path) -> Task:
    instruction = (directory / "instruction.md").read_text(encoding="utf-8")
    match = ANSWER_LINE.search(instruction)
    if match is None:
        raise ValueError(f"{directory.name}: instruction names no answer file")
    if not (directory / "tests" / "expected.json").is_file():
        raise ValueError(f"{directory.name}: no oracle at tests/expected.json")
    return Task(
        slug=directory.name,
        prompt=instruction,
        answer_path=match.group(1),
        directory=directory,
    )


def _named(name: str, bases: tuple[Path, ...]) -> Path:
    """One task, given a path to it or a bare slug under one of `bases`.

    A path that resolves from the working directory wins outright, so task
    sets can live in different trees - which is the point: the tasks being
    compared in one run are not always siblings.

    Failing that, each base is tried. The repository root is one of them
    because that is the prefix tab-completion and copy-paste produce, and
    `ipeds-tbench/tasks/trend-01-...` should not depend on which directory
    you happened to be standing in.
    """
    path = Path(name).expanduser()
    if path.is_dir():
        return path
    for base in bases:
        if (base / name).is_dir():
            return base / name
    tried = " or ".join(str(base / name) for base in bases)
    raise ValueError(
        f"no task at {path.resolve()}"
        + (f" or {tried}" if tried else "")
        + f" (working directory: {Path.cwd()})"
    )


def load_tasks(
    root: Path,
    select: Sequence[str] | str = (),
    extra_roots: Sequence[Path] = (),
) -> list[Task]:
    """Every task under `root`, or just the ones named.

    Names are paths to task directories or bare slugs, given as separate
    arguments or comma-separated. `all`, or nothing at all, means every task
    under `root`.

    Explicitly named tasks keep the order they were given; `all` is sorted.
    Naming one twice runs it once - a repeat is a typo, and `--k` is how you
    ask for more trials of the same task.

    The prompt is used exactly as committed - nothing is rewritten, because
    the container makes the path the instruction names a real one.
    """
    if isinstance(select, str):
        select = [select]
    names = [part.strip() for name in select for part in str(name).split(",")]
    names = [name for name in names if name]

    if not names or names == ["all"]:
        directories = sorted(p for p in root.iterdir() if p.is_dir())
    else:
        directories = []
        seen: set[Path] = set()
        bases = (root, *extra_roots)
        for name in names:
            path = _named(name, bases)
            if path.resolve() not in seen:
                seen.add(path.resolve())
                directories.append(path)
    return [load_task(p) for p in directories]
