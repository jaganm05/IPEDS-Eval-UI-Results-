"""Local web UI for the IPEDS benchmark: tbench and Harbor runners.

    python pipeline-ui/server.py            # then open http://127.0.0.1:8765

Standard library only. It never reimplements a harness:

- tbench runs are the real `uv run --project tbench-harness-claude tbench run ...`
  command, started from the repo root exactly as README.md says. Output: runs/.
- Harbor runs are `harbor run -p ipeds-tbench/tasks -a claude-code ...` on the
  same task folders, configured to match tbench (same Claude Code version,
  same denied tools, same data server, model pinned for subagents). Output:
  runs-harbor/.

Both are read into one record shape (the tbench ledger's), so Results, Live,
export and compare treat them alike. A trial the harness interrupted (timeout,
rate limit, error) has reward None - never zero - in both.

Secrets: the server reports whether CLAUDE_CODE_OAUTH_TOKEN / US_EDU_MCP_URL
are set, never their values, never serves mcp.json, and redacts the data
server URL from any text it does serve. It binds to 127.0.0.1 only.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

UI_DIR = Path(__file__).resolve().parent
REPO = UI_DIR.parent
TASKS_DIR = REPO / "ipeds-tbench" / "tasks"
RUNS_DIR = REPO / "runs"
HARBOR_DIR = REPO / "runs-harbor"
ENV_FILE = REPO / ".env"
JOBS_DIR = UI_DIR / "jobs"
SECRETS_DIR = UI_DIR / ".secrets"
IMAGE = "tbench-claude:2.1.237"
CLAUDE_CODE_VERSION = "2.1.237"          # what the tbench image pins
DENIED_TOOLS = "Bash,WebFetch,WebSearch,NotebookEdit"   # what tbench denies
HARNESS = "tbench-harness-claude"
SECRETS = ("CLAUDE_CODE_OAUTH_TOKEN", "US_EDU_MCP_URL")
IS_WINDOWS = os.name == "nt"
HARBOR_PREFIX = "harbor."                # run ids of Harbor jobs

MODELS = [
    {"id": "claude-haiku-4-5", "label": "Haiku 4.5", "note": "cheap - run first"},
    {"id": "claude-sonnet-5-5", "label": "Sonnet 5.5", "note": "baseline"},
    {"id": "claude-opus-5-5", "label": "Opus 5.5", "note": "strong reference"},
]

SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]+$")
MODEL_ID = re.compile(r"^claude-[a-z0-9.-]+$")
RATE_LIMIT = re.compile(r"hit your (session|usage|weekly) limit|rate.?limit", re.I)

WHY = {
    "answered": "the agent finished and wrote an answer file",
    "no_answer_file": "the agent finished without writing an answer file",
    "refused": "the agent declined the task",
    "max_turns": "a turn limit stopped the agent mid-task",
    "timeout": "the clock stopped the agent mid-task",
    "rate_limited": "the subscription rate limit stopped the agent",
    "api_error": "the model provider returned an error",
    "harness_error": "the harness broke before the agent could answer",
}


# --------------------------------------------------------------------------- env

def read_env_file() -> dict[str, str]:
    values: dict[str, str] = {}
    if not ENV_FILE.is_file():
        return values
    for raw in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.removeprefix("export ").partition("=")
        value = value.strip()
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[name.strip()] = value
    return values


def secret(name: str) -> str:
    """Same precedence as tbench: the shell wins over .env."""
    return os.environ.get(name) or read_env_file().get(name, "")


def redact(text: str) -> str:
    url = secret("US_EDU_MCP_URL")
    if url:
        text = text.replace(url, "<US_EDU_MCP_URL>")
        host = urlparse(url).netloc
        if host:
            text = text.replace(host, "<mcp-host>")
    token = secret("CLAUDE_CODE_OAUTH_TOKEN")
    if token:
        text = text.replace(token, "<token>")
    return text


def write_env(updates: dict[str, str]) -> None:
    """Set the named keys in .env, keeping every other line as it was."""
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.is_file() else []
    if not lines and (REPO / ".env.example").is_file():
        lines = (REPO / ".env.example").read_text(encoding="utf-8").splitlines()
    done: set[str] = set()
    for i, raw in enumerate(lines):
        name = raw.strip().removeprefix("export ").partition("=")[0].strip()
        if name in updates and not raw.strip().startswith("#"):
            lines[i] = f"{name}={updates[name]}"
            done.add(name)
    lines += [f"{k}={v}" for k, v in updates.items() if k not in done]
    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ----------------------------------------------------------------------- tools

def _find(exe: str) -> str | None:
    found = shutil.which(exe)
    if found:
        return found
    name = exe + (".exe" if IS_WINDOWS else "")
    for candidate in (Path.home() / ".local" / "bin" / name, Path.home() / ".cargo" / "bin" / name):
        if candidate.is_file():
            return str(candidate)
    return None


def find_uv() -> str | None:
    return _find("uv")


def find_harbor() -> str | None:
    return _find("harbor")


def quiet(cmd: list[str], timeout: int = 20, stdin: str | None = None) -> tuple[int, str]:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, input=stdin,
                             cwd=REPO, check=False, encoding="utf-8", errors="replace",
                             env=child_env())
        return out.returncode, (out.stdout + out.stderr).strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return -1, str(exc)


# The probe Harbor itself runs: can Docker's kernel switch a container from
# public network to an allowlist mid-trial? Needs CONFIG_NFT_FIB_INET.
_PROBE_IMAGE = "alpine:3.23.4@sha256:5b10f432ef3da1b8d4c7eb6c487f2f5a8f096bc91145e68878dd4a5019afde11"
_PROBE = "zcat /proc/config.gz 2>/dev/null | grep -qE '^CONFIG_NFT_FIB_INET=[ym]'"
_status_cache: dict[str, object] = {"at": 0.0, "value": None, "egress": None}


def docker_ok(cmd: list[str], timeout: int = 20) -> bool:
    """Run a docker check, retrying the transient Windows errors.

    Docker Desktop rewrites its CLI context file while it starts or
    reconnects; a docker command that reads it at that moment fails with
    "being used by another process". That is not a missing image or a
    stopped engine, so it must not show up as one.
    """
    for attempt in range(4):
        code, out = quiet(cmd, timeout=timeout)
        if code == 0:
            return True
        transient = ("used by another process" in out or "unable to resolve docker endpoint" in out
                     or "error during connect" in out)
        if not transient:
            return False
        time.sleep(2)
    return False


def status(force: bool = False) -> dict[str, object]:
    if not force and _status_cache["value"] and time.time() - float(_status_cache["at"]) < 15:
        return _status_cache["value"]  # type: ignore[return-value]
    docker = shutil.which("docker")
    engine = image_ok = False
    if docker:
        engine = docker_ok([docker, "info", "--format", "{{.ServerVersion}}"])
        if engine:
            image_ok = docker_ok([docker, "image", "inspect", IMAGE])
            if _status_cache["egress"] is None or force:
                _status_cache["egress"] = docker_ok([docker, "run", "--rm", _PROBE_IMAGE, "sh", "-c", _PROBE],
                                                    timeout=90)
    value = {
        "repo": str(REPO),
        "uv": bool(find_uv()),
        "harbor": bool(find_harbor()),
        "harbor_network": bool(_status_cache["egress"]),
        "docker": bool(docker),
        "docker_running": engine,
        "image": image_ok,
        "image_name": IMAGE,
        "env_file": ENV_FILE.is_file(),
        "secrets": {name: bool(secret(name)) for name in SECRETS},
        "install_uv": ('powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"'
                       if IS_WINDOWS else "curl -LsSf https://astral.sh/uv/install.sh | sh"),
        "install_harbor": "uv tool install harbor",
    }
    _status_cache.update(at=time.time(), value=value)
    return value


# ----------------------------------------------------------------------- tasks

def _toml_value(text: str, key: str) -> str:
    match = re.search(rf'^{key}\s*=\s*"?([^"\n]*)"?', text, re.M)
    return match.group(1).strip() if match else ""


def list_tasks() -> list[dict[str, object]]:
    tasks = []
    for d in sorted(p for p in TASKS_DIR.iterdir() if p.is_dir()):
        toml = (d / "task.toml").read_text(encoding="utf-8") if (d / "task.toml").is_file() else ""
        instruction = (d / "instruction.md").read_text(encoding="utf-8") if (d / "instruction.md").is_file() else ""
        first = instruction.splitlines()[0] if instruction else ""
        question = first.split("--", 1)[1].strip() if "--" in first else first
        number = re.match(r"^[a-z]+-(\d+)", d.name)
        tasks.append({
            "slug": d.name,
            "number": int(number.group(1)) if number else None,
            "subject": _toml_value(toml, "subject") or "Other",
            "rows": _toml_value(toml, "expected_rows"),
            "question": question,
        })
    return tasks


def task_count() -> int:
    return sum(1 for p in TASKS_DIR.iterdir() if p.is_dir())


# ------------------------------------------------------------- run resolution

def resolve_run(run_id: str) -> tuple[str, Path]:
    """('tbench', runs/<id>) or ('harbor', runs-harbor/<id minus prefix>)."""
    if not SAFE_NAME.match(run_id):
        raise ValueError(f"bad run id: {run_id!r}")
    if run_id.startswith(HARBOR_PREFIX):
        kind, base, name = "harbor", HARBOR_DIR, run_id[len(HARBOR_PREFIX):]
    else:
        kind, base, name = "tbench", RUNS_DIR, run_id
    if not name or not SAFE_NAME.match(name):
        raise ValueError(f"bad run id: {run_id!r}")
    path = (base / name).resolve()
    if path.parent != base.resolve() or not path.is_dir():
        raise FileNotFoundError(run_id)
    return kind, path


def _json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _ts(value: str | None) -> float | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp()
    except ValueError:
        return None


# ---------------------------------------------------------------- tbench runs

def read_ledger(run_dir: Path) -> list[dict[str, object]]:
    ledger = run_dir / "ledger.jsonl"
    if not ledger.is_file():
        return []
    rows = []
    for line in ledger.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError:
            pass  # a line being written right now
    return rows


def tbench_meta(run_dir: Path) -> dict[str, object]:
    meta = _json(run_dir / "run.json")
    tasks = meta.get("tasks") or []
    names = [p.strip() for t in tasks for p in str(t).split(",") if p.strip()]
    k = int(meta.get("k") or 0)
    n_tasks = len({Path(n).name for n in names}) if names and names != ["all"] else task_count()
    return {"model": meta.get("model"), "arm": meta.get("arm", "noskill"), "k": k or None,
            "n": meta.get("n"), "expected": n_tasks * k if k else None,
            "started_at": meta.get("started_at", run_dir.name[:15])}


_prompt_index: dict[str, str] = {}


def task_for_prompt(text: str) -> str:
    if not _prompt_index:
        for d in TASKS_DIR.iterdir():
            if (d / "instruction.md").is_file():
                _prompt_index[(d / "instruction.md").read_text(encoding="utf-8").strip()] = d.name
    return _prompt_index.get(text.strip(), "?")


def tbench_in_flight(run_dir: Path) -> list[dict[str, object]]:
    out = []
    tdir = run_dir / "trials"
    for d in sorted(tdir.iterdir()) if tdir.is_dir() else []:
        if (d / "trial.json").is_file() or not (d / "prompt.txt").is_file():
            continue
        out.append({"trial": d.name, "label": d.name, "stream": d / "stream.jsonl",
                    "started": (d / "prompt.txt").stat().st_mtime,
                    "task": task_for_prompt((d / "prompt.txt").read_text(encoding="utf-8", errors="replace"))})
    return out


def tbench_trial_files(run_dir: Path, trial: str) -> dict[str, object]:
    tdir = run_dir / "trials" / trial
    if not SAFE_NAME.match(trial) or not tdir.is_dir():
        raise FileNotFoundError(trial)
    return {"trial": _json(tdir / "trial.json"), "answer": tdir / "artifacts" / "answer.jsonl",
            "prompt": tdir / "prompt.txt", "stderr": tdir / "stderr.txt", "stream": tdir / "stream.jsonl"}


# ---------------------------------------------------------------- harbor runs

def _harbor_trial_dirs(job: Path) -> list[Path]:
    dirs = [d for d in job.iterdir() if d.is_dir() and (d / "config.json").is_file()]

    def started(d: Path) -> float:
        return _ts(_json(d / "result.json").get("started_at")) or d.stat().st_ctime
    return sorted(dirs, key=started)


def _stream_result(stream: Path) -> dict[str, object] | None:
    if not stream.is_file():
        return None
    result = None
    for line in stream.read_text(encoding="utf-8", errors="replace").splitlines():
        if '"type":"result"' in line.replace(" ", ""):
            try:
                result = json.loads(line)
            except json.JSONDecodeError:
                pass
    return result


def harbor_record(index: int, d: Path) -> dict[str, object] | None:
    """One finished Harbor trial in tbench's ledger shape; None while in flight."""
    res = _json(d / "result.json")
    if not res.get("finished_at"):
        return None
    cfg = _json(d / "config.json")
    task = Path(str((cfg.get("task") or {}).get("path", "?")).replace("\\", "/")).name
    grade = _json(d / "verifier" / "grade.json")
    exc = res.get("exception_info") or {}
    stream_end = _stream_result(d / "agent" / "claude-code.txt") or {}
    end_text = str(stream_end.get("result") or "")
    reward = ((res.get("verifier_result") or {}).get("rewards") or {}).get("reward")
    note = ""
    # Interrupted trials have no score, exactly as tbench rules it.
    if exc:
        kind = str(exc.get("exception_type", ""))
        stop = "timeout" if "Timeout" in kind else "harness_error"
        note = f"{kind}: {str(exc.get('exception_message', ''))[:300]}"
        reward = None
    elif RATE_LIMIT.search(end_text) and stream_end.get("is_error", True):
        stop, reward = "rate_limited", None
    elif stream_end.get("subtype") == "error_max_turns":
        stop, reward = "max_turns", None
    elif stream_end.get("is_error") and stream_end.get("subtype") not in (None, "success"):
        stop, reward = "api_error", None
    elif reward is None:
        stop, note = "harness_error", "the verifier recorded no reward"
    elif grade.get("status") == "no_answer_file":
        stop = "no_answer_file"
    else:
        stop = "answered"
    agent = res.get("agent_result") or {}
    ex = res.get("agent_execution") or {}
    seconds = (_ts(ex.get("finished_at")) or 0) - (_ts(ex.get("started_at")) or 0)
    return {
        "trial": f"{index:03d}", "id": d.name, "task": task,
        "arm": "noskill" if not (cfg.get("agent") or {}).get("skills") else "skill",
        "reward": None if reward is None else float(reward),
        "passed": bool(grade.get("passed")) and reward is not None,
        "measured": reward is not None, "stop": stop,
        "model": ((res.get("agent_info") or {}).get("model_info") or {}).get("name"),
        "turns": stream_end.get("num_turns") or 0,
        "cost_usd": round(float(agent.get("cost_usd") or stream_end.get("total_cost_usd") or 0), 6),
        "seconds": round(max(seconds, 0), 1), "note": note,
    }


