#!/usr/bin/env python3
"""Score one JSON Lines answer against the published oracle.

The answer is a file of JSON objects, one per line, each naming a year and
the value or values for that year. The oracle keeps the publisher's own
table shape, so this module is the only place the two representations meet.
"""
from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

DASH_TRANSLATION = str.maketrans(
    {
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
    }
)
YEAR = re.compile(
    r"(?P<start>(?:19|20)\d{2})"
    r"(?:\s*[-/]\s*(?P<end>(?:(?:19|20)\d{2}|\d{2})))?"
)
YEAR_KEY = "year"
#: One value column is `value`; two or more are `values`, in oracle order.
SCALAR_KEY = "value"
VECTOR_KEY = "values"


@dataclass(frozen=True)
class Table:
    rows: tuple[tuple[str, ...], ...]

    @property
    def by_year(self) -> dict[str, tuple[str, ...]]:
        return {row[0]: row[1:] for row in self.rows}


@dataclass(frozen=True)
class Evaluation:
    passed: bool
    found: dict[str, tuple[str, ...]]
    missing: tuple[str, ...]
    wrong: dict[str, dict[str, tuple[str, ...]]]
    unexpected: dict[str, tuple[str, ...]]
    rows_expected: int = 0
    rows_correct: int = 0
    rows_submitted: int = 0
    contract_clean: bool = True

    @property
    def reward(self) -> float:
        # The denominator is the larger of what was asked for and what was
        # supplied, so extra rows can never be free. Without it, answering
        # every year in both label formats scores 1.0: one of each pair
        # always matches, and the surplus costs nothing.
        denominator = max(self.rows_expected, self.rows_submitted)
        if not denominator:
            return 0.0
        return round(self.rows_correct / denominator, 4)

    def report(self) -> dict[str, Any]:
        return {
            "status": "graded",
            "passed": self.passed,
            "reward": self.reward,
            "rows_expected": self.rows_expected,
            "rows_correct": self.rows_correct,
            "rows_submitted": self.rows_submitted,
            "contract_clean": self.contract_clean,
            "fraction_correct": (
                round(self.rows_correct / self.rows_expected, 4)
                if self.rows_expected
                else 0.0
            ),
            "found": {year: list(values) for year, values in self.found.items()},
            "missing": list(self.missing),
            "wrong": {
                year: {
                    "expected": list(values["expected"]),
                    "actual": list(values["actual"]),
                }
                for year, values in self.wrong.items()
            },
            "unexpected": {
                year: list(values) for year, values in self.unexpected.items()
            },
        }


def _canonical_year(raw: str) -> str:
    value = raw.translate(DASH_TRANSLATION).replace("\u00a0", " ").strip()
    match = YEAR.fullmatch(value)
    if match is None:
        raise ValueError(f"invalid academic year: {raw}")

    start = int(match.group("start"))
    end_text = match.group("end")
    if end_text is None:
        return f"{start:04d}"
    end = int(end_text)
    if len(end_text) == 2:
        end += (start // 100) * 100
        if end < start:
            end += 100
    if end < start or end > start + 99:
        raise ValueError(f"invalid academic year: {raw}")
    return f"{start:04d}-{end % 100:02d}"


def _canonical_number(raw: Any) -> str:
    """One numeric spelling, from a JSON number or a numeric string.

    Booleans are rejected before the integer branch can claim them: `True` is
    an `int` in Python, so `{"value": true}` would otherwise be graded as 1.
    """
    if isinstance(raw, bool):
        raise ValueError(f"invalid numeric value: {raw}")
    if isinstance(raw, (int, Decimal)):
        number = Decimal(raw)
    elif isinstance(raw, float):
        # Only reachable if a caller parsed without parse_float=Decimal.
        number = Decimal(str(raw))
    elif isinstance(raw, str):
        value = raw.strip().replace(",", "").replace("$", "")
        value = value.replace("\u00a3", "").replace("\u20ac", "")
        value = value.rstrip("%").strip()
        negative = value.startswith("(") and value.endswith(")")
        if negative:
            value = "-" + value[1:-1]
        try:
            number = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError(f"invalid numeric value: {raw}") from exc
    else:
        raise ValueError(f"invalid numeric value: {raw}")
    if not number.is_finite():
        raise ValueError(f"invalid numeric value: {raw}")
    if number == 0:
        return "0"
    return format(number.normalize(), "f")


def _column_places(rows: tuple[tuple[str, ...], ...], index: int) -> int:
    """How many decimals the publisher rounds this column to.

    Read from the column, not the cell. A rate column printed to one decimal
    contains values like "76" wherever the rounded figure happened to end in
    zero, and reading that single cell as whole-number precision would grade
    it ten times more loosely than every other year in the same column. The
    instruction already states one rounding rule per column, computed this
    same way; this makes the grader agree with what the agent was told.
    """
    return max(len(row[index].partition(".")[2]) for row in rows)


def _tolerance(places: int) -> Decimal:
    # Half a unit in the last place the publisher rounds to. Counts get 0.5,
    # which is exact match. A one-decimal rate gets 0.05, not 0.5 - wide
    # enough matters, because 0.5 on a rate accepts ten distinct published
    # values and passes a straight line drawn between two known years.
    return Decimal(1).scaleb(-places) / 2


def _numbers_match(expected: str, actual: str, places: int) -> bool:
    return abs(Decimal(actual) - Decimal(expected)) <= _tolerance(places)


def _rows_match(
    expected: tuple[str, ...], actual: tuple[str, ...], places: tuple[int, ...]
) -> bool:
    return len(expected) == len(actual) and all(
        _numbers_match(e, a, p)
        for e, a, p in zip(expected, actual, places, strict=True)
    )


def load_expected(path: Path) -> Table:
    """The publisher's table, still in its own shape."""
    raw = json.loads(path.read_text(), parse_float=Decimal)
    table = raw.get("table") if isinstance(raw, dict) else None
    if not isinstance(table, dict):
        raise ValueError("expected file has no table")
    columns, rows = table.get("columns"), table.get("rows")
    if not isinstance(columns, list) or len(columns) < 2:
        raise ValueError("expected table requires at least two columns")
    if not isinstance(rows, list) or not rows:
        raise ValueError("expected table has no rows")

    normalized: list[tuple[str, ...]] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, list) or len(row) != len(columns):
            raise ValueError("expected table row width does not match columns")
        year = _canonical_year(row[0])
        if year in seen:
            raise ValueError(f"expected table has duplicate year: {year}")
        seen.add(year)
        normalized.append((year, *(_canonical_number(cell) for cell in row[1:])))
    return Table(tuple(normalized))


