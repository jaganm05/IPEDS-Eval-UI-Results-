# pipeline-ui

A local web page for running the IPEDS benchmark: tick the models, tick the
tasks (or all), press Start. It runs the same `tbench` commands as README.md,
from the repo root, so results land in `runs/` exactly as before.

```bash
python pipeline-ui/server.py              # any Python 3.9+, no packages needed
# open http://127.0.0.1:8765              (--port to change)
```

| Tab | What it does |
|---|---|
| Run | Pick Haiku 4.5 / Sonnet 5.5 / Opus 5.5 (or any model id), pick tasks by subject, search, or all, set `k`, `n`, timeout, optional `--skill`. Shows trial count and the exact commands before launch. Several models run one after another by default (they share your plan quota). |
| Jobs | Live log and progress for each run started here. Cancel stops tbench and its trial containers. |
| Results | Every folder in `runs/`: progress, mean reward, solved, not measured, time, tokens, cost. Open a run for per-task scores; click a score for the trial: wrong/missing years, the answer, and the transcript as a timeline. |
| Compare | `tbench compare` between two runs (skill vs no skill, or two models). |
| Setup | Checks uv, Docker, the agent image (one-click build), and the two `.env` values. |

## Time, tokens and token leaks

Results shows agent time, tokens and cost per run, per task and per trial (hover a number for the
input / output / cache split). They come from the last `result` line of each trial's transcript, where
Claude Code keeps a running total for the session. tbench's own `cost_usd` adds those running totals up, so it
overstates multi-turn trials; the UI shows the corrected cost and, when they differ, what tbench recorded.

To find where tokens leak:

- **Token use by trial** (in a run) lists trials highest first. ⚠ marks a trial over 2x the run's median
  or one that matches a leak pattern.
- **Token diagnosis** (open a trial) splits tokens between the main agent and each helper subagent, plots the
  context size of every API call, and lists tool calls and errors, repeated identical calls, and the largest
  tool results. Every API call is billed for the whole context, so the usual leaks are helper subagents
  redoing work, failed calls being retried, big results kept in context, and long call chains.
- Export adds time and tokens per run and per task.

All of this is read from files on disk; it uses no tokens.

## Part 1 workflow

1. Run tab: tick **Haiku 4.5** and **Sonnet 5.5**, keep **All tasks**, `k = 3`, Start.
   Haiku runs first, then Sonnet.
2. If trials end `rate_limited`: once your limit resets, open the run in Results
   and press **Re-run tasks with unmeasured trials**. The Run tab opens with those
   tasks and that model already ticked.
3. In Results, each task below 1.0 has a box for the one-line "what went wrong".
   The grey hint is built from `grade.wrong` / `grade.missing`. Read the transcript
   before you write the line. Notes are saved to `runs/<run>/ui-notes.json`.
4. Tick both runs and press **Export failure notes**. You get one markdown file with
   the mean reward and a line for each failing task, per model. Keep each run's
   `report.md` with it.

## Notes

- Binds to 127.0.0.1 only and refuses cross-origin POSTs.
- The token and the data server URL are never shown or served. `mcp.json` is never
  served, and the URL is redacted from logs and transcripts the page shows.
  `runs/` still contains it on disk, so do not share that folder.
- Job logs go to `pipeline-ui/jobs/` (gitignored). The job list only lives while the
  server runs, but Results always reads `runs/` directly, so nothing is lost on restart.
- If you stop the server during a run, tbench keeps running in the background and
  keeps writing to `runs/`. Results shows its progress when you start the server again.
- Re-runs create a new run folder; they never modify an existing one. The UI writes
  only `ui-notes.json` inside run folders and does not touch tasks or the harness.
