"""tbench run | report | compare. Handlers delegate immediately."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from tbench import env
from tbench import report as reporting
from tbench.results import append, as_record, read, write_trial
from tbench.schedule import executor, plan, run_all
from tbench.server import identify
from tbench.tasks import load_tasks
from tbench.types import Settings

REPO = Path(__file__).resolve().parents[3]
ENV_FILE = REPO / ".env"
REQUIRED = ("CLAUDE_CODE_OAUTH_TOKEN", "US_EDU_MCP_URL")


def _sha(path: Path) -> str:
    out = subprocess.run(["git", "hash-object", str(path)], capture_output=True,  # noqa: S603,S607
                         text=True, cwd=REPO, check=False)
    return out.stdout.strip()[:12] or "unknown"


def _stamps(settings: Settings) -> dict[str, str]:
    """What was the same for every trial in the run.

    No grader here. Each task carries its own committed `tests/grade.py`, and
    they are not all the same file - so a single run-level grader digest can
    only be right by accident. It also disagreed with the per-trial one on
    every run: this stamped the template with `git hash-object`, while the
    trial records a sha256 of the grader that actually ran. Two different
    files, two different algorithms, one field name. `Grade.grader` is the
    only digest of a grader, and it travels with the score.
    """
    return {
        "harness": _sha(Path(__file__).parent / "runner.py"),
        "skill": _sha(settings.skill_dir / "SKILL.md") if settings.skill_dir else "",
    }


def _run(args: argparse.Namespace) -> int:
    missing = [name for name in REQUIRED if not os.environ.get(name)]
    if missing:
        # Named, never printed. Both are secrets, and a run that fails for
        # want of one should not put it in the terminal on the way out.
        print(f"error: not set: {', '.join(missing)}\n"
              f"  put them in {ENV_FILE} (gitignored), or export them.\n"
              "  CLAUDE_CODE_OAUTH_TOKEN comes from `claude setup-token`.",
              file=sys.stderr)
        return 2
    token = os.environ["CLAUDE_CODE_OAUTH_TOKEN"]
    settings = Settings(model=args.model, mcp_url=os.environ["US_EDU_MCP_URL"],
                        skill_dir=Path(args.skill) if args.skill else None,
                        timeout_seconds=args.timeout)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    run_dir = Path(args.runs) / f"{stamp}-{args.model}-{settings.arm}"
    run_dir.mkdir(parents=True)
    tasks = load_tasks(Path(args.tasks_dir), args.tasks, extra_roots=(REPO,))
    # Also stamped per trial. This copy answers "what did the run start
    # against" without reading the ledger; the per-trial copies are what
    # catch the server being redeployed while the run was still going.
    (run_dir / "run.json").write_text(json.dumps(
        {"model": args.model, "tasks": args.tasks, "k": args.k, "n": args.n,
         "arm": settings.arm, "started_at": stamp,
         "server": identify(settings.mcp_url) or "", **_stamps(settings)},
        indent=2, sort_keys=True))
    ledger, stamps = run_dir / "ledger.jsonl", _stamps(settings)
    for trial in run_all(plan(tasks, args.k), settings, args.n,
                         executor(settings, run_dir, token)):
        record = as_record(trial, stamps)
        append(ledger, record)
        write_trial(run_dir, trial, record)
        print(f"  {record['trial']}  {record['task'][:46]:<48}"
              f"{'-' if record['reward'] is None else format(record['reward'], '.3f'):>7}"
              f"  {record['stop']}")
    return _report(argparse.Namespace(run=str(run_dir)))


def _report(args: argparse.Namespace) -> int:
    records = read(Path(args.run) / "ledger.jsonl")
    if not records:
        print(f"no trials in {args.run}", file=sys.stderr)
        return 1
    text = "\n\n".join([reporting.summary(records), reporting.per_task(records)])
    (Path(args.run) / "report.md").write_text(text + "\n")
    print("\n" + text)
    return 0


def _compare(args: argparse.Namespace) -> int:
    control = read(Path(args.control) / "ledger.jsonl")
    treatment = read(Path(args.treatment) / "ledger.jsonl")
    print("\n" + reporting.compare(control, treatment))
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="tbench")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run one arm")
    run.add_argument("--model", required=True)
    run.add_argument("--tasks", nargs="*", default=[],
                     help="task directories or slugs; default every task")
    run.add_argument("--tasks-dir", default=str(REPO / "ipeds-tbench" / "tasks"))
    run.add_argument("--k", type=int, default=3)
    run.add_argument("--n", type=int, default=1)
    run.add_argument("--skill", default=None)
    run.add_argument("--timeout", type=int, default=1800)
    run.add_argument("--runs", default=str(REPO / "runs"))
    run.set_defaults(handler=_run)

    show = sub.add_parser("report", help="render one run")
    show.add_argument("run")
    show.set_defaults(handler=_report)

    diff = sub.add_parser("compare", help="paired control vs treatment")
    diff.add_argument("control")
    diff.add_argument("treatment")
    diff.set_defaults(handler=_compare)
    return parser.parse_args(argv)


def main() -> int:
    env.load(ENV_FILE)
    args = parse_args()
    return int(args.handler(args))


if __name__ == "__main__":
    raise SystemExit(main())
