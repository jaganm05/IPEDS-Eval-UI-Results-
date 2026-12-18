# us-edu-tbench-eval

45 eval tasks over U.S. higher-education data (NCES IPEDS), plus `tbench`: runs Claude Code on each task in Docker, grades the answer, reports scores.

| Path | Contents |
|---|---|
| `ipeds-tbench/tasks/` | 45 tasks, one folder each |
| `ipeds-tbench/task-template/` | Grader files, copied into every task |
| `tbench-harness-claude/` | The `tbench` command |
| `runs/` | Run output. Created by `tbench run`. Not committed. |
| `pipeline-ui/` | Local web UI: pick models and tasks, run, read results. `python pipeline-ui/server.py` |

Run every command in this file from the repo root.

## 1. Install

| Need | Check | Get it |
|---|---|---|
| git | `git --version` | https://git-scm.com |
| Docker, running | `docker info` | Docker Desktop, or colima (`colima start`). With colima, keep the repo under your home folder. |
| uv | `uv --version` | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| Node.js + npm | `npm --version` | https://nodejs.org |
| Claude Code | `claude --version` | `npm install -g @anthropic-ai/claude-code`. Any recent version: used only for `claude setup-token`. Trials use the version in the image. |
| Paid Claude plan | | Pro, Max, Team or Enterprise. Needed for `claude setup-token`. |

uv installs Python 3.12 and every package on first use.

## 2. Set up (once)

```bash
git clone https://github.com/rupenp/us-edu-tbench-eval.git   # private: ask the owner for access
cd us-edu-tbench-eval                                       # the cloned folder
cp .env.example .env
claude setup-token                                          # prints a token
```

Edit `.env`:

| Variable | Value |
|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` | Token printed by `claude setup-token` |
| `US_EDU_MCP_URL` | Data server URL, sent to you privately by the repo owner. Ends in `/mcp`. Never commit or share it. |

```bash
docker build -t tbench-claude:2.1.237 tbench-harness-claude/image   # agent image, about 1 min
uv run --project tbench-harness-claude tbench --help                # installs packages
```

## 3. Smoke test: one task, one trial

```bash
uv run --project tbench-harness-claude tbench run \
  --model claude-sonnet-5-5 --k 1 --n 1 \
  --tasks trend-01-admissions-admitted-student-enrollment-rate
```

Takes about 1 to 2 minutes. The output includes these lines, then a per-task table:

```text
  001  trend-01-admissions-admitted-student-enrollmen    1.000  answered
  mean reward    1.0000        (over 1 measured)
  not measured   0 / 1 trials (0.0%)
```

`answered` with any reward means setup works. Any other word: see Troubleshooting.

## 4. Full run

```bash
uv run --project tbench-harness-claude tbench run --model claude-sonnet-5-5 --tasks all --k 3 --n 3
```

| Flag | Meaning | Default |
|---|---|---|
| `--model` | Claude model id, no date suffix: `claude-sonnet-5-5`, `claude-opus-5-5` | required |
| `--tasks` | Task folder names or paths, or `all` | `all` |
| `--k` | Trials per task | `3` |
| `--n` | Trials running at once | `1` |
| `--timeout` | Seconds per trial | `1800` |
| `--skill` | Skill folder given to the agent. Its name replaces `noskill` in the run name. | none |
| `--runs` | Output folder | `runs/` |

Trials = tasks × `--k`. `--tasks all --k 3` = 135 trials. Each trial uses your Claude plan quota.

## 5. Results

```text
runs/<UTC-date>-<UTC-time>-<model>-noskill/
  report.md                          summary + per-task scores
  ledger.jsonl                       one line per trial
  trials/001/trial.json              reward, stop reason, model, data server
  trials/001/artifacts/answer.jsonl  what the agent wrote
  trials/001/stream.jsonl            full Claude Code transcript
  trials/001/mcp.json                contains the data server URL: do not share runs/
