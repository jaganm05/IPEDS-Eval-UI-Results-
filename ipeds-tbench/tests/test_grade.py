from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
GRADE_PATH = ROOT / "task-template" / "tests" / "grade.py"
SPEC = importlib.util.spec_from_file_location("trend_grade", GRADE_PATH)
assert SPEC is not None and SPEC.loader is not None
grade = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = grade
SPEC.loader.exec_module(grade)


def expected_file(tmp_path: Path, rows: list[list[str]]) -> Path:
    path = tmp_path / "expected.json"
    path.write_text(
        json.dumps(
            {
                "table": {
                    "columns": ["Year", "Value", "Total"][: len(rows[0])],
                    "rows": rows,
                }
            }
        )
    )
    return path


def answer(rows: list[list]) -> str:
    """The rows as the instruction asks for them: one JSON object per line."""
    lines = []
    for year, *values in rows:
        body = {"value": values[0]} if len(values) == 1 else {"values": values}
        lines.append(json.dumps({"year": year, **body}))
    return "\n".join(lines) + "\n"


def test_jsonl_answer_passes(tmp_path: Path) -> None:
    expected = grade.load_expected(
        expected_file(tmp_path, [["2024-25", "5626"], ["2023-24", "5686"]])
    )
    result = grade.evaluate(answer([["2024-25", 5626], ["2023-24", 5686]]), expected)
    assert result.passed and result.reward == 1.0


def test_blank_lines_and_a_trailing_newline_are_not_content(tmp_path: Path) -> None:
    # A file ending in a newline is the normal shape of JSON Lines, not a
    # short row. Treating the empty tail as a record fails every clean answer.
    expected = grade.load_expected(expected_file(tmp_path, [["2024", "59"]]))
    assert grade.evaluate("\n\n" + answer([["2024", 59]]) + "\n", expected).passed


def test_an_outer_array_is_refused(tmp_path: Path) -> None:
    # The instruction says "no outer array" - a JSON array of the same objects
    # is the single most likely near-miss, so it must not quietly grade.
    expected = grade.load_expected(expected_file(tmp_path, [["2024", "59"]]))
    with pytest.raises(ValueError, match="not a JSON object"):
        grade.evaluate(json.dumps([{"year": "2024", "value": 59}]), expected)


def test_year_labels_normalize(tmp_path: Path) -> None:
    expected = grade.load_expected(
        expected_file(
            tmp_path,
            [["2024-25", "5626"], ["2024", "13783"], ["2007-09", "1234"]],
        )
    )
    actual = answer(
        [["2024–2025", 5626], ["2024", 13783], ["2007-2009", 1234]]
    )
    assert grade.evaluate(actual, expected).passed


def test_a_decimal_keeps_the_precision_it_was_written_with(tmp_path: Path) -> None:
    # Parsed as a binary float, 19.4 becomes 19.39999999999999857..., which
    # misses the 0.05 tolerance a one-decimal rate is graded to. The literal
    # the model wrote is what gets compared.
    expected = grade.load_expected(expected_file(tmp_path, [["2024", "19.4"]]))
    assert grade.evaluate('{"year": "2024", "value": 19.4}\n', expected).passed


def test_multi_column_tasks_use_a_values_array(tmp_path: Path) -> None:
    rows = [["2023", "6269521", "59"]]
    expected = grade.load_expected(expected_file(tmp_path, rows))
    assert grade.evaluate(answer([["2023", 6269521, 59]]), expected).passed
    with pytest.raises(ValueError, match="keys must be exactly"):
        grade.evaluate(answer([["2023", 6269521]]), expected)


@pytest.mark.parametrize(
    "rows",
    (
        [["2024-25", 5625], ["2023-24", 5686]],
        [["2024-25", 5626]],
        [["2024-25", 5626], ["2023-24", 5686], ["2022-23", 5783]],
    ),
)
def test_wrong_missing_or_unexpected_rows_fail(
    tmp_path: Path, rows: list[list]
) -> None:
    expected = grade.load_expected(
        expected_file(tmp_path, [["2024-25", "5626"], ["2023-24", "5686"]])
    )
    assert not grade.evaluate(answer(rows), expected).passed


def test_duplicate_year_is_rejected(tmp_path: Path) -> None:
    expected = grade.load_expected(expected_file(tmp_path, [["2024", "59"]]))
    with pytest.raises(ValueError, match="duplicate year"):
        grade.evaluate(answer([["2024", 59], ["2024", 58]]), expected)


