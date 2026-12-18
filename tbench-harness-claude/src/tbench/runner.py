"""Start one container, hand it one task, wait. The only module that shells out.

It makes no judgement about what came back: whether the trial counts, and what
it scored, are decided from the files it leaves behind.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from dataclasses import replace
from pathlib import Path

from tbench.capture import capture
from tbench.server import identify
from tbench.types import Run, Settings, Stop, Task

# The agent reaches the database and nothing else.
#
# --allowed-tools alone does not do this: under bypassPermissions it is not
# enforced, and the first sweep recorded 32 Bash calls against an allowlist
# that never named Bash. Denial is what holds, so the egress tools are named
# explicitly. Without it the agent can curl the published answer, whose exact
# URL every oracle records.
TOOLS = "mcp__{server}__*,Write,Read"
DENIED = "Bash,WebFetch,WebSearch,NotebookEdit"

SCRIPT = """set -u
timeout --signal=TERM --kill-after=30 {timeout} \\
  claude --print --verbose --output-format stream-json \\
    --model {model} --strict-mcp-config --mcp-config /logs/mcp.json \\
    --allowed-tools '{tools}' --disallowed-tools '{denied}' \\
    --permission-mode bypassPermissions --no-session-persistence \\
    --exclude-dynamic-system-prompt-sections \\
    < /logs/prompt.txt > /logs/stream.jsonl 2> /logs/stderr.txt
echo $? > /logs/exit
sha256sum {answer} 2>/dev/null | cut -d' ' -f1 > /logs/answer.sha
"""


def _stage(task: Task, settings: Settings, logs: Path) -> None:
    (logs / "artifacts").mkdir(parents=True, exist_ok=True)
    (logs / "prompt.txt").write_text(task.prompt, encoding="utf-8")
    (logs / "mcp.json").write_text(json.dumps(
        {"mcpServers": {settings.mcp_server: {"type": "http",
                                              "url": settings.mcp_url}}}, indent=2))
    if settings.skill_dir:
        shutil.copytree(settings.skill_dir, logs / "skills", dirs_exist_ok=True)


def _command(task: Task, settings: Settings, logs: Path, token: str) -> list[str]:
    # Four aliases, not one. Setting only --model leaves a subagent or a
    # fast-path call free to answer on a different model, and the result row
    # would still name the model we asked for.
    aliases = ("ANTHROPIC_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL",
               "ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_HAIKU_MODEL",
               "CLAUDE_CODE_SUBAGENT_MODEL")
    env = {name: settings.model for name in aliases}
    env["CLAUDE_CODE_OAUTH_TOKEN"] = token
    if settings.skill_dir:
        env["CLAUDE_CONFIG_DIR"] = "/logs"
    command = ["docker", "run", "--rm", "-v", f"{logs}:/logs"]
    for name, value in env.items():
        command += ["-e", f"{name}={value}"]
    return command + ["--entrypoint", "sh", settings.image, "-c", SCRIPT.format(
        timeout=settings.timeout_seconds, model=settings.model,
        tools=TOOLS.format(server=settings.mcp_server), denied=DENIED,
        answer=task.answer_path)]


def run_trial(task: Task, settings: Settings, logs: Path, token: str) -> Run:
    """One trial, preceded by asking the data server to identify itself.

    A dead server does not look dead from inside a trial: the agent's tool
    calls fail, it finishes anyway, and the result reads as a model that could
    not answer. That is the substitution this harness exists to prevent, so
    the check happens before the container starts - and since the answer also
    says which server it is, it is kept on the trial rather than discarded.
    """
    server = identify(settings.mcp_url) if settings.mcp_url else ""
    if server is None:
        return Run(Stop.HARNESS_ERROR, None, None, None, 0, 0.0, 0.0,
                   note="the data server did not identify itself before the trial")
    _stage(task, settings, logs)
    started = time.monotonic()
    try:
        subprocess.run(_command(task, settings, logs, token), check=False,  # noqa: S603
                       capture_output=True, text=True,
                       timeout=settings.timeout_seconds + 120)
    except (OSError, subprocess.SubprocessError) as exc:
        return Run(Stop.HARNESS_ERROR, None, None, None, 0, 0.0,
                   time.monotonic() - started, note=f"{type(exc).__name__}: {exc}",
                   server=server)
    return replace(capture(logs, task.answer_path, time.monotonic() - started),
                   server=server)
