"""Reading a finished trial directory. No container is started by these tests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from tbench.capture import answer_bytes, capture, model_turns_cost
from tbench.types import Stop


ANSWER = "/logs/artifacts/answer.jsonl"


def trial_dir(tmp_path: Path, answer: bytes | None, sha: str | None,
              stream: str = "") -> Path:
    (tmp_path / "artifacts").mkdir(parents=True)
    (tmp_path / "exit").write_text("0")
    (tmp_path / "stream.jsonl").write_text(stream)
    if answer is not None:
        (tmp_path / "artifacts" / "answer.jsonl").write_bytes(answer)
    if sha is not None:
        (tmp_path / "answer.sha").write_text(sha)
    return tmp_path


def test_untouched_answer_bytes_carry_no_note(tmp_path: Path) -> None:
    payload = b'{"year":"2024","value":19.4}\n'
    logs = trial_dir(tmp_path, payload, hashlib.sha256(payload).hexdigest())
    answer, digest, drift = answer_bytes(logs, ANSWER)
    assert answer == payload and drift == ""
    assert digest == hashlib.sha256(payload).hexdigest()


def test_bytes_changed_in_transit_are_reported(tmp_path: Path) -> None:
    # The previous harness rewrote answers on the way out and scored the run
    # zero. This is the guard that would have caught it in one trial.
    logs = trial_dir(tmp_path, b'{"a":1}', "0" * 64)
    _, _, drift = answer_bytes(logs, ANSWER)
    assert "changed leaving the container" in drift


def test_a_missing_answer_is_absence_not_corruption(tmp_path: Path) -> None:
    assert answer_bytes(trial_dir(tmp_path, None, None), ANSWER) == (None, None, "")


def test_the_model_that_actually_answered_is_read_back(real_stream: str) -> None:
    served, turns, cost = model_turns_cost(real_stream)
    # Not the model we asked for - the one the run reports having used.
    assert served == "claude-haiku-4-5"
    assert turns == 43 and cost > 0


def test_capture_joins_the_directory_into_one_verdict(
    tmp_path: Path, real_stream: str
) -> None:
    payload = b'{"year":"2024","value":19.4}\n'
    logs = trial_dir(tmp_path, payload, hashlib.sha256(payload).hexdigest(),
                     stream=real_stream)
    run = capture(logs, ANSWER, seconds=241.0)
    assert run.stop is Stop.ANSWERED
    assert run.model == "claude-haiku-4-5" and run.seconds == 241.0


def test_a_timeout_directory_is_not_a_model_result(tmp_path: Path) -> None:
    logs = trial_dir(tmp_path, None, None, stream=json.dumps(
        {"type": "result", "is_error": False}))
    (logs / "exit").write_text("124")
    assert capture(logs, ANSWER, seconds=1800.0).stop is Stop.TIMEOUT


def test_subagent_results_are_summed_not_overwritten() -> None:
    # A trial that spawns subagents closes with several result records. Reading
    # only the last attributes a whole fanned-out trajectory to its final
    # branch; the first sweep reported 3 turns for a trial that ran 22.
    stream = "\n".join(json.dumps(r) for r in (
        {"type": "result", "num_turns": 15, "total_cost_usd": 1.5,
         "modelUsage": {"claude-haiku-4-5": {"canonicalModel": "claude-haiku-4-5"}}},
        {"type": "result", "num_turns": 4, "total_cost_usd": 0.8},
        {"type": "result", "num_turns": 3, "total_cost_usd": 0.4},
    ))
    served, turns, cost = model_turns_cost(stream)
    assert turns == 22
    assert round(cost, 2) == 2.70
    assert served == "claude-haiku-4-5", "the model comes from the top-level session"


def test_the_served_model_id_wins_over_claude_codes_family_name() -> None:
    # Claude Code 2.1.237 served claude-sonnet-5-5 and labelled it with its
    # older family name. Recording the label reports a fallback that never happened.
    stream = json.dumps({"type": "result", "num_turns": 18, "total_cost_usd": 0.87,
                         "modelUsage": {"claude-sonnet-5-5": {
                             "canonicalModel": "claude-sonnet-5"}}})
    served, _, _ = model_turns_cost(stream)
    assert served == "claude-sonnet-5-5"
