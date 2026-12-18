# Reading the code

In this order. Each file has one job.

| # | File | Job |
|---|---|---|
| 1 | `types.py` | every noun, declared once |
| 2 | `tasks.py` | read tasks from `ipeds-tbench`, never write |
| 3 | `server.py` | ask the data server which server it is |
| 4 | `runner.py` | start one container |
| 5 | `capture.py` | read what it left behind |
| 6 | `verdict.py` | grade the answer, classify the ending |
| 7 | `results.py` | the ledger; refuses to average an unmeasured trial |
| 8 | `schedule.py` | k trials, n in flight |
| 9 | `report.py` | the three readouts |
| 10 | `env.py` | repository-local defaults from `.env` |
| 11 | `cli.py` | `run`, `report`, `compare` |

Files 1–6 are one trial. Add 7–9 for a whole experiment.

The package README is two directories up.