@pytest.mark.parametrize(
    "line,error",
    (
        ('{"year": "2024", "value": 59, "source": "x"}', "keys must be exactly"),
        ('{"year": "2024", "val": 59}', "keys must be exactly"),
        ('{"value": 59}', "keys must be exactly"),
        ('{"year": "2024", "value": null}', "invalid numeric value"),
        ('{"year": "2024", "value": true}', "invalid numeric value"),
        ('{"year": "2024", "value": 59', "not valid JSON"),
        ("", "no JSON lines"),
    ),
)
def test_invalid_contract_is_rejected(tmp_path: Path, line: str, error: str) -> None:
    expected = grade.load_expected(expected_file(tmp_path, [["2024", "59"]]))
    with pytest.raises(ValueError, match=error):
        grade.evaluate(line, expected)


def test_a_boolean_is_not_a_number(tmp_path: Path) -> None:
    # True is an int in Python. Without an explicit reject it grades as 1,
    # and a task whose answer happens to be 1 would score full marks for it.
    expected = grade.load_expected(expected_file(tmp_path, [["2024", "1"]]))
    with pytest.raises(ValueError, match="invalid numeric value"):
        grade.evaluate('{"year": "2024", "value": true}\n', expected)


def test_a_quoted_number_is_recorded_not_fatal(tmp_path: Path) -> None:
    # The instruction asks for an unquoted number. Quoting one is a spelling
    # slip that hides no retrieval error, so it forfeits `passed` and keeps
    # the reward - the same treatment the old column label got.
    expected = grade.load_expected(expected_file(tmp_path, [["2024", "59"]]))
    result = grade.evaluate('{"year": "2024", "value": "59"}\n', expected)
    assert result.reward == 1.0
    assert result.contract_clean is False
    assert result.passed is False


def test_tolerance_is_half_a_unit_in_the_last_printed_place(tmp_path: Path) -> None:
    # A whole number tolerates 0.5, because that is the room rounding to the
    # nearest whole number leaves. A value printed to one decimal tolerates
    # 0.05, and no more - the instruction asks for one decimal, so accepting
    # ten distinct published values would grade something else.
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    whole = grade.load_expected(expected_file(tmp_path / "a", [["2024", "5626"]]))
    assert grade.evaluate(answer([["2024", 5626.4]]), whole).passed

    tenth = grade.load_expected(expected_file(tmp_path / "b", [["2024", "64.8"]]))
    assert grade.evaluate(answer([["2024", 64.83]]), tenth).passed
    assert not grade.evaluate(answer([["2024", 65.2]]), tenth).passed


def test_tolerance_is_read_from_the_column_not_the_cell(tmp_path: Path) -> None:
    # A one-decimal rate column prints "59" wherever the rounded figure ended
    # in zero. Reading that cell alone as whole-number precision would grade
    # that year ten times more loosely than every other year beside it.
    expected = grade.load_expected(
        expected_file(tmp_path, [["2024", "59"], ["2023", "58.4"]])
    )
    assert not grade.evaluate(answer([["2024", 59.3], ["2023", 58.4]]), expected).passed


def test_extra_rows_can_never_raise_the_reward(tmp_path: Path) -> None:
    # Answering every year in both label formats used to score 1.0: one of
    # each pair always matches and the surplus cost nothing. The denominator
    # is now the larger of asked-for and supplied, so hedging is paid for.
    rows = [["2024-25", 5626], ["2023-24", 5686]]
    expected = grade.load_expected(
        expected_file(tmp_path, [["2024-25", "5626"], ["2023-24", "5686"]])
    )
    clean = grade.evaluate(answer(rows), expected)
    hedged = grade.evaluate(
        answer(rows + [["2024", 5626], ["2023", 5686]]), expected
    )
    assert clean.reward == 1.0
    assert hedged.reward == 0.5


def test_main_reads_answer_file_and_writes_score(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected_path = expected_file(tmp_path, [["2024-25", "5626"], ["2023-24", "5686"]])
    answer_path = tmp_path / "answer.jsonl"
    reward_path = tmp_path / "reward.txt"
    report_path = tmp_path / "grade.json"
    answer_path.write_text(answer([["2024-25", 5626], ["2023-24", 5686]]))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "grade.py",
            "--expected", str(expected_path),
            "--answer", str(answer_path),
            "--reward", str(reward_path),
            "--report", str(report_path),
        ],
    )

    assert grade.main() == 0
    assert reward_path.read_text() == "1.0\n"
    assert json.loads(report_path.read_text())["passed"] is True


def test_every_failure_path_still_carries_a_reward(tmp_path: Path) -> None:
    # A report without a reward invites the reader to supply a default, and
    # the usual default is zero - which turns a run that never happened into
    # a run the model failed.
    for status, exc in (
        ("no_answer_file", FileNotFoundError("missing")),
        ("unparseable", json.JSONDecodeError("bad", "", 0)),
        ("bad_contract", ValueError("nope")),
    ):
        report = grade._failed(status, exc)
        assert report["reward"] == 0.0