def harbor_records(job: Path) -> list[dict[str, object]]:
    out = []
    for i, d in enumerate(_harbor_trial_dirs(job), 1):
        rec = harbor_record(i, d)
        if rec:
            out.append(rec)
    return out


def harbor_meta(job: Path) -> dict[str, object]:
    cfg = _json(job / "config.json")
    res = _json(job / "result.json")
    agents = cfg.get("agents") or [{}]
    model = str(agents[0].get("model_name") or "").removeprefix("anthropic/")
    ui = _json(job / "ui-run.json")   # what this UI asked for, when it started the job
    return {"model": model or ui.get("model"), "arm": ui.get("arm") or ("skill" if agents[0].get("skills") else "noskill"),
            "k": cfg.get("n_samples") or ui.get("k"), "n": cfg.get("n_concurrent_trials") or ui.get("n"),
            "expected": res.get("n_total_trials") or ui.get("expected"),
            "started_at": (res.get("started_at") or "")[:19] or job.name[:15],
            "finished": bool(res.get("finished_at"))}


def harbor_in_flight(job: Path) -> list[dict[str, object]]:
    out = []
    for i, d in enumerate(_harbor_trial_dirs(job), 1):
        res = _json(d / "result.json")
        if res.get("finished_at"):
            continue
        cfg = _json(d / "config.json")
        task = Path(str((cfg.get("task") or {}).get("path", "?")).replace("\\", "/")).name
        phase = "setting up container"
        if (res.get("agent_execution") or {}).get("started_at"):
            phase = "agent running"
        if (res.get("verifier") or {}).get("started_at"):
            phase = "grading"
        out.append({"trial": d.name, "label": f"{i:03d}", "task": task, "phase": phase,
                    "stream": d / "agent" / "claude-code.txt",
                    "started": _ts(res.get("started_at")) or d.stat().st_ctime})
    return out