def _record(number: int, line: str, allowed: set[str]) -> dict[str, Any]:
    """One line, checked for shape before anything is read out of it."""
    try:
        record = json.loads(line, parse_float=Decimal)
    except json.JSONDecodeError as exc:
        raise ValueError(f"line {number} is not valid JSON: {exc}") from exc
    if not isinstance(record, dict):
        raise ValueError(f"line {number} is not a JSON object")
    if set(record) != allowed:
        raise ValueError(
            f"line {number} keys must be exactly: {', '.join(sorted(allowed))}"
        )
    return record


def _cells(record: dict[str, Any], key: str, count: int, number: int) -> list[Any]:
    cells = record[key] if key == VECTOR_KEY else [record[key]]
    if key == VECTOR_KEY and not isinstance(cells, list):
        raise ValueError(f"line {number}: {VECTOR_KEY} must be a JSON array")
    if len(cells) != count:
        raise ValueError(
            f"line {number} carries {len(cells)} values, expected {count}"
        )
    return cells


def load_answer(text: str, value_count: int) -> tuple[Table, bool]:
    """Parse the answer file. Returns the table and whether types were clean.

    Strict about shape, forgiving about spelling. A missing line, a duplicate
    year, an unknown key or a malformed line voids the whole answer, because
    the instruction states the shape exactly and there is no partial credit
    for an answer that does not meet the contract it was given. But a number
    written as `"19.4"` instead of `19.4` is a quoting slip, not a retrieval
    error - it is recorded, costs `passed`, and keeps the reward. Discarding
    twenty-three correct figures over a pair of quotes measures typing.
    """
    key = SCALAR_KEY if value_count == 1 else VECTOR_KEY
    allowed = {YEAR_KEY, key}
    rows: list[tuple[str, ...]] = []
    seen: set[str] = set()
    clean = True

    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        record = _record(number, line, allowed)
        raw_year = record[YEAR_KEY]
        if not isinstance(raw_year, str):
            clean = False
            raw_year = str(raw_year)
        year = _canonical_year(raw_year)
        if year in seen:
            raise ValueError(f"duplicate year: {year}")
        seen.add(year)
        cells = _cells(record, key, value_count, number)
        clean = clean and not any(isinstance(cell, str) for cell in cells)
        rows.append((year, *(_canonical_number(cell) for cell in cells)))

    if not rows:
        raise ValueError("answer file has no JSON lines")
    return Table(tuple(rows)), clean


def evaluate(text: str, expected: Table) -> Evaluation:
    value_count = len(expected.rows[0]) - 1
    actual, clean = load_answer(text, value_count)

    places = tuple(
        _column_places(expected.rows, i) for i in range(1, value_count + 1)
    )
    found = actual.by_year
    expected_rows = expected.by_year
    missing = tuple(year for year in expected_rows if year not in found)
    wrong = {
        year: {"expected": values, "actual": found[year]}
        for year, values in expected_rows.items()
        if year in found and not _rows_match(values, found[year], places)
    }
    unexpected = {
        year: values for year, values in found.items() if year not in expected_rows
    }
    rows_expected = len(expected_rows)
    rows_correct = rows_expected - len(missing) - len(wrong)
    return Evaluation(
        passed=not missing and not wrong and not unexpected and clean,
        found=found,
        missing=missing,
        wrong=wrong,
        unexpected=unexpected,
        rows_expected=rows_expected,
        rows_correct=rows_correct,
        rows_submitted=len(found),
        contract_clean=clean,
    )


def _failed(status: str, exc: Exception) -> dict[str, Any]:
    # Every exit carries a reward. A report without one invites the reader
    # to substitute a default, and the usual default is zero - which is how
    # a run that never happened becomes a run the model failed.
    return {
        "status": status,
        "passed": False,
        "reward": 0.0,
        "rows_expected": 0,
        "rows_correct": 0,
        "rows_submitted": 0,
        "contract_clean": False,
        "fraction_correct": 0.0,
        "error": str(exc),
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--expected", type=Path, required=True)
    parser.add_argument("--answer", type=Path, required=True)
    parser.add_argument("--reward", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        result = evaluate(args.answer.read_text(), load_expected(args.expected))
        report = result.report()
    except FileNotFoundError as exc:
        report = _failed("no_answer_file", exc)
    except json.JSONDecodeError as exc:
        report = _failed("unparseable", exc)
    except (OSError, ValueError) as exc:
        report = _failed("bad_contract", exc)

    args.reward.parent.mkdir(parents=True, exist_ok=True)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.reward.write_text(f"{report['reward']}\n")
    args.report.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print("PASS" if report["passed"] else "FAIL")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
