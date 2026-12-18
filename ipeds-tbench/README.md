# IPEDS Terminal-Bench Tasks

45 one-question tasks over the NCES IPEDS data. Each asks an agent to compute an
annual table through the `us-edu-mcp` MCP server and write it to a file
that an offline grader scores. Read in place by `tbench-harness-claude`; nothing here
is written by it.

## Layout

```text
tasks/           one directory per question
  instruction.md   the prompt, verbatim — the only file the agent sees
  task.toml        Harbor config: timeouts, network mode, resources
  environment/     the agent container
  tests/           expected.json (the oracle), grade.py, test.sh
task-template/   the files copied byte-for-byte into each task's tests/
tests/           grader tests
docs/            oracle-reproduction.md
```

## Answer contract

The agent writes UTF-8 JSON Lines to the path its own instruction names, one
object per line:

```
{"year": "2024", "value": 19.4}
```

`year` is a string; `value` is an unquoted number, or `values` is an array for
the one task with two measures. A duplicate year or an unknown key
scores 0. A missing year lowers the reward to the fraction of years correct. A quoted number is recorded and forfeits `passed`, but
keeps the reward.

Tolerance is half a unit in the last place the publisher rounds that column to,
read from the column rather than the cell: a whole number must match exactly, a
one-decimal rate gets 0.05.

All 45 tasks are on this contract, numbered `trend-01` … `trend-45`.

Four series have gaps and say so in Data Context: `trend-08` (2014 not
collected), `trend-33` and `trend-34` (even-numbered years only), `trend-41`
(odd-numbered years only). `trend-41` is the only task with two measures, so
it uses `values` rather than `value`.

## Grade one answer by hand

```bash
T=tasks/trend-01-admissions-admitted-student-enrollment-rate
python3 $T/tests/grade.py \
  --expected $T/tests/expected.json \
  --answer   my-answer.jsonl \
  --reward   /tmp/reward.txt \
  --report   /tmp/grade.json
```

Prints `PASS`/`FAIL`. No container needed, so a hand-written answer can prove a
task is passable before a trial is spent on it.

## Maintenance

Tasks are hand-maintained. Nothing generates them.

`tests/expected.json` records the publisher's own query under
`question.current_question_year` — the authoritative population definition,
never visible to the agent. [oracle-reproduction.md](docs/oracle-reproduction.md)
reports which oracles reproduce from the database, and why answers most often
miss.

```bash
uv run --project ../tbench-harness-claude --extra test --python 3.12 pytest -q tests
```