def harbor_trial_files(job: Path, trial: str) -> dict[str, object]:
    d = job / trial
    if not SAFE_NAME.match(trial) or not d.is_dir():
        # also accept the 001-style label
        dirs = _harbor_trial_dirs(job)
        if trial.isdigit() and 0 < int(trial) <= len(dirs):
            d = dirs[int(trial) - 1]
        else:
            raise FileNotFoundError(trial)
    idx = _harbor_trial_dirs(job).index(d) + 1
    rec = harbor_record(idx, d) or {"trial": f"{idx:03d}", "stop": "running"}
    rec = {**rec, "why": WHY.get(str(rec.get("stop")), ""), "grade": _json(d / "verifier" / "grade.json")}
    task_dir = TASKS_DIR / str(rec.get("task", ""))
    return {"trial": rec, "answer": d / "artifacts" / "logs" / "artifacts" / "answer.jsonl",
            "prompt": task_dir / "instruction.md", "stderr": d / "trial.log",
            "stream": d / "agent" / "claude-code.txt"}


# ------------------------------------------------------------- shared readers

def load(run_id: str) -> tuple[str, Path, dict[str, object], list[dict[str, object]]]:
    kind, path = resolve_run(run_id)
    if kind == "tbench":
        return kind, path, tbench_meta(path), read_ledger(path)
    return kind, path, harbor_meta(path), harbor_records(path)


