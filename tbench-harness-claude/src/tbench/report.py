"""Three readouts. Every number here comes from the ledger, and nowhere else.

Unmeasured trials are counted and named, never averaged. They appear beside
the mean rather than inside it, because a reader who cannot see how many
trials were thrown away cannot judge the mean at all.
"""

from __future__ import annotations

import random
from collections import defaultdict
from typing import Any

from tbench.results import mean_reward, measured, unmeasured
from tbench.types import WHY, Stop


def summary(records: list[dict[str, Any]]) -> str:
    good, bad = measured(records), unmeasured(records)
    tasks = {r["task"] for r in records}
    solved = sum(1 for r in good if r["passed"])
    seen = servers(records)
    graded_by = graders(records)
    lines = [
        f"  model {records[0]['model'] or '?'}   arm {records[0]['arm']}",
        f"  grader         {_short(graded_by) if graded_by else 'nothing was graded'}"
        + ("   (tasks do not all share one)" if len(graded_by) > 1 else ""),
        f"  server         {_short(seen) if seen else 'not recorded'}"
        + ("   ! it changed mid-run" if len(seen) > 1 else ""),
        f"  tasks          {len(tasks)}",
        f"  trials         {len(records)}",
        f"  mean reward    {mean_reward(good):.4f}        (over {len(good)} measured)",
        f"  solved (1.0)   {solved} / {len(good)}",
        f"  not measured   {len(bad)} / {len(records)} trials "
        f"({100 * len(bad) / max(len(records), 1):.1f}%)",
    ]
    reasons: defaultdict[str, int] = defaultdict(int)
    for record in bad:
        reasons[record["stop"]] += 1
    for stop, count in sorted(reasons.items(), key=lambda kv: -kv[1]):
        lines.append(f"      {count:>3}  {stop} - {WHY.get(Stop(stop), '')}")
    return "\n".join(lines)


def per_task(records: list[dict[str, Any]]) -> str:
    by_task: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        by_task[record["task"]].append(record)
    lines = [f"  {'task':<54}{'mean':>7}{'scores':>22}{'unmeasured':>12}"]
    for task in sorted(by_task):
        rows = by_task[task]
        good, bad = measured(rows), unmeasured(rows)
        scores = " ".join(f"{r['reward']:.2f}" for r in good) or "-"
        mean = f"{mean_reward(good):.3f}" if good else "-"
        lines.append(f"  {task[:52]:<54}{mean:>7}{scores:>22}{len(bad):>12}")
    return "\n".join(lines)


def servers(records: list[dict[str, Any]]) -> list[str]:
    """Every distinct data server the trials faced, in a stable order."""
    return sorted({r.get("server", "") for r in records if r.get("server")})


def graders(records: list[dict[str, Any]]) -> list[str]:
    """Every distinct grader that scored a trial, in a stable order.

    Plural, because it is: a task is scored by its own committed grader, and
    two tasks in one run can carry different ones.
    """
    return sorted({r.get("grader", "") for r in records if r.get("grader")})


def _short(digests: list[str]) -> str:
    return " ".join(d[:12] for d in digests)


def _server_note(control: list[dict[str, Any]],
                 treatment: list[dict[str, Any]]) -> list[str]:
    """Whether the two arms faced the same data server, stated before the delta.

    Reported, never enforced. A mismatch does not make the comparison refuse
    to run - the numbers may still be worth looking at, and the reader is the
    one who decides. It goes above the delta rather than below it because a
    reader who does not know the server changed will read the delta as the
    effect of the arm, which is the one conclusion this cannot support.
    """
    left, right = servers(control), servers(treatment)
    if not left or not right:
        return ["  ! one or both arms recorded no data server; a run made "
                "before the server was identified cannot be checked", ""]
    if left != right:
        return [
            "  ! the arms faced different data servers, so the delta below",
            "    mixes a change of server with the change of arm",
            f"      control    {_short(left)}",
            f"      treatment  {_short(right)}",
            "",
        ]
    if len(left) > 1:
        return [
            "  ! the data server changed mid-experiment, in both arms:",
            f"      {_short(left)}",
            "    trials before and after the change are not comparable",
            "",
        ]
    return []


def _task_means(records: list[dict[str, Any]]) -> dict[str, float]:
    by_task: defaultdict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in measured(records):
        by_task[record["task"]].append(record)
    return {task: mean_reward(rows) for task, rows in by_task.items()}


def compare(control: list[dict[str, Any]], treatment: list[dict[str, Any]]) -> str:
    """Paired per task, because that cancels the dominant variance term.

    Between-task variance swamps within-task variance here, so comparing arm
    means throws away most of the power. The deltas are per task; the interval
    is bootstrapped over tasks, which is the unit being generalised over.
    """
    left, right = _task_means(control), _task_means(treatment)
    shared = sorted(set(left) & set(right))
    if not shared:
        return "  no task measured in both arms"
    deltas = [right[t] - left[t] for t in shared]
    mean = sum(deltas) / len(deltas)
    rng = random.Random(0)
    boot = sorted(
        sum(sample := [rng.choice(deltas) for _ in deltas]) / len(sample)
        for _ in range(2000)
    )
    low, high = boot[int(0.025 * len(boot))], boot[int(0.975 * len(boot))]
    incomplete = (len(set(left) | set(right)) - len(shared))
    lines = _server_note(control, treatment) + [
        f"  control   {control[0]['arm']}",
        f"  treatment {treatment[0]['arm']}",
        f"  tasks paired   {len(shared)}"
        + (f"   ({incomplete} dropped, measured in only one arm)" if incomplete else ""),
        f"  mean delta     {mean:+.4f}",
        f"  95% CI         [{low:+.4f}, {high:+.4f}]   bootstrap over tasks",
        "",
        f"  {'task':<54}{'control':>9}{'treat':>9}{'delta':>9}",
    ]
    for task in sorted(shared, key=lambda t: right[t] - left[t], reverse=True):
        lines.append(
            f"  {task[:52]:<54}{left[task]:>9.3f}{right[task]:>9.3f}"
            f"{right[task] - left[task]:>+9.3f}"
        )
    return "\n".join(lines)
