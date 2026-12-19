"""Local web UI for the IPEDS benchmark (tbench runner).

    python pipeline-ui/server.py            # then open http://127.0.0.1:8765

Standard library only. It never reimplements a harness:

- tbench runs are the real `uv run --project tbench-harness-claude tbench run ...`
  command, started from the repo root exactly as README.md says. Output: runs/.

A trial the harness interrupted (timeout, rate limit, error) has reward None,
never zero, exactly as tbench rules it.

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
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

UI_DIR = Path(__file__).resolve().parent
REPO = UI_DIR.parent
TASKS_DIR = REPO / "ipeds-tbench" / "tasks"
RUNS_DIR = REPO / "runs"
ENV_FILE = REPO / ".env"
JOBS_DIR = UI_DIR / "jobs"
IMAGE = "tbench-claude:2.1.237"
HARNESS = "tbench-harness-claude"
SECRETS = ("CLAUDE_CODE_OAUTH_TOKEN", "US_EDU_MCP_URL")
IS_WINDOWS = os.name == "nt"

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


def quiet(cmd: list[str], timeout: int = 20, stdin: str | None = None) -> tuple[int, str]:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, input=stdin,
                             cwd=REPO, check=False, encoding="utf-8", errors="replace",
                             env=child_env())
        return out.returncode, (out.stdout + out.stderr).strip()
    except (OSError, subprocess.SubprocessError) as exc:
        return -1, str(exc)


_status_cache: dict[str, object] = {"at": 0.0, "value": None}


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
    value = {
        "repo": str(REPO),
        "uv": bool(find_uv()),
        "docker": bool(docker),
        "docker_running": engine,
        "image": image_ok,
        "image_name": IMAGE,
        "env_file": ENV_FILE.is_file(),
        "secrets": {name: bool(secret(name)) for name in SECRETS},
        "install_uv": ('powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"'
                       if IS_WINDOWS else "curl -LsSf https://astral.sh/uv/install.sh | sh"),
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
    """('tbench', runs/<id>)."""
    if not SAFE_NAME.match(run_id):
        raise ValueError(f"bad run id: {run_id!r}")
    path = (RUNS_DIR / run_id).resolve()
    if path.parent != RUNS_DIR.resolve() or not path.is_dir():
        raise FileNotFoundError(run_id)
    return "tbench", path


def _json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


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


# ------------------------------------------------------------- shared readers

_usage_cache: dict[str, tuple[tuple[float, int], dict[str, object]]] = {}


def stream_usage(stream: Path) -> dict[str, object]:
    """Tokens and cost for one trial, from Claude Code's stream-json transcript.

    Claude Code writes one "result" line per agent turn; total_cost_usd and modelUsage
    in each are running totals for the whole session, so the last one is the trial total.
    (Adding them up, as tbench's cost_usd does, double-counts multi-turn trials.)
    """
    if not stream.is_file():
        return {}
    st = stream.stat()
    key, sig = str(stream), (st.st_mtime, st.st_size)
    hit = _usage_cache.get(key)
    if hit and hit[0] == sig:
        return hit[1]
    end = _stream_result(stream) or {}
    mu = end.get("modelUsage") or {}
    if mu:
        tin = sum(int(v.get("inputTokens") or 0) for v in mu.values())
        tout = sum(int(v.get("outputTokens") or 0) for v in mu.values())
        cread = sum(int(v.get("cacheReadInputTokens") or 0) for v in mu.values())
        cwrite = sum(int(v.get("cacheCreationInputTokens") or 0) for v in mu.values())
    else:
        u = end.get("usage") or {}
        tin, tout = int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0)
        cread, cwrite = int(u.get("cache_read_input_tokens") or 0), int(u.get("cache_creation_input_tokens") or 0)
    out: dict[str, object] = {}
    if end:
        out = {"input": tin, "output": tout, "cache_read": cread, "cache_write": cwrite,
               "total": tin + tout + cread + cwrite,
               "cost": round(float(end.get("total_cost_usd") or 0), 6)}
    _usage_cache[key] = (sig, out)
    return out


_diag_cache: dict[str, tuple[tuple[float, int], dict[str, object]]] = {}


def _ctx(u: dict[str, object]) -> int:
    return int(u.get("input_tokens") or 0) + int(u.get("cache_read_input_tokens") or 0) + int(u.get("cache_creation_input_tokens") or 0)


def token_diagnosis(stream: Path) -> dict[str, object]:
    """Where a trial's tokens went, read from its stream-json transcript (no API calls).

    Billed input on every API call is the whole context so far, so tokens grow with
    context size x number of calls. The usual leaks: big tool results kept in context,
    the same call repeated, errors retried, and helper subagents doing duplicate work.
    """
    if not stream.is_file():
        return {}
    st = stream.stat()
    key, sig = str(stream), (st.st_mtime, st.st_size)
    hit = _diag_cache.get(key)
    if hit and hit[0] == sig:
        return hit[1]
    msgs: dict[str, dict[str, object]] = {}          # API call id -> usage + agent
    agents: dict[str, str] = {"main": "main agent"}  # parent tool_use_id -> label
    calls: dict[str, dict[str, object]] = {}         # tool_use_id -> call
    results: list[dict[str, object]] = []
    sub_reported: dict[str, int] = {}
    for line in stream.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        typ = d.get("type")
        agent = d.get("parent_tool_use_id") or "main"
        if typ == "system" and d.get("subtype") == "task_started":
            agents[str(d.get("tool_use_id"))] = f"subagent: {str(d.get('description') or d.get('subagent_type') or '')[:70]}"
        elif typ == "system" and d.get("subtype") == "task_notification":
            sub_reported[str(d.get("tool_use_id"))] = int((d.get("usage") or {}).get("total_tokens") or 0)
        elif typ == "assistant":
            m = d.get("message") or {}
            u = m.get("usage") or {}
            prev = msgs.get(str(m.get("id")))
            out = max(int(u.get("output_tokens") or 0), int((prev or {}).get("output") or 0))
            msgs[str(m.get("id"))] = {"agent": agent, "ctx": _ctx(u), "output": out,
                                      "cache_read": int(u.get("cache_read_input_tokens") or 0)}
            for c in m.get("content") or []:
                if c.get("type") == "tool_use":
                    calls[str(c.get("id"))] = {"name": str(c.get("name")), "agent": agent,
                                               "sig": str(c.get("name")) + json.dumps(c.get("input"), sort_keys=True)[:2000],
                                               "input": json.dumps(c.get("input"))[:240]}
        elif typ == "user":
            content = (d.get("message") or {}).get("content")
            for c in content if isinstance(content, list) else []:
                if c.get("type") != "tool_result":
                    continue
                body = c.get("content")
                text = body if isinstance(body, str) else json.dumps(body)
                results.append({"id": str(c.get("tool_use_id")), "chars": len(text),
                                "error": bool(c.get("is_error")), "preview": text[:160]})
    # per agent
    by_agent: dict[str, dict[str, int]] = {}
    for m in msgs.values():
        a = by_agent.setdefault(str(m["agent"]), {"calls": 0, "tokens": 0, "output": 0, "peak_ctx": 0})
        a["calls"] += 1
        a["tokens"] += int(m["ctx"]) + int(m["output"])
        a["output"] += int(m["output"])
        a["peak_ctx"] = max(a["peak_ctx"], int(m["ctx"]))
    for tid, n in sub_reported.items():              # subagents whose calls weren't streamed
        by_agent.setdefault(tid, {"calls": 0, "tokens": 0, "output": 0, "peak_ctx": n})
    tools: dict[str, dict[str, int]] = {}
    for r in results:
        c = calls.get(str(r["id"]), {"name": "?"})
        t = tools.setdefault(str(c["name"]), {"calls": 0, "errors": 0, "result_tokens": 0})
        t["calls"] += 1
        t["errors"] += int(bool(r["error"]))
        t["result_tokens"] += int(r["chars"]) // 4
    sigs: dict[str, int] = {}
    for c in calls.values():
        sigs[str(c["sig"])] = sigs.get(str(c["sig"]), 0) + 1
    repeats = sorted(((n, k) for k, n in sigs.items() if n > 1), reverse=True)
    biggest = sorted(results, key=lambda r: -int(r["chars"]))[:8]
    main_ctx = [int(m["ctx"]) for m in msgs.values() if m["agent"] == "main"]
    end = _stream_result(stream) or {}
    mu = end.get("modelUsage") or {}
    billed = sum(int(v.get(k) or 0) for v in mu.values()
                 for k in ("inputTokens", "outputTokens", "cacheReadInputTokens", "cacheCreationInputTokens"))
    seen = sum(a["tokens"] for a in by_agent.values())
    cache_read = sum(int(v.get("cacheReadInputTokens") or 0) for v in mu.values())
    cache_in = cache_read + sum(int(v.get("inputTokens") or 0) + int(v.get("cacheCreationInputTokens") or 0) for v in mu.values())
    n_err = sum(1 for r in results if r["error"])
    out = {
        "billed_tokens": billed, "api_calls": len(msgs), "tool_calls": len(results), "tool_errors": n_err,
        "cache_hit": round(cache_read / cache_in, 3) if cache_in else None,
        "agents": sorted(({"agent": agents.get(k, "subagent " + k[-6:]), **v} for k, v in by_agent.items()),
                         key=lambda a: -a["tokens"]),
        "unattributed": max(billed - seen, 0),
        "context_curve": main_ctx,
        "tools": sorted(({"tool": k.replace("mcp__us-edu-mcp__", "mcp:"), **v} for k, v in tools.items()),
                        key=lambda t: -t["calls"]),
        "repeats": [{"count": n, "call": redact(k[:200])} for n, k in repeats[:8]],
        "biggest_results": [{"tool": str(calls.get(str(r["id"]), {}).get("name", "?")).replace("mcp__us-edu-mcp__", "mcp:"),
                             "tokens": int(r["chars"]) // 4, "error": r["error"],
                             "preview": redact(str(r["preview"]))} for r in biggest],
    }
    flags = []
    subs = [a for a in out["agents"] if a["agent"] != "main agent"]  # type: ignore[union-attr]
    sub_tok = sum(a["tokens"] for a in subs) + int(out["unattributed"])  # type: ignore[arg-type]
    if billed and sub_tok / billed > 0.4:
        flags.append(f"{len(subs)} helper subagent(s) used {sub_tok / billed:.0%} of tokens")
    if main_ctx and max(main_ctx) > 100_000:
        flags.append(f"context peaked at {max(main_ctx):,} tokens")
    if len(results) and n_err / len(results) > 0.2:
        flags.append(f"{n_err} of {len(results)} tool calls errored (retries re-send the whole context)")
    if repeats and repeats[0][0] >= 3:
        flags.append(f"the same tool call repeated {repeats[0][0]}x")
    if biggest and int(biggest[0]["chars"]) // 4 > 10_000:
        flags.append(f"one tool result was ~{int(biggest[0]['chars']) // 4:,} tokens and stayed in context")
    if len(msgs) > 60:
        flags.append(f"{len(msgs)} API calls (each re-reads the context)")
    out["flags"] = flags
    _diag_cache[key] = (sig, out)
    return out


def record_stream(kind: str, path: Path, r: dict[str, object]) -> Path:
    return path / "trials" / str(r["trial"]) / "stream.jsonl"


def with_usage(kind: str, path: Path, records: list[dict[str, object]]) -> list[dict[str, object]]:
    """Adds tokens and a corrected cost to each record. Keeps the runner's own cost as cost_recorded."""
    out = []
    for r in records:
        u = stream_usage(record_stream(kind, path, r))
        r = {**r, "tokens": u or None, "cost_recorded": r.get("cost_usd"),
             "flags": (token_diagnosis(record_stream(kind, path, r)) or {}).get("flags", [])}
        if u:
            r["cost_usd"] = u["cost"]
        out.append(r)
    return out


def load(run_id: str) -> tuple[str, Path, dict[str, object], list[dict[str, object]]]:
    kind, path = resolve_run(run_id)
    return kind, path, tbench_meta(path), with_usage(kind, path, read_ledger(path))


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
    in_flight = tbench_in_flight(path)
    finished = (path / "report.md").is_file()
    running = any(run_id in j.run_dirs and j.state == "running" for j in JOBS.values()) or (
        not finished and bool(in_flight) and _recently_active([t["stream"] for t in in_flight]))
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
        "cost_recorded": round(sum(float(r.get("cost_recorded") or 0) for r in records), 2),
        "seconds": round(sum(float(r.get("seconds") or 0) for r in records), 1),
        "tokens": _sum_tokens(records),
        "has_report": (path / "report.md").is_file(),
        "running": running,
    }