def _recently_active(streams: list[Path], window: int = 120) -> bool:
    now = time.time()
    return any(s.is_file() and now - s.stat().st_mtime < window for s in streams)


def summarize(run_id: str) -> dict[str, object]:
    kind, path, meta, records = load(run_id)
    measured = [r for r in records if r.get("reward") is not None]
    stops: dict[str, int] = {}
    for r in records:
        if r.get("reward") is None:
            stops[str(r.get("stop"))] = stops.get(str(r.get("stop")), 0) + 1
    in_flight = tbench_in_flight(path) if kind == "tbench" else harbor_in_flight(path)
    finished = (path / "report.md").is_file() if kind == "tbench" else bool(meta.get("finished"))
    running = any(run_id in j.run_dirs and j.state == "running" for j in JOBS.values()) or (
        not finished and (bool(in_flight) and (kind == "harbor" or _recently_active([t["stream"] for t in in_flight]))))
    return {
        "name": run_id, "dir": path.name, "runner": kind,
        "model": meta.get("model") or (records[0].get("model") if records else None),
        "arm": meta.get("arm"), "k": meta.get("k"), "n": meta.get("n"),
        "started_at": meta.get("started_at"), "expected": meta.get("expected"),
        "done": len(records), "measured": len(measured),
        "mean": (sum(float(r["reward"]) for r in measured) / len(measured)) if measured else None,
        "solved": sum(1 for r in measured if r.get("passed")),
        "unmeasured": stops,
        "cost": round(sum(float(r.get("cost_usd") or 0) for r in records), 2),
        "has_report": (path / "report.md").is_file(),
        "running": running,
    }


def list_runs() -> list[dict[str, object]]:
    ids = []
    for base, prefix in ((RUNS_DIR, ""), (HARBOR_DIR, HARBOR_PREFIX)):
        if base.is_dir():
            ids += [(p.name, prefix + p.name) for p in base.iterdir() if p.is_dir() and SAFE_NAME.match(p.name)]
    ids.sort(reverse=True)    # both are named <UTC date>-<time>-<model>-<arm>
    out = []
    for _, run_id in ids:
        try:
            out.append(summarize(run_id))
        except (FileNotFoundError, ValueError):
            pass
    return out


def failure_hint(trial: dict[str, object]) -> str:
    """A factual starting point for the 'what went wrong' line. Not a diagnosis."""
    stop = trial.get("stop")
    if trial.get("reward") is None:
        return f"not measured ({stop})"
    if stop == "no_answer_file":
        return "finished without writing an answer file"
    if stop == "refused":
        return "agent declined the task"
    g = trial.get("grade") or {}
    bits = []
    wrong = g.get("wrong") or {}
    if wrong:
        sample = list(wrong.items())[:2]
        ex = "; ".join(f"{y}: expected {', '.join(map(str, v.get('expected', [])))}"
                       f" got {', '.join(map(str, v.get('actual', [])))}" for y, v in sample)
        bits.append(f"{len(wrong)} wrong year(s) ({ex}{'; ...' if len(wrong) > 2 else ''})")
    if g.get("missing"):
        bits.append(f"missing {', '.join(g['missing'][:6])}{' ...' if len(g['missing']) > 6 else ''}")
    if g.get("unexpected"):
        bits.append(f"unexpected years {', '.join(list(g['unexpected'])[:6])}")
    if g.get("contract_clean") is False:
        bits.append("answer shape broke the file contract")
    if g.get("error"):
        bits.append(str(g["error"]))
    return "; ".join(bits) or "scored below 1.0"


def failure_detail(trial: dict[str, object]) -> dict[str, object]:
    """Everything the grader said about a trial, untruncated, for the expandable view."""
    g = trial.get("grade") or {}
    wrong = g.get("wrong") or {}
    return {
        "why": redact(str(trial.get("why") or trial.get("note") or "")),
        "wrong": [{"year": y, "expected": v.get("expected", []), "actual": v.get("actual", [])}
                  for y, v in sorted(wrong.items())] if isinstance(wrong, dict) else [],
        "missing": list(g.get("missing") or []),
        "unexpected": list(g.get("unexpected") or []),
        "contract_clean": g.get("contract_clean"),
        "error": redact(str(g["error"])) if g.get("error") else "",
    }


def trial_files(run_id: str, trial: str) -> dict[str, object]:
    kind, path = resolve_run(run_id)
    return tbench_trial_files(path, trial) if kind == "tbench" else harbor_trial_files(path, trial)


def read_notes(path: Path) -> dict[str, str]:
    return _json(path / "ui-notes.json")


def run_detail(run_id: str) -> dict[str, object]:
    kind, path, _, records = load(run_id)
    by_task: dict[str, list[dict[str, object]]] = {}
    for r in records:
        by_task.setdefault(str(r["task"]), []).append(r)
    notes = read_notes(path)
    tasks = []
    for task, rows in sorted(by_task.items()):
        good = [r for r in rows if r.get("reward") is not None]
        mean = sum(float(r["reward"]) for r in good) / len(good) if good else None
        trials = []
        for r in sorted(rows, key=lambda r: str(r["trial"])):
            ref = str(r.get("id") or r["trial"])
            needs = r.get("reward") is None or float(r["reward"]) < 1
            full = trial_files(run_id, ref)["trial"] if needs else r
            trials.append({
                "trial": r["trial"], "ref": ref, "reward": r.get("reward"), "passed": r.get("passed"),
                "stop": r.get("stop"), "turns": r.get("turns"), "seconds": r.get("seconds"),
                "cost": r.get("cost_usd"), "model": r.get("model"),
                "hint": failure_hint(full or r) if needs else "",
                "detail": failure_detail(full or r) if needs else None,
            })
        tasks.append({"task": task, "mean": mean, "measured": len(good),
                      "unmeasured": len(rows) - len(good), "trials": trials,
                      "note": notes.get(task, "")})
    report = (path / "report.md").read_text(encoding="utf-8", errors="replace") \
        if (path / "report.md").is_file() else ""
    return {"summary": summarize(run_id), "tasks": tasks, "report": report}