```

```bash
R=runs/$(ls -t runs | head -1)                          # newest run folder
uv run --project tbench-harness-claude tbench report $R
jq '{reward, passed, stop, why, model, turns, seconds, cost_usd, wrong: .grade.wrong, missing: .grade.missing}' $R/trials/001/trial.json
uv run --project tbench-harness-claude tbench compare runs/<control-run> runs/<treatment-run>
```

`grader` and `server` in the report are version fingerprints of the grader and the data server. Keep them with your results.

| `reward` | Meaning |
|---|---|
| `1.0` | Every year correct |
| `0.0` to `1.0` | Fraction of years correct |
| `null` | Not measured: timeout, rate limit, API error, turn limit, or a harness failure. Left out of the mean. |

`stop` in `trial.json` says why the trial ended.

## 6. Add a task

```bash
cp -R ipeds-tbench/tasks/trend-01-admissions-admitted-student-enrollment-rate ipeds-tbench/tasks/<new-slug>
```

| File in `ipeds-tbench/tasks/<new-slug>/` | Action |
|---|---|
| `instruction.md` | Keep the start of line 1, up to `to calculate the answer --`. Replace the question after it and the `Data Context` bullets. Keep the `Write the answer to ...` line. In `File contract`, set the line count, year range, value type and decimals to match `tests/expected.json`. |
| `tests/expected.json` | Set `table.columns` and `table.rows` from the NCES IPEDS Trend Generator (https://nces.ed.gov/ipeds/TrendGenerator/). Write each value as a string with the decimals NCES publishes. The grader reads only `table`; update the other fields as notes. |
| `task.toml` | Set `name = "us-edu-tbench/<new-slug>"` and `[metadata]` `subject`, `source_subject_id`, `source_question_id`, `expected_rows`, `expected_columns`. `tbench` does not read this file. |
| `tests/grade.py`, `tests/test.sh`, `tests/Dockerfile`, `environment/Dockerfile` | Do not edit. Identical in every task. |

Write a correct answer by hand in `my-answer.jsonl`, one line per year, in the shape the task's `instruction.md` asks for:

```text
{"year": "2014", "value": 29.1}
{"year": "2003", "values": [6730506, 17330775]}      # tasks with two measures
```

Check the grader passes it, then run the task:

```bash
T=ipeds-tbench/tasks/<new-slug>
uv run --project tbench-harness-claude python $T/tests/grade.py \
  --expected $T/tests/expected.json --answer my-answer.jsonl \
  --reward /tmp/reward.txt --report /tmp/grade.json                  # prints PASS or FAIL
jq '.error, .missing, .wrong' /tmp/grade.json                        # why it failed
uv run --project tbench-harness-claude tbench run --model claude-sonnet-5-5 --k 1 --n 1 --tasks <new-slug>
```

Then raise the task count in `tbench-harness-claude/tests/test_harness.py` (`assert len(tasks) == 45`) and run step 7.

Answer format and grading tolerance: `ipeds-tbench/README.md`.

## 7. Tests

```bash
uv run --project tbench-harness-claude --extra test pytest -q tbench-harness-claude/tests ipeds-tbench/tests
```

## Troubleshooting

| Symptom | Fix |
|---|---|
| `error: not set: ...` | Fill that variable in `.env` |
| Wrong token or URL used | A variable exported in your shell overrides `.env`. Run `unset CLAUDE_CODE_OAUTH_TOKEN US_EDU_MCP_URL`. |
| `stop: harness_error`, `note` says the data server did not identify itself | Check `US_EDU_MCP_URL`. Ask the owner for a current URL. |
| `stop: harness_error`, empty `note`, no `stream.jsonl` | Docker could not run the trial. Check `docker info` and `docker image inspect tbench-claude:2.1.237`. With colima, move the repo under your home folder. |
| `stop: rate_limited` | Claude plan limit reached. Wait, or lower `--n`. |

## More

- `tbench-harness-claude/README.md`: how a trial runs, every output file, jq recipes. Its commands run from `tbench-harness-claude/`.
- `ipeds-tbench/README.md`: answer format, grading tolerance
