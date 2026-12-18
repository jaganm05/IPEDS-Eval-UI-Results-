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
| Results | Every folder in `runs/`: progress, mean reward, solved, not measured, cost. Open a run for per-task scores; click a score for the trial: wrong/missing years, the answer, and the transcript as a timeline. |
| Compare | `tbench compare` between two runs (skill vs no skill, or two models). |
| Setup | Checks uv, Docker, the agent image (one-click build), and the two `.env` values. |

## Two runners: tbench and Harbor

Tick one or both on the Run tab. Both run the same task folders in `ipeds-tbench/tasks/`.

| | tbench | Harbor |
|---|---|---|
| Command | `uv run --project tbench-harness-claude tbench run ...` | `harbor run -p ipeds-tbench/tasks -a claude-code ...` |
| Output | `runs/` | `runs-harbor/` (gitignored) |
| Agent network | open; isolation is by denied tools | the task's `task.toml` allowlist, enforced: only `api.anthropic.com` and the data server |
| Grader | `tests/grade.py`, run by tbench | the same `tests/test.sh` -> `grade.py`, in a separate offline container |

The Harbor run is set up to match tbench: Claude Code 2.1.237, Bash/WebFetch/WebSearch/NotebookEdit
denied, the one `us-edu-mcp` server, every model alias pinned to the chosen model, and your
subscription token (`CLAUDE_FORCE_OAUTH=1`). A Harbor trial that times out, hits the rate limit,
or errors has no score, the same rule as tbench. Results, Live, export and Compare read both runners; the **Runner** filter (All / tbench / Harbor) on Results and Compare narrows the list, and export only includes ticked runs the filter shows.
Harbor runs don't record the data-server fingerprint, so Compare says it can't check that.

Harbor needs:

- `uv tool install harbor`
- A Docker kernel with `CONFIG_NFT_FIB_INET`, so Harbor can switch a container from public
  network (setup) to the allowlist (agent). On Windows, WSL 3.0.5 (kernel 6.18) has it; WSL 2.6.1
  (kernel 6.6) did not. Fix: `wsl --update`, `wsl --shutdown`, restart Docker Desktop. The Setup tab checks this.

The first Harbor trial of each task builds that task's image (a few minutes, once).
The MCP config Harbor needs is written to `pipeline-ui/.secrets/` (gitignored, holds the URL).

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