def _text(path: Path, limit: int = 200_000) -> str:
    return redact(path.read_text(encoding="utf-8", errors="replace")[-limit:]) if path.is_file() else ""


def trial_detail(run_id: str, trial: str) -> dict[str, object]:
    f = trial_files(run_id, trial)
    return {
        "trial": json.loads(redact(json.dumps(f["trial"]))),
        "answer": _text(f["answer"]),            # type: ignore[arg-type]
        "prompt": _text(f["prompt"]),            # type: ignore[arg-type]
        "stderr": _text(f["stderr"], 20_000),    # type: ignore[arg-type]
        "timeline": timeline(f["stream"]),       # type: ignore[arg-type]
    }


def live(run_id: str) -> dict[str, object]:
    """What a run is doing right now, read only from files on disk (no API calls)."""
    kind, path, _, records = load(run_id)
    now = time.time()
    in_flight = []
    for t in (tbench_in_flight(path) if kind == "tbench" else harbor_in_flight(path)):
        stream: Path = t["stream"]  # type: ignore[assignment]
        events = timeline(stream)
        in_flight.append({
            "trial": t["trial"], "label": t["label"], "task": t["task"], "phase": t.get("phase", ""),
            "elapsed": round(now - float(t["started"])),
            "idle": round(now - stream.stat().st_mtime) if stream.is_file() else None,
            "calls": sum(1 for e in events if e["kind"] == "call"),
            "errors": sum(1 for e in events if e["kind"] == "error"),
            "recent": events[-10:],
        })
    finished = [{"trial": r["trial"], "ref": str(r.get("id") or r["trial"]), "task": r["task"],
                 "reward": r.get("reward"), "stop": r.get("stop"), "seconds": r.get("seconds"),
                 "turns": r.get("turns")}
                for r in sorted(records, key=lambda r: str(r["trial"]))]
    return {"summary": summarize(run_id), "in_flight": in_flight, "finished": finished}


def _short(value: object, limit: int = 400) -> str:
    s = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    s = re.sub(r"\s+", " ", s)
    return redact(s[:limit] + ("..." if len(s) > limit else ""))


def timeline(stream: Path) -> list[dict[str, str]]:
    """Claude Code stream-json as the README's jq timeline: calls, results, prose, end."""
    if not stream.is_file():
        return []
    events = []
    for line in stream.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(ev, dict):
            continue
        kind = ev.get("type")
        content = (ev.get("message") or {}).get("content") or []
        if kind == "assistant" and isinstance(content, list):
            for c in content:
                if c.get("type") == "tool_use":
                    tool = re.sub(r"^mcp__[^_]+__", "", str(c.get("name")))
                    events.append({"kind": "call", "tool": tool, "text": _short(c.get("input"), 1500)})
                elif c.get("type") == "text" and c.get("text", "").strip():
                    events.append({"kind": "text", "text": redact(c["text"][:4000])})
        elif kind == "user" and isinstance(content, list):
            for c in content:
                if isinstance(c, dict) and c.get("type") == "tool_result":
                    events.append({"kind": "error" if c.get("is_error") else "result",
                                   "text": _short(c.get("content"), 600)})
        elif kind == "result":
            events.append({"kind": "end", "text": f"{ev.get('subtype')}  {ev.get('num_turns')} turns"
                                                  f"  ${float(ev.get('total_cost_usd') or 0):.2f}"})
    return events


def failures_markdown(run_ids: list[str]) -> str:
    """Part 1 deliverable: mean reward + one line per task below 1.0, per run."""
    out = ["# IPEDS tbench baseline - failure notes", ""]
    for run_id in run_ids:
        d = run_detail(run_id)
        s = d["summary"]
        mean = f"{s['mean']:.4f}" if s["mean"] is not None else "-"
        out += [f"## {s['model']} ({s['arm']}, {s['runner']})", "",
                f"- Run: `{s['dir']}` ({'runs-harbor/' if s['runner'] == 'harbor' else 'runs/'})",
                f"- Mean reward: **{mean}** over {s['measured']} measured trials "
                f"({s['done']} recorded, solved {s['solved']}/{s['measured']})",
                f"- Not measured: {sum(s['unmeasured'].values())}"
                + (f" ({', '.join(f'{k}: {v}' for k, v in s['unmeasured'].items())})" if s["unmeasured"] else ""),
                "", "| Task | Mean | Scores | What went wrong |", "|---|---|---|---|"]
        for t in d["tasks"]:
            if t["mean"] is not None and t["mean"] >= 1 and not t["unmeasured"]:
                continue
            scores = " ".join("-" if x["reward"] is None else f"{x['reward']:.2f}" for x in t["trials"])
            note = t["note"] or "; ".join(sorted({x["hint"] for x in t["trials"] if x["hint"]}))
            mean_t = "-" if t["mean"] is None else f"{t['mean']:.3f}"
            out.append(f"| {t['task']} | {mean_t} | {scores} | {note.replace('|', '/')} |")
        out.append("")
    return "\n".join(out)


# ------------------------------------------------------------------------ jobs

class Job:
    def __init__(self, kind: str, label: str, steps: list[dict[str, object]], parallel: bool):
        self.id = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]
        self.kind, self.label, self.steps, self.parallel = kind, label, steps, parallel
        self.state = "queued"
        self.created = time.time()
        self.finished: float | None = None
        self.run_dirs: list[str] = []
        self.procs: list[subprocess.Popen[str]] = []
        self.cancelled = False
        self.lock = threading.Lock()
        JOBS_DIR.mkdir(exist_ok=True)
        self.log_path = JOBS_DIR / f"{self.id}.log"
        self.log_path.write_text("", encoding="utf-8")

    def log(self, text: str) -> None:
        with self.lock, self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(redact(text))

    def public(self) -> dict[str, object]:
        return {"id": self.id, "kind": self.kind, "label": self.label, "state": self.state,
                "created": self.created, "finished": self.finished, "run_dirs": self.run_dirs,
                "steps": [{k: v for k, v in s.items() if k not in ("argv", "env")} for s in self.steps]}


