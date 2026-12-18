# tbench-harness-claude

Runs a named Claude model against IPEDS tasks in one container per trial,
grades the answer against the task's oracle, records why each trial ended, and
reports per-task scores — with trials this harness broke excluded from the
mean rather than scored zero.

Tasks, oracles and the grader live in `../ipeds-tbench/` and are read in place.
This package never writes there.

## Run it

Needs `uv`, `docker` and the `claude` CLI on your PATH.

```bash
uv sync --extra test                     # creates .venv and the `tbench` command
source .venv/bin/activate                # or prefix every command with .venv/bin/

claude setup-token                       # once; a container cannot read the keychain

cp -n ../.env.example ../.env            # -n: never clobber an existing .env
$EDITOR ../.env                          # paste the token and the server URL

docker build -t tbench-claude:2.1.237 image/

# start here: one task, one trial, about 2 minutes and $0.70
tbench run --model claude-sonnet-5 --k 1 --n 1 \
  --tasks ../ipeds-tbench/tasks/trend-01-admissions-admitted-student-enrollment-rate

# a full arm: 45 tasks x 3 trials = 135 trials, several hours and about $100
tbench run --model claude-sonnet-5 --tasks all --k 3 --n 3
tbench compare ../runs/<control> ../runs/<treatment>
```

**Run everything from `tbench-harness-claude/`.** Every relative path in this
document assumes it, including the `../` ones. Runs are written to the repo
root, so they are `../runs/<run-id>` from here.

`--k` trials per task, `--n` containers in flight, `--skill` mounts a skill
directory (omit it for the control arm). Trials run is `tasks x k`; `n` is only
how many containers are in flight at once.

`--tasks` takes task directories, given as separate arguments — so the tasks in
one run do not have to be siblings, and shell tab-completion works:

```bash
tbench run --model claude-sonnet-5 --k 3 --n 3 --tasks \
  ipeds-tbench/tasks/trend-01-admissions-admitted-student-enrollment-rate \
  ipeds-tbench/tasks/trend-02-admissions-applicant-admission-rate

tbench run --model claude-sonnet-5 --k 3 --n 3 --tasks ipeds-tbench/tasks/trend-0*
```

`--runs` moves where runs are written (default `../runs`), `--tasks-dir` moves
where bare slugs are resolved, and `--timeout` is the per-trial ceiling in
seconds (default 1800; a trial that hits it is recorded as `timeout` and scores
nothing rather than zero).

A bare slug is resolved under `--tasks-dir` (default `../ipeds-tbench/tasks`),
so `--tasks trend-01-admissions-admitted-student-enrollment-rate` still works,
as does the older comma-separated spelling. Omitting `--tasks` runs every task
under that directory. Named tasks keep the order you gave them; naming one
twice runs it once — `--k` is how you ask for more trials of the same task.

`--model` takes any of these ids, passed through to Claude Code unchanged —
nothing here validates it, so a typo fails inside the container rather than at
the command line. **Never append a date suffix**: `claude-sonnet-5`, not
`claude-sonnet-5-20251114`.

| Model | Id | Context | $/1M in — out |
|---|---|---|---|
| Fable 5 | `claude-fable-5` | 1M | 10 — 50 |
| Opus 5 | `claude-opus-5` | 1M | 5 — 25 |
| Opus 4.8 | `claude-opus-4-8` | 1M | 5 — 25 |
| Opus 4.7 | `claude-opus-4-7` | 1M | 5 — 25 |
| Opus 4.6 | `claude-opus-4-6` | 1M | 5 — 25 |
| Sonnet 5 | `claude-sonnet-5` | 1M | 2 — 10 |
| Sonnet 4.6 | `claude-sonnet-4-6` | 1M | 3 — 15 |
| Haiku 4.5 | `claude-haiku-4-5` | 200K | 1 — 5 |

`GET /v1/models` is the live list. The id you ask for is not the one recorded:
`capture.py` reads back the model that actually served the turn, so a run that
silently fell through to another model says so on every trial.

