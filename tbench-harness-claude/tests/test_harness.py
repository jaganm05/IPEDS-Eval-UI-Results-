"""The rest of the harness: vocabulary, tasks, ledger, schedule, reports."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tbench import report as reporting
from tbench.results import UnmeasuredTrial, append, as_record, mean_reward, read
from tbench.schedule import plan, run_all
from tbench.tasks import load_tasks
from tbench.types import WHY, Grade, Run, Settings, Stop, Trial
from tbench.verdict import grade


def a_run(stop: Stop = Stop.ANSWERED) -> Run:
    return Run(stop, "claude-sonnet-5", b"{}", "abc", 12, 0.16, 240.0)


# --- vocabulary -------------------------------------------------------------

def test_every_stop_reason_has_a_plain_language_gloss() -> None:
    # If it cannot be explained in a sentence, it is not understood well
    # enough to be a member of the enum.
    assert set(WHY) == set(Stop)
    assert all(len(text.split()) >= 5 for text in WHY.values())


def test_a_trial_we_interrupted_has_no_reward() -> None:
    interrupted = Trial(1, "t", "noskill", a_run(Stop.RATE_LIMITED), Grade(1.0, True))
    assert interrupted.reward is None, "an unmeasured trial must not carry a score"


def test_an_agent_that_wrote_nothing_scores_zero_and_is_measured() -> None:
    empty = Trial(1, "t", "noskill", a_run(Stop.NO_ANSWER_FILE), None)
    assert empty.measured and empty.reward == 0.0


# --- tasks ------------------------------------------------------------------

def test_all_committed_tasks_load(tasks_dir: Path) -> None:
    tasks = load_tasks(tasks_dir)
    assert len(tasks) == 45
    assert all(t.answer_path.startswith("/logs/") for t in tasks)


def test_tasks_are_named_by_path_or_by_slug(tasks_dir: Path) -> None:
    # Paths, because the tasks compared in one run are not always siblings.
    # Slugs, because typing a whole path for a task under the default root is
    # noise. Commas, because that is how the flag used to be spelled.
    slug = "trend-01-admissions-admitted-student-enrollment-rate"
    by_path = load_tasks(tasks_dir, [str(tasks_dir / slug)])
    by_slug = load_tasks(tasks_dir, [slug])
    by_comma = load_tasks(tasks_dir, [f"{slug},{slug}"])
    assert [t.slug for t in by_path] == [slug]
    assert by_slug[0].directory == by_path[0].directory
    assert len(by_comma) == 1, "naming a task twice runs it once; --k asks for more"


def test_a_path_from_the_repo_root_resolves_from_anywhere(tasks_dir: Path) -> None:
    # `ipeds-tbench/tasks/trend-01-...` is what tab-completion and copy-paste
    # produce. Which directory you were standing in when you ran the command
    # is not information the task list should depend on.
    repo = tasks_dir.parents[1]
    from_root = "ipeds-tbench/tasks/trend-01-admissions-admitted-student-enrollment-rate"
    [task] = load_tasks(tasks_dir, [from_root], extra_roots=(repo,))
    assert task.slug == "trend-01-admissions-admitted-student-enrollment-rate"


def test_an_unresolvable_path_names_every_place_it_looked(tasks_dir: Path) -> None:
    with pytest.raises(ValueError, match="working directory"):
        load_tasks(tasks_dir, ["nope/trend-99"], extra_roots=(tasks_dir.parents[1],))


def test_named_tasks_keep_the_order_they_were_given(tasks_dir: Path) -> None:
    names = [
        "trend-03-admissions-applications-received",
        "trend-01-admissions-admitted-student-enrollment-rate",
    ]
    assert [t.slug for t in load_tasks(tasks_dir, names)] == names


def test_naming_nothing_is_every_task(tasks_dir: Path) -> None:
    assert load_tasks(tasks_dir, []) == load_tasks(tasks_dir, ["all"])


def test_an_unknown_name_says_every_place_it_looked(tasks_dir: Path) -> None:
    # Including the working directory, because a relative path that resolves
    # from one directory and not another is the whole failure mode here.
    with pytest.raises(ValueError, match="no task at .*nope.*working directory"):
        load_tasks(tasks_dir, ["nope"])


def test_a_task_without_an_oracle_is_refused(tmp_path: Path) -> None:
    (tmp_path / "broken").mkdir()
    (tmp_path / "broken" / "instruction.md").write_text("Write the answer to `a.json`")
    with pytest.raises(ValueError, match="no oracle"):
        load_tasks(tmp_path)


# --- grading against the real committed grader ------------------------------

def test_the_oracle_scores_one_through_the_real_grader(
    a_task: Path, oracle_answer: bytes
) -> None:
    scored = grade(a_task, oracle_answer)
    assert scored.reward == 1.0 and scored.passed is True
    assert len(scored.grader) == 12, "the grader that scored it must be identified"


def test_extra_rows_can_never_raise_the_reward(
    a_task: Path, oracle_answer: bytes
) -> None:
    hedged = "".join(
        json.dumps({"year": str(year), "value": 999}) + "\n"
        for year in range(1990, 2001)
    )
    padded = oracle_answer + hedged.encode()
    assert grade(a_task, padded).reward < grade(a_task, oracle_answer).reward


# --- ledger -----------------------------------------------------------------

def test_the_ledger_round_trips(tmp_path: Path) -> None:
    trial = Trial(7, "task-a", "noskill", a_run(), Grade(0.5, False))
    append(tmp_path / "l.jsonl", as_record(trial, {"grader": "abc"}))
    [record] = read(tmp_path / "l.jsonl")
    assert record["trial"] == "007" and record["reward"] == 0.5


def test_averaging_an_unmeasured_trial_raises_rather_than_defaulting() -> None:
    with pytest.raises(UnmeasuredTrial, match="no reward"):
        mean_reward([{"reward": 1.0}, {"reward": None, "task": "t", "trial": "2",
                                       "stop": "timeout"}])


# --- schedule ---------------------------------------------------------------

def test_k_trials_per_task_are_planned_and_numbered(tasks_dir: Path) -> None:
    work = plan(load_tasks(tasks_dir)[:3], k=3)
    assert len(work) == 9
    assert [index for _, index in work] == list(range(1, 10))


@pytest.mark.parametrize("n", (1, 3))
def test_every_planned_trial_runs_at_any_concurrency(tasks_dir: Path, n: int) -> None:
    work = plan(load_tasks(tasks_dir)[:4], k=2)
    settings = Settings(model="m")
    done = list(run_all(work, settings, n,
                        lambda task, i: Trial(i, task.slug, "noskill", a_run(),
                                              Grade(1.0, True))))
    assert len(done) == 8
    assert sorted(t.index for t in done) == list(range(1, 9))


# --- reports ----------------------------------------------------------------

def ledger(rewards: list[float | None], task: str = "t", arm: str = "noskill",
           servers: list[str] | None = None) -> list:
    digests = servers or ["a" * 64] * len(rewards)
    return [
        {"task": f"{task}{i}", "arm": arm, "model": "m", "grader": "g",
         "reward": r, "passed": r == 1.0, "measured": r is not None,
         "stop": "answered" if r is not None else "rate_limited",
         "trial": f"{i:03d}", "server": digests[i - 1]}
        for i, r in enumerate(rewards, start=1)
    ]


def test_the_summary_puts_unmeasured_trials_beside_the_mean() -> None:
    text = reporting.summary(ledger([1.0, 0.5, None]))
    assert "mean reward    0.7500" in text
    assert "not measured   1 / 3" in text
    assert "rate_limited" in text


def test_comparison_is_paired_per_task_and_reports_an_interval() -> None:
    control = ledger([0.2, 0.4, 0.6])
    treatment = ledger([0.5, 0.6, 0.9], arm="skill")
    text = reporting.compare(control, treatment)
    assert "mean delta     +0.2667" in text
    assert "95% CI" in text and "tasks paired   3" in text


def test_a_task_measured_in_only_one_arm_is_dropped_and_said_so() -> None:
    text = reporting.compare(ledger([1.0, 1.0]), ledger([1.0], arm="skill"))
    assert "tasks paired   1" in text and "1 dropped" in text


def test_a_comparison_across_two_data_servers_says_so_before_the_delta() -> None:
    # The reason the digest is recorded at all. Two arms that faced different
    # servers still produce a delta; without the warning it reads as the
    # effect of the arm, which is the one thing it cannot be.
    text = reporting.compare(
        ledger([0.2, 0.4, 0.6]),
        ledger([0.5, 0.6, 0.9], arm="skill", servers=["b" * 64] * 3),
    )
    assert "different data servers" in text
    assert text.index("different data servers") < text.index("mean delta")
    assert "aaaaaaaaaaaa" in text and "bbbbbbbbbbbb" in text
    # Reported, never gated: the numbers are still there to read.
    assert "mean delta     +0.2667" in text


def test_a_comparison_on_one_server_is_not_cluttered_with_a_warning() -> None:
    text = reporting.compare(ledger([0.2, 0.4]), ledger([0.5, 0.6], arm="s"))
    assert "!" not in text


def test_a_server_redeployed_mid_experiment_is_reported() -> None:
    # Both arms saw both servers, so no arm is odd one out - and every trial
    # is still suspect, because half of each arm ran against each.
    drifted = ["a" * 64, "b" * 64]
    text = reporting.compare(ledger([0.2, 0.4], servers=drifted),
                             ledger([0.5, 0.6], arm="s", servers=drifted))
    assert "changed mid-experiment" in text


def test_a_run_predating_server_identification_is_not_silently_compared() -> None:
    # Older ledgers have no `server` key. Absent evidence must read as absent,
    # never as a match.
    old = [{**r, "server": ""} for r in ledger([0.2, 0.4])]
    text = reporting.compare(old, ledger([0.5, 0.6], arm="s"))
    assert "recorded no data server" in text


def test_the_summary_names_the_server_the_run_faced() -> None:
    text = reporting.summary(ledger([1.0, 0.5]))
    assert "server         aaaaaaaaaaaa" in text
    assert "changed mid-run" not in text


def test_the_summary_flags_a_server_that_moved_mid_run() -> None:
    text = reporting.summary(ledger([1.0, 0.5], servers=["a" * 64, "b" * 64]))
    assert "changed mid-run" in text


def test_the_server_a_trial_faced_reaches_the_ledger() -> None:
    from tbench.types import Run

    run = Run(Stop.ANSWERED, "m", b"{}", "abc", 3, 0.1, 9.0, server="d" * 64)
    record = as_record(Trial(1, "t", "noskill", run, Grade(1.0, True)), {})
    assert record["server"] == "d" * 64


def test_one_file_answers_why_this_trial_scored_what_it_did(tmp_path: Path) -> None:
    # The drill-down rule: a reader opens trials/NNN/trial.json and nothing else.
    from tbench.results import write_trial

    trial = Trial(3, "task-a", "noskill", a_run(),
                  Grade(0.5, False, detail={"wrong": {"2024": {"expected": ["5626"],
                                                              "actual": ["5800"]}}}))
    record = as_record(trial, {"grader": "abc"})
    write_trial(tmp_path, trial, record)
    written = json.loads((tmp_path / "trials" / "003" / "trial.json").read_text())
    assert written["reward"] == 0.5
    assert written["why"] == WHY[Stop.ANSWERED]
    # The key the grader actually emits. An earlier version of this test
    # asserted a field name that does not exist, so it passed without
    # checking anything.
    assert written["grade"]["wrong"]["2024"]["actual"] == ["5800"]


def test_an_unmeasured_trial_says_so_in_its_own_file(tmp_path: Path) -> None:
    from tbench.results import write_trial

    trial = Trial(4, "task-a", "noskill", a_run(Stop.TIMEOUT), None)
    write_trial(tmp_path, trial, as_record(trial, {}))
    written = json.loads((tmp_path / "trials" / "004" / "trial.json").read_text())
    assert written["reward"] is None and written["measured"] is False
    assert "clock" in written["why"]


def test_a_run_claims_no_grader_of_its_own(tmp_path: Path) -> None:
    # It used to, and it disagreed with the per-trial digest on every run:
    # the run stamped the template with `git hash-object`, the trial a
    # sha256 of the grader that actually ran. Tasks do not all share one
    # grader, so the only honest run-level answer is none.
    from tbench.cli import _stamps

    assert "grader" not in _stamps(Settings(model="m"))


def test_the_summary_reports_every_grader_that_scored_something() -> None:
    records = [
        {"task": "a", "arm": "noskill", "model": "m", "grader": "aaa",
         "reward": 1.0, "passed": True, "measured": True, "stop": "answered"},
        {"task": "b", "arm": "noskill", "model": "m", "grader": "bbb",
         "reward": 1.0, "passed": True, "measured": True, "stop": "answered"},
    ]
    text = reporting.summary(records)
    assert "aaa" in text and "bbb" in text
    assert "do not all share one" in text


def test_the_grader_that_scored_a_trial_is_recorded_on_that_trial(
    a_task: Path, oracle_answer: bytes
) -> None:
    # Stamped per trial, not per run. A grader edited mid-sweep would
    # otherwise leave every trial claiming the version present at the start.
    scored = grade(a_task, oracle_answer)
    trial = Trial(1, "t", "noskill", a_run(), scored)
    assert as_record(trial, {"grader": "stale-run-stamp"})["grader"] == scored.grader


def test_results_arrive_as_they_finish_not_in_submission_order(
    tasks_dir: Path,
) -> None:
    # One slow trial must not hold back every result behind it.
    import time

    work = plan(load_tasks(tasks_dir)[:3], k=1)
    delays = {1: 0.25, 2: 0.0, 3: 0.0}

    def execute(task, index):
        time.sleep(delays[index])
        return Trial(index, task.slug, "noskill", a_run(), Grade(1.0, True))

    order = [t.index for t in run_all(work, Settings(model="m"), 3, execute)]
    assert order[0] != 1, f"slow first trial still blocked the rest: {order}"
    assert sorted(order) == [1, 2, 3]


def test_a_comma_separated_selection_loads_those_tasks_in_order(
    tasks_dir: Path,
) -> None:
    names = [t.slug for t in load_tasks(tasks_dir)[:3]]
    picked = load_tasks(tasks_dir, f"{names[2]},{names[0]}")
    assert [t.slug for t in picked] == [names[2], names[0]]


def test_an_unknown_task_name_is_refused_by_name(tasks_dir: Path) -> None:
    # A bare string still works, so the older `--tasks a,b` spelling and any
    # caller that passes one keep working.
    with pytest.raises(ValueError, match="no task at .*nope"):
        load_tasks(tasks_dir, "nope")