JOBS: dict[str, Job] = {}


def child_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    env.update(PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
               COLUMNS="140", NO_COLOR="1")
    env.update(extra or {})
    return env


_BOX = re.compile(r"[─-╿▀-▟]")


def run_step(job: Job, step: dict[str, object]) -> int:
    argv = [str(a) for a in step["argv"]]  # type: ignore[union-attr]
    before = {p.name for p in RUNS_DIR.iterdir()} if RUNS_DIR.is_dir() else set()
    step["state"] = "running"
    shown = [Path(argv[0]).stem, *argv[1:]]
    job.log(f"\n$ {' '.join(shown)}\n")
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if IS_WINDOWS else 0
    try:
        proc = subprocess.Popen(argv, cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace",
                                env=child_env(step.get("env")),  # type: ignore[arg-type]
                                creationflags=flags, start_new_session=not IS_WINDOWS)
    except OSError as exc:
        job.log(f"failed to start: {exc}\n")
        step["state"] = "failed"
        return -1
    job.procs.append(proc)
    model = step.get("model")

    def watch_runs() -> None:  # attach the tbench run folder this step created
        while proc.poll() is None and model:
            if RUNS_DIR.is_dir():
                for p in RUNS_DIR.iterdir():
                    if p.name not in before and f"-{model}-" in p.name and p.name not in job.run_dirs:
                        job.run_dirs.append(p.name)
                        step["run_dir"] = p.name
                        return
            time.sleep(1)

    if step.get("run_dir"):
        job.run_dirs.append(str(step["run_dir"]))   # Harbor: named up front
    elif model:
        threading.Thread(target=watch_runs, daemon=True).start()
    assert proc.stdout is not None
    for line in proc.stdout:
        line = _BOX.sub("", line)
        if line.strip():
            job.log(line)
    code = proc.wait()
    step["state"] = "cancelled" if job.cancelled else ("done" if code == 0 else "failed")
    step["exit"] = code
    job.log(f"[exit {code}]\n")
    return code


def execute(job: Job) -> None:
    job.state = "running"
    if job.parallel and len(job.steps) > 1:
        threads = [threading.Thread(target=run_step, args=(job, s)) for s in job.steps]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    else:
        for s in job.steps:
            if job.cancelled:
                s["state"] = "cancelled"
                continue
            run_step(job, s)
    states = {s.get("state") for s in job.steps}
    job.state = "cancelled" if job.cancelled else ("failed" if "failed" in states else "done")
    job.finished = time.time()
    status(force=True)


def start_job(job: Job) -> Job:
    JOBS[job.id] = job
    threading.Thread(target=execute, args=(job,), daemon=True).start()
    return job


def _stop_containers(job: Job) -> None:
    """Trial containers are owned by the Docker daemon, not by the killed process."""
    docker = shutil.which("docker")
    if not docker:
        return
    others = [j for j in JOBS.values() if j is not job and j.state == "running" and j.kind == "run"]
    ids: list[str] = []
    if any(s.get("runner") == "tbench" for s in job.steps):
        if others and any(s.get("runner") == "tbench" for j in others for s in j.steps):
            job.log("\nanother tbench job is running, so tbench trial containers were left alone\n")
        else:
            ids += quiet([docker, "ps", "-q", "--filter", f"ancestor={IMAGE}"])[1].split()
    # Harbor names each trial's compose project "<trial folder>__env" (lowercased),
    # and its verifier's after the same folder.
    trial_names = set()
    for s in job.steps:
        if s.get("runner") == "harbor" and s.get("run_dir"):
            job_dir = HARBOR_DIR / str(s["run_dir"])[len(HARBOR_PREFIX):]
            if job_dir.is_dir():
                trial_names |= {d.name.lower() for d in job_dir.iterdir() if d.is_dir()}
    if trial_names:
        code, out = quiet([docker, "ps", "--format", '{{.ID}} {{.Label "com.docker.compose.project"}}'])
        for line in out.splitlines():
            cid, _, project = line.partition(" ")
            if any(project.startswith(t) for t in trial_names):
                ids.append(cid)
    if ids:
        job.log(f"\nstopping {len(ids)} trial container(s)\n")
        quiet([docker, "stop", "-t", "5", *ids], timeout=180)


def cancel_job(job: Job) -> None:
    job.cancelled = True
    for proc in job.procs:
        if proc.poll() is None:
            if IS_WINDOWS:
                quiet(["taskkill", "/PID", str(proc.pid), "/T", "/F"])
            else:
                import signal
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                except OSError:
                    pass
    if job.kind == "run":
        _stop_containers(job)
    job.log("[cancelled]\n")


def uv_argv(*args: str) -> list[str]:
    uv = find_uv()
    if not uv:
        raise RuntimeError("uv is not installed (see the setup panel)")
    return [uv, "run", "--project", HARNESS, "tbench", *args]


def harbor_mcp_config() -> tuple[Path, str]:
    """The one data server, as a Claude-style MCP file. Gitignored: it holds the URL."""
    url = secret("US_EDU_MCP_URL").strip()
    SECRETS_DIR.mkdir(exist_ok=True)
    path = SECRETS_DIR / "harbor-mcp.json"
    path.write_text(json.dumps({"mcpServers": {"us-edu-mcp": {"type": "http", "url": url}}}, indent=2),
                    encoding="utf-8")
    return path, urlparse(url).hostname or ""


