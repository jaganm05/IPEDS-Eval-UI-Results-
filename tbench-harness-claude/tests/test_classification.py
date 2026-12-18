"""M2: five injected faults, five correct answers, none called a model failure.

Every case below is a way a trial can end without the model being at fault.
If any one of them classifies as ANSWERED or NO_ANSWER_FILE, this harness has
reproduced the defect it was written to remove.
"""

from __future__ import annotations

import json

import pytest

from tbench.types import MEASURABLE, Stop
from tbench.verdict import classify

CLEAN = json.dumps({
    "type": "result", "is_error": False, "subtype": "success",
    "terminal_reason": "completed", "stop_reason": "end_turn",
    "api_error_status": None, "num_turns": 43, "total_cost_usd": 0.16,
})


def test_a_real_recorded_run_classifies_as_answered(real_stream: str) -> None:
    assert classify(real_stream, 0, has_answer=True) is Stop.ANSWERED


def test_a_rate_limit_warning_does_not_stop_a_finished_trial() -> None:
    # Claude Code warns once a plan passes 75% of its limit, then carries on.
    # This record came from a trial that finished and answered correctly.
    warning = json.dumps({
        "type": "rate_limit_event",
        "rate_limit_info": {"status": "allowed_warning", "rateLimitType": "seven_day",
                            "utilization": 0.8, "surpassedThreshold": 0.75},
    })
    assert classify(warning + "\n" + CLEAN, 0, has_answer=True) is Stop.ANSWERED


def test_a_real_recorded_run_without_an_answer_file_is_still_measured(
    real_stream: str,
) -> None:
    # The agent had its turn and wrote nothing. That is a model failure, and
    # it must not be confused with a trial we interrupted.
    stop = classify(real_stream, 0, has_answer=False)
    assert stop is Stop.NO_ANSWER_FILE
    assert stop in MEASURABLE


@pytest.mark.parametrize(
    "name,stream,exit_code",
    (
        ("our clock stopped it", CLEAN, 124),
        ("the subscription rate limit stopped it", json.dumps({
            "type": "rate_limit_event",
            "rate_limit_info": {"status": "rejected", "rateLimitType": "five_hour"},
        }) + "\n" + CLEAN, 0),
        ("our turn limit stopped it", json.dumps({
            "type": "result", "is_error": True, "subtype": "error_max_turns",
        }), 0),
        ("the provider errored", json.dumps({
            "type": "result", "is_error": True, "subtype": "success",
            "api_error_status": 529,
        }), 0),
        ("the agent never started", "", 1),
    ),
)
def test_injected_faults_are_never_scored(name: str, stream: str, exit_code: int) -> None:
    stop = classify(stream, exit_code, has_answer=False)
    assert stop not in MEASURABLE, f"{name} was classified as a model result: {stop}"


def test_the_five_faults_are_five_distinct_verdicts() -> None:
    # Distinguishing them is the point. One bucket called "failed" is what the
    # previous harness had, and it is why nobody could tell an outage from a
    # wrong answer.
    faults = {
        classify(CLEAN, 124, False),
        classify(json.dumps({"type": "rate_limit_event",
                             "rate_limit_info": {"status": "rejected"}}), 0, False),
        classify(json.dumps({"type": "result", "subtype": "error_max_turns"}), 0, False),
        classify(json.dumps({"type": "result", "api_error_status": 500}), 0, False),
        classify("", 1, False),
    }
    assert len(faults) == 5, f"faults collapsed into {faults}"