def _sum_tokens(records: list[dict[str, object]]) -> dict[str, int]:
    tot = {"input": 0, "output": 0, "cache_read": 0, "cache_write": 0, "total": 0}
    for r in records:
        for k in tot:
            tot[k] += int((r.get("tokens") or {}).get(k) or 0)
    return tot


def list_runs() -> list[dict[str, object]]:
    ids = sorted((p.name for p in RUNS_DIR.iterdir() if p.is_dir() and SAFE_NAME.match(p.name)),
                 reverse=True) if RUNS_DIR.is_dir() else []    # named <UTC date>-<time>-<model>-<arm>
    out = []
    for run_id in ids:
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
    return tbench_trial_files(path, trial)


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
                "cost": r.get("cost_usd"), "model": r.get("model"), "tokens": r.get("tokens"), "flags": r.get("flags") or [],
                "hint": failure_hint(full or r) if needs else "",
                "detail": failure_detail(full or r) if needs else None,
            })
        tasks.append({"task": task, "mean": mean, "measured": len(good),
                      "unmeasured": len(rows) - len(good), "trials": trials,
                      "seconds": round(sum(float(r.get("seconds") or 0) for r in rows), 1),
                      "tokens": _sum_tokens(rows),
                      "cost": round(sum(float(r.get("cost_usd") or 0) for r in rows), 4),
                      "note": notes.get(task, "")})
    totals = sorted(int((x.get("tokens") or {}).get("total") or 0) for t in tasks for x in t["trials"] if x.get("tokens"))
    median = totals[len(totals) // 2] if totals else 0
    for t in tasks:
        for x in t["trials"]:
            tok = int((x.get("tokens") or {}).get("total") or 0)
            x["outlier"] = bool(median and tok > 2 * median)
    report = (path / "report.md").read_text(encoding="utf-8", errors="replace") \
        if (path / "report.md").is_file() else ""
    return {"summary": summarize(run_id), "tasks": tasks, "report": report, "median_tokens": median}


def _text(path: Path, limit: int = 200_000) -> str:
    return redact(path.read_text(encoding="utf-8", errors="replace")[-limit:]) if path.is_file() else ""


def trial_detail(run_id: str, trial: str) -> dict[str, object]:
    f = trial_files(run_id, trial)
    u = stream_usage(f["stream"])               # type: ignore[arg-type]
    t = {**f["trial"], "tokens": u or None, "cost_recorded": f["trial"].get("cost_usd")}  # type: ignore[dict-item]
    if u:
        t["cost_usd"] = u["cost"]
    return {
        "trial": json.loads(redact(json.dumps(t))),
        "answer": _text(f["answer"]),            # type: ignore[arg-type]
        "prompt": _text(f["prompt"]),            # type: ignore[arg-type]
        "stderr": _text(f["stderr"], 20_000),    # type: ignore[arg-type]
        "timeline": timeline(f["stream"]),       # type: ignore[arg-type]
        "diagnosis": token_diagnosis(f["stream"]),  # type: ignore[arg-type]
    }


def live(run_id: str) -> dict[str, object]:
    """What a run is doing right now, read only from files on disk (no API calls)."""
    kind, path, _, records = load(run_id)
    now = time.time()
    in_flight = []
    for t in tbench_in_flight(path):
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


def _dur(seconds: object) -> str:
    s = int(float(seconds or 0))
    return f"{s // 3600}h {s % 3600 // 60}m" if s >= 3600 else f"{s // 60}m {s % 60}s"


def failures_markdown(run_ids: list[str]) -> str:
    """Part 1 deliverable: mean reward + one line per task below 1.0, per run."""
    out = ["# IPEDS tbench baseline - failure notes", ""]
    for run_id in run_ids:
        d = run_detail(run_id)
        s = d["summary"]
        mean = f"{s['mean']:.4f}" if s["mean"] is not None else "-"
        out += [f"## {s['model']} ({s['arm']})", "",
                f"- Run: `runs/{s['dir']}`",
                f"- Mean reward: **{mean}** over {s['measured']} measured trials "
                f"({s['done']} recorded, solved {s['solved']}/{s['measured']})",
                f"- Not measured: {sum(s['unmeasured'].values())}"
                + (f" ({', '.join(f'{k}: {v}' for k, v in s['unmeasured'].items())})" if s["unmeasured"] else ""),
                f"- Agent time: {_dur(s['seconds'])} total; tokens: {s['tokens']['total']:,} "
                f"({s['tokens']['input']:,} input, {s['tokens']['output']:,} output, "
                f"{s['tokens']['cache_read']:,} cache read, {s['tokens']['cache_write']:,} cache write); cost ${s['cost']:.2f}",
                "", "| Task | Mean | Scores | Time | Tokens | What went wrong |", "|---|---|---|---|---|---|"]
        for t in d["tasks"]:
            if t["mean"] is not None and t["mean"] >= 1 and not t["unmeasured"]:
                continue
            scores = " ".join("-" if x["reward"] is None else f"{x['reward']:.2f}" for x in t["trials"])
            note = t["note"] or "; ".join(sorted({x["hint"] for x in t["trials"] if x["hint"]}))
            mean_t = "-" if t["mean"] is None else f"{t['mean']:.3f}"
            out.append(f"| {t['task']} | {mean_t} | {scores} | {_dur(t['seconds'])} | {t['tokens']['total']:,} | {note.replace('|', '/')} |")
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

    if model:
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


def make_run_job(body: dict[str, object]) -> Job:
    models = [str(m).strip() for m in body.get("models") or [] if str(m).strip()]
    if not models:
        raise ValueError("pick at least one model")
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
    if not s["image"]:
        raise ValueError(f"image {IMAGE} is missing - build it from the setup panel")
    busy = {str(st.get("model")) for j in JOBS.values() if j.state in ("running", "queued") for st in j.steps}
    clash = busy & set(models)
    if clash:
        raise ValueError("already running: " + ", ".join(sorted(clash)))
    n_tasks = task_count() if task_args == ["all"] else len(task_args)
    steps = []
    for m in models:
        argv = uv_argv("run", "--model", m, "--k", str(k), "--n", str(n),
                       "--timeout", str(timeout), *(["--skill", skill] if skill else []),
                       "--tasks", *task_args)
        steps.append({"runner": "tbench", "model": m, "argv": argv, "state": "queued", "trials": n_tasks * k})
    label = (f"{' + '.join(models)} | {n_tasks} task(s) x k={k} | n={n}"
             + (f" | skill {Path(skill).name}" if skill else ""))
    return Job("run", label, steps, bool(body.get("parallel")))


def start_run_job(job: Job) -> Job:
    return start_job(job)


_COMPARE = ("import json,sys; from tbench.report import compare; "
            "c,t=json.load(sys.stdin); print(compare(c,t))")


def run_compare(control: str, treatment: str) -> str:
    """tbench's own paired compare."""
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
                _, run = resolve_run(str(body["run"]))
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