def harbor_step(model: str, task_args: list[str], opts: dict[str, object]) -> dict[str, object]:
    harbor = find_harbor()
    if not harbor:
        raise RuntimeError("Harbor is not installed (see the setup panel)")
    mcp, host = harbor_mcp_config()
    arm = Path(str(opts["skill"])).name if opts["skill"] else "noskill"
    name = f"{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{model}-{arm}"
    while (HARBOR_DIR / name).exists():
        time.sleep(1)
        name = f"{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{model}-{arm}"
    argv = [harbor, "run", "-p", "ipeds-tbench/tasks", "-a", "claude-code", "-m", f"anthropic/{model}",
            "-k", str(opts["k"]), "-n", str(opts["n"]), "-o", "runs-harbor", "--job-name", name,
            "--env-file", ".env", "--mcp-config", str(mcp.relative_to(REPO)),
            # Explicit hosts replace Harbor's automatic inference host, so name both.
            "--allow-agent-host", "api.anthropic.com", "--allow-agent-host", host,
            "--ak", f"version={CLAUDE_CODE_VERSION}", "--ak", f"disallowed_tools={DENIED_TOOLS}",
            "--ak", "disable_web_search=true",
            "--ae", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1",
            *[x for alias in ("ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL",
                              "ANTHROPIC_DEFAULT_HAIKU_MODEL", "CLAUDE_CODE_SUBAGENT_MODEL")
              for x in ("--ae", f"{alias}={model}")],
            "--agent-timeout-multiplier", f"{int(opts['timeout']) / 1800:g}",
            # Claude Code is downloaded into every trial container (~200 MB);
            # a slow evening can outlast the default setup limit. Setup time is
            # not agent time, so this does not change what is measured.
            "--agent-setup-timeout-multiplier", "2",
            "-y", "-q"]
    if opts["skill"]:
        argv += ["--skill", str(opts["skill"])]
    if task_args != ["all"]:
        for t in task_args:
            argv += ["-i", t]
    n_tasks = task_count() if task_args == ["all"] else len(task_args)
    HARBOR_DIR.mkdir(exist_ok=True)
    return {"runner": "harbor", "model": model, "argv": argv, "state": "queued",
            "env": {"CLAUDE_FORCE_OAUTH": "1"},   # use the subscription token from .env
            "trials": n_tasks * int(opts["k"]), "run_dir": HARBOR_PREFIX + name,
            "ui_meta": {"model": model, "arm": arm, "k": opts["k"], "n": opts["n"],
                        "expected": n_tasks * int(opts["k"])}}


def make_run_job(body: dict[str, object]) -> Job:
    models = [str(m).strip() for m in body.get("models") or [] if str(m).strip()]
    runners = [r for r in (body.get("runners") or ["tbench"]) if r in ("tbench", "harbor")]
    if not models:
        raise ValueError("pick at least one model")
    if not runners:
        raise ValueError("pick at least one runner")
    for m in models:
        if not MODEL_ID.match(m) or re.search(r"-\d{8}$", m):
            raise ValueError(f"bad model id {m!r} (no date suffix, e.g. claude-sonnet-5-5)")
    known = {t["slug"] for t in list_tasks()}
    tasks = body.get("tasks")
    if tasks == "all" or not tasks:
        task_args = ["all"]
    else:
        task_args = [str(t) for t in tasks]  # type: ignore[union-attr]
        bad = [t for t in task_args if t not in known]
        if bad:
            raise ValueError(f"unknown task(s): {', '.join(bad)}")
    k, n, timeout = int(body.get("k") or 3), int(body.get("n") or 1), int(body.get("timeout") or 1800)
    if not (1 <= k <= 20 and 1 <= n <= 16 and 60 <= timeout <= 7200):
        raise ValueError("k must be 1-20, n 1-16, timeout 60-7200 s")
    skill = str(body.get("skill") or "").strip()
    if skill:
        sp = (REPO / skill).resolve() if not Path(skill).is_absolute() else Path(skill)
        if not sp.is_dir():
            raise ValueError(f"skill folder not found: {skill}")
        skill = str(sp)
    s = status(force=True)
    missing = [name for name, ok in s["secrets"].items() if not ok]  # type: ignore[union-attr]
    if missing:
        raise ValueError(f"not set: {', '.join(missing)} (fill them in the setup panel)")
    if not s["docker_running"]:
        raise ValueError("Docker is not running")
    if "tbench" in runners and not s["image"]:
        raise ValueError(f"image {IMAGE} is missing - build it from the setup panel")
    if "harbor" in runners and not s["harbor"]:
        raise ValueError("Harbor is not installed - see the setup panel")
    if "harbor" in runners and not s["harbor_network"]:
        raise ValueError("Docker's kernel lacks CONFIG_NFT_FIB_INET, so Harbor cannot apply the tasks' "
                         "network allowlist here (run `wsl --update`, then restart Docker Desktop)")
    busy = {(str(st.get("runner")), str(st.get("model"))) for j in JOBS.values()
            if j.state in ("running", "queued") for st in j.steps}
    clash = busy & {(r, m) for r in runners for m in models}
    if clash:
        raise ValueError("already running: " + ", ".join(f"{m} on {r}" for r, m in clash))
    opts = {"k": k, "n": n, "timeout": timeout, "skill": skill}
    n_tasks = task_count() if task_args == ["all"] else len(task_args)
    steps = []
    for m in models:
        for r in runners:
            if r == "tbench":
                argv = uv_argv("run", "--model", m, "--k", str(k), "--n", str(n),
                               "--timeout", str(timeout), *(["--skill", skill] if skill else []),
                               "--tasks", *task_args)
                steps.append({"runner": "tbench", "model": m, "argv": argv, "state": "queued",
                              "trials": n_tasks * k})
            else:
                steps.append(harbor_step(m, task_args, opts))
    label = (f"{' + '.join(models)} on {' + '.join(runners)} | {n_tasks} task(s) x k={k} | n={n}"
             + (f" | skill {Path(skill).name}" if skill else ""))
    return Job("run", label, steps, bool(body.get("parallel")))


def start_run_job(job: Job) -> Job:
    # Harbor creates its job folder late (after building the image). Record
    # what was asked for now, so Results/Live show the run from the start.
    for s in job.steps:
        if s.get("runner") == "harbor":
            d = HARBOR_DIR / str(s["run_dir"])[len(HARBOR_PREFIX):]
            d.mkdir(parents=True, exist_ok=True)
            (d / "ui-run.json").write_text(json.dumps(s["ui_meta"], indent=2), encoding="utf-8")
    return start_job(job)


_COMPARE = ("import json,sys; from tbench.report import compare; "
            "c,t=json.load(sys.stdin); print(compare(c,t))")