`tbench` reads `../.env` at startup for `CLAUDE_CODE_OAUTH_TOKEN` and
`US_EDU_MCP_URL`. Anything already exported in the shell wins over the file, so
CI keeps injecting its own values and a stale file cannot quietly redirect a
run at the wrong server. Neither value is ever printed or written to
`run.json`.

## What one trial is

Before the container starts, the data server is asked to identify itself: a
`tools/list` handshake whose answer is hashed into a digest of every tool's
name, description and schemas. A server that cannot be identified fails the
trial as `harness_error` rather than letting the agent flail against it, and
the digest is recorded on the trial so two runs can be told apart when the
server changed underneath them. `tbench compare` says so when the arms
disagree; it does not refuse to run.

Then: a fresh container, an empty working directory, the task's
`instruction.md` on stdin, and exactly one MCP server reachable. `Bash`,
`WebFetch` and `WebSearch` are denied, so the agent cannot fetch the published
answer — which is live on the web, and whose URL every oracle records. It writes
the answer file its own instruction names — `/logs/artifacts/answer.jsonl` for
the converted tasks. That path is real inside the container, and the harness
reads back the same path the instruction gave, so the committed instruction
runs verbatim with nothing rewritten.

Denial, not the allowlist, is what enforces this. `--allowed-tools` is not
honoured under `--permission-mode bypassPermissions`: the first sweep recorded
32 `Bash` calls against an allowlist that never named `Bash`. Only
`--disallowed-tools` holds.

## What you get

```
../runs/20260827-071442-claude-sonnet-5-noskill/
        ^^^^^^^^ ^^^^^^ ^^^^^^^^^^^^^^^ ^^^^^^^
        date     time   model           arm

  run.json        what was asked, plus harness / skill / server shas
                  (no grader — each task carries its own; see trial.json)
  ledger.jsonl    one line per trial — the only path to a number
  report.md       the summary and per-task tables
  trials/001/
    trial.json    reward, why it stopped, which model, which grader, which server
    stream.jsonl  Claude Code's own record of the turn
    prompt.txt    the instruction the agent was handed, byte for byte
    mcp.json      the one data server the container could reach
    stderr.txt    Claude Code's own complaints; empty is the good outcome
    exit          the shell exit code — 124 is our timeout
    answer.sha    the answer's digest, taken inside the container
    artifacts/
      answer.jsonl  the agent's bytes, checked against answer.sha
```

The run id is `YYYYMMDD-HHMMSS-<model>-<arm>`. The time is **Coordinated
Universal Time**, not local — the run above started at 12:44 local time — so a
run you remember by wall-clock is not under the name you expect. `<arm>` is the `--skill` directory's name, or
`noskill` when the flag is omitted, which is what makes a control and a
treatment sort next to each other.

**Why did this trial get 0?** — open `trials/NNN/trial.json`. One file.

## While it is running

`ledger.jsonl` gains a line per finished trial and `trials/NNN/` appears as each
one starts, so a run reports its own progress. Save this once:

```bash
cat > /tmp/tbench-watch.sh <<'WATCH'
#!/bin/sh
# Usage: sh /tmp/tbench-watch.sh <run-dir> [total-trials]
R=$1; TOTAL=${2:-?}
DONE=$(cat "$R/ledger.jsonl" 2>/dev/null | wc -l | tr -d ' ')
printf '%s  -  %s/%s trials done\n\n' "$(basename "$R")" "$DONE" "$TOTAL"
if [ -s "$R/ledger.jsonl" ]; then
  jq -r '"  \(.trial)  \(if .reward == null then "   -  " else "\(.reward)" end)  \(.stop|.[0:14])  \(.task|sub("^trend-";""))"' "$R/ledger.jsonl"
  printf '\n  mean so far  '
  jq -rs '[.[].reward|numbers] | if length==0 then "no measured trials" else "\(add/length*1000|round/1000)  over \(length) measured" end' "$R/ledger.jsonl"
else
  printf '  no trial has finished yet\n'
fi
L=$(ls -d "$R"/trials/*/ 2>/dev/null | tail -1)
[ -n "$L" ] || exit 0
printf '\n  in flight: %s\n' "$(basename "$L")"
printf '    task: %s\n' "$(head -1 "$L/prompt.txt" 2>/dev/null | sed 's/.*answer -- //' | cut -c1-70)"
printf '    last: %s\n' "$(tail -60 "$L/stream.jsonl" 2>/dev/null | jq -rc 'select(.type=="assistant") | .message.content[]? | select(.type=="tool_use") | "\(.name|sub("^mcp__[^_]+__";""))  \(.input|tostring|gsub("\\s+";" ")|.[0:56])"' | tail -1)"
printf '    turns: %s\n' "$(grep -c '"type":"assistant"' "$L/stream.jsonl" 2>/dev/null)"
WATCH

R=$(ls -dt ../runs/*/ | head -1)        # the newest run
watch -n 10 sh /tmp/tbench-watch.sh $R 18
```

```
20260827-110350-claude-sonnet-5-noskill  -  4/18 trials done

  001  1.0  answered  06-employees-instructional-staff-adjusted-nine-month-salary
  002  1.0  answered  06-employees-instructional-staff-adjusted-nine-month-salary
  003  0.9091  answered  06-employees-instructional-staff-adjusted-nine-month-salary
  004  1.0  answered  05-degrees-certificates-students-receiving-awards

  mean so far  0.977  over 4 measured

  in flight: 005
    task: How many students are awarded degrees/certificates at postsecondary
    last: run_sql  {"sql":"SELECT SUM(\"CTOTALT\") FROM ...
    turns: 12
```

No `watch` on your machine: `while sleep 10; do clear; sh /tmp/tbench-watch.sh $R 18; done`.
Trials appear in the ledger as they finish, and with `--n` above 1 they finish
out of order — a gap in the numbers is concurrency, not a lost trial.

## After a run

Every command below takes the **run directory**, never a file or a subdirectory
inside it. `report` reads `<run>/ledger.jsonl`.

```bash
R=../runs/20260827-071442-claude-sonnet-5-noskill

tbench report $R                      # re-render; also already at $R/report.md
tbench compare runs/<control> runs/<treatment>
```

The summary reads:

```
  mean reward    1.0000        (over 1 measured)
  solved (1.0)   1 / 1
  not measured   0 / 1 trials (0.0%)
```

`not measured` is the number to look at first. Those trials have no score
because this harness ended them, and the mean is taken over the rest — a high
mean over two measured trials out of thirty is not a result.

### One trial

```bash
jq . $R/trials/001/trial.json                    # reward, stop reason, model, server
jq -r .why $R/trials/001/trial.json              # the stop reason in a sentence
cat $R/trials/001/artifacts/answer.jsonl         # what it actually wrote
```

`grade.wrong` names the years it got wrong and what was expected; `grade.missing`
names years it never wrote; `grade.unexpected` names years nobody asked for.

Two results that look alike and are not:

- `reward: 1.0` with `passed: false` — read `grade.contract_clean`. The numbers
  were right but the shape was not, usually a value quoted as `"19.4"` instead of
  written as `19.4`. That is a wording problem in the instruction, not a model
  failure.
- `stop: no_answer_file` — it finished and wrote nothing, which scores 0.0 and
  is a model failure. Distinct from a wrong answer, and from
  `stop: timeout`, which scores nothing at all.

### What the agent did

`stream.jsonl` is Claude Code's own record of the turn, one JSON object per
line. This renders it as a readable timeline — every tool call, every result,
and the prose it finished with:

```bash
jq -r '
  if .type=="assistant" then .message.content[]? |
       if   .type=="tool_use" then "\u2192 \(.name|sub("^mcp__[^_]+__";""))  \(.input|tostring|gsub("\\s+";" ")|.[0:100])"
       elif .type=="text"     then "\n\(.text)\n"
       else empty end
  elif .type=="user" then .message.content[]? | select(.type=="tool_result") |
       "  \u2190 \(if .is_error then "ERROR " else "" end)\(.content|tostring|gsub("\\s+";" ")|.[0:100])"
  elif .type=="result" then "\n\u2500\u2500 \(.subtype)  \(.num_turns) turns  $\(.total_cost_usd|.*100|round/100)"
  else empty end' $R/trials/001/stream.jsonl
```

```
→ search_catalog  {"query":"admissions","year":2014}
  ← {"tables":[{"dataset":"ipeds","table_id":"ipeds_y2014_adm2014_rv", ...
→ run_sql  {"sql":"SELECT SUM(a.\"ADMSSN\") AS admitted, SUM(a.\"ENRLT\") AS enrolled FROM ...
  ← {"rows":[{"admitted":2106893,"enrolled":612654}]}

── success  21 turns  $0.74
```

To watch a trial in flight, save that filter once and reuse it:

```bash
cat > /tmp/timeline.jq <<'FILTER'
if .type=="assistant" then .message.content[]? |
     if   .type=="tool_use" then "→ \(.name|sub("^mcp__[^_]+__";""))  \(.input|tostring|gsub("\\s+";" ")|.[0:100])"
     elif .type=="text"     then "\n\(.text)\n"
     else empty end
elif .type=="user" then .message.content[]? | select(.type=="tool_result") |
     "  ← \(if .is_error then "ERROR " else "" end)\(.content|tostring|gsub("\\s+";" ")|.[0:100])"
elif .type=="result" then "\n── \(.subtype)  \(.num_turns) turns  $\(.total_cost_usd|.*100|round/100)"
else empty end
FILTER

tail -f $R/trials/001/stream.jsonl | jq -rf /tmp/timeline.jq
```

Parallel tool calls interleave, so a run of `→ →` followed by `← ←` is the
model calling two tools at once, not a missing result.

Two narrower cuts, when the timeline is more than you need:

```bash
# just the SQL it ran
jq -r '.message.content[]? | select(.type=="tool_use")
        | select(.name|test("run_sql|query_data")) | .input.sql? // empty' \
  $R/trials/001/stream.jsonl

# just the tool names, to see the shape of the approach
jq -r '.message.content[]? | select(.type=="tool_use") | .name' \
  $R/trials/001/stream.jsonl | sed 's/^mcp__[^_]*__//' | uniq -c
```

`prompt.txt` is the instruction the agent was handed, byte for byte — read it
when a task scores badly across every trial, because the fault is usually
there. `stderr.txt` should be empty; anything in it is Claude Code itself
complaining. `exit` is the shell exit code (`124` is our timeout), and
`answer.sha` is the digest taken **inside** the container, compared against the
bytes on disk so a corrupted answer is never graded as a wrong one.

### Across trials

```bash
# every task's scores, worst first
jq -rs 'group_by(.task)[] | {task: .[0].task,
        mean: ([.[].reward | numbers] | add / length)} | "\(.mean)  \(.task)"' \
  $R/ledger.jsonl | sort -n

# which trials this harness ended, and why
# no output means every trial was measured, which is what you want
jq -r 'select(.measured == false) | "\(.trial)  \(.stop)  \(.task)"' $R/ledger.jsonl
```

## The rule this harness exists for

A trial has a reward only if the agent had its turn. If our clock, our turn
limit, the rate limit, or the data server ended it, `reward` is `null` and
`tbench` **raises** rather than averaging it. An agent that finished and wrote
nothing scores 0.0 — that is a model failure. An agent we interrupted has no
score at all.

`Stop` in `types.py` lists the eight ways a turn ends and which three count.

## Reading the code

`src/tbench/README.md` — the eleven modules in the order they make sense,
one job each.

## Checks

```bash
uv run --project . --extra test --python 3.12 pytest -q tests
uv run --project . --extra test --python 3.12 ruff check src tests
```