def run_compare(control: str, treatment: str) -> str:
    """tbench's own paired compare, fed records from either runner."""
    c, t = load(control)[3], load(treatment)[3]
    if not c or not t:
        return "one of the runs has no finished trials yet"
    uv = find_uv()
    if not uv:
        raise RuntimeError("uv is not installed")
    code, out = quiet([uv, "run", "--project", HARNESS, "python", "-c", _COMPARE],
                      timeout=300, stdin=json.dumps([c, t]))
    return redact(out)


# ------------------------------------------------------------------------ http

class Handler(BaseHTTPRequestHandler):
    server_version = "tbench-ui"

    def log_message(self, fmt: str, *args: object) -> None:  # keep the console quiet
        pass

    def send(self, payload: object, code: int = 200, ctype: str = "application/json") -> None:
        body = payload if isinstance(payload, bytes) else (
            payload.encode("utf-8") if isinstance(payload, str) else json.dumps(payload).encode("utf-8"))
        self.send_response(code)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if "json" in ctype or "text" in ctype else ""))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def body(self) -> dict[str, object]:
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}") if n else {}

    def guard(self) -> bool:
        # Only this page may drive the server: blocks other sites in the same
        # browser from POSTing to localhost.
        origin = self.headers.get("Origin")
        host = self.headers.get("Host", "")
        if origin and urlparse(origin).netloc != host:
            self.send({"error": "cross-origin request refused"}, 403)
            return False
        return True

    def do_GET(self) -> None:  # noqa: C901
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        parts = [p for p in url.path.split("/") if p]
        try:
            if not parts or parts == ["index.html"]:
                return self.send((UI_DIR / "index.html").read_bytes(), ctype="text/html")
            if parts == ["api", "status"]:
                return self.send(status(force="refresh" in q))
            if parts == ["api", "models"]:
                return self.send(MODELS)
            if parts == ["api", "tasks"]:
                return self.send(list_tasks())
            if parts == ["api", "runs"]:
                return self.send(list_runs())
            if parts[:2] == ["api", "runs"] and len(parts) == 3:
                return self.send(run_detail(parts[2]))
            if parts[:2] == ["api", "runs"] and len(parts) == 4 and parts[3] == "live":
                return self.send(live(parts[2]))
            if parts[:2] == ["api", "runs"] and len(parts) == 5 and parts[3] == "trials":
                return self.send(trial_detail(parts[2], parts[4]))
            if parts == ["api", "jobs"]:
                return self.send(sorted((j.public() for j in JOBS.values()),
                                        key=lambda j: j["created"], reverse=True))
            if parts[:2] == ["api", "jobs"] and len(parts) == 4 and parts[3] == "log":
                job = JOBS[parts[2]]
                data = job.log_path.read_bytes()
                start = int(q.get("offset", 0))
                return self.send({"offset": len(data), "text": data[start:].decode("utf-8", "replace"),
                                  "job": job.public()})
            if parts == ["api", "compare"]:
                return self.send({"text": run_compare(q["control"], q["treatment"])})
            if parts == ["api", "export"]:
                names = [n for n in q.get("runs", "").split(",") if n]
                return self.send(failures_markdown(names), ctype="text/markdown")
            return self.send({"error": "not found"}, 404)
        except (KeyError, FileNotFoundError) as exc:
            return self.send({"error": f"not found: {exc}"}, 404)
        except (ValueError, RuntimeError) as exc:
            return self.send({"error": str(exc)}, 400)

    def do_POST(self) -> None:  # noqa: C901
        if not self.guard():
            return
        parts = [p for p in urlparse(self.path).path.split("/") if p]
        try:
            body = self.body()
            if parts == ["api", "jobs"]:
                return self.send(start_run_job(make_run_job(body)).public())
            if parts == ["api", "build-image"]:
                docker = shutil.which("docker")
                if not docker:
                    raise ValueError("docker is not installed")
                job = Job("build", f"docker build {IMAGE}",
                          [{"argv": [docker, "build", "-t", IMAGE, f"{HARNESS}/image"], "state": "queued"}], False)
                return self.send(start_job(job).public())
            if parts == ["api", "report"]:
                kind, run = resolve_run(str(body["run"]))
                if kind != "tbench":
                    raise ValueError("report.md is a tbench file; Harbor runs keep result.json")
                job = Job("report", f"tbench report {run.name}",
                          [{"argv": uv_argv("report", str(run)), "state": "queued"}], False)
                return self.send(start_job(job).public())
            if parts[:2] == ["api", "jobs"] and len(parts) == 4 and parts[3] == "cancel":
                job = JOBS[parts[2]]
                threading.Thread(target=cancel_job, args=(job,), daemon=True).start()
                return self.send({"ok": True})
            if parts[:2] == ["api", "runs"] and len(parts) == 4 and parts[3] == "notes":
                _, run = resolve_run(parts[2])
                notes = read_notes(run)
                task, text = str(body["task"]), str(body.get("note", "")).strip()
                if text:
                    notes[task] = text
                else:
                    notes.pop(task, None)
                (run / "ui-notes.json").write_text(json.dumps(notes, indent=2, sort_keys=True), encoding="utf-8")
                return self.send({"ok": True})
            if parts == ["api", "env"]:
                updates = {k: str(v).strip() for k, v in body.items() if k in SECRETS and str(v).strip()}
                if not updates:
                    raise ValueError("nothing to save")
                if any("\n" in v for v in updates.values()):
                    raise ValueError("values must be one line")
                write_env(updates)
                shadowed = [k for k in updates if k in os.environ]
                return self.send({"ok": True, "status": status(force=True),
                                  "warning": (f"{', '.join(shadowed)} is also exported in the shell that "
                                              "started this server; the shell value wins") if shadowed else ""})
            return self.send({"error": "not found"}, 404)
        except (KeyError, FileNotFoundError) as exc:
            return self.send({"error": f"not found: {exc}"}, 404)
        except (ValueError, RuntimeError, json.JSONDecodeError) as exc:
            return self.send({"error": str(exc)}, 400)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    httpd = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"IPEDS pipeline UI on http://127.0.0.1:{args.port}   (Ctrl+C to stop)")
    print(f"repo: {REPO}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    running = [j for j in JOBS.values() if j.state == "running"]
    if running:
        print(f"note: {len(running)} job(s) were still running; their processes keep going "
              "in the background and keep writing their run folders.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
