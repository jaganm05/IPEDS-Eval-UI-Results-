"""Read what the container left behind. No Docker, no network, no judgement.

Split from the runner because reading a finished trial directory is a
different job from starting one - and because this half can be tested against
a directory of files, with no container anywhere near the test.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from tbench.types import Run


def text(logs: Path, name: str, default: str = "") -> str:
    path = logs / name
    return path.read_text(errors="replace").strip() if path.is_file() else default


def answer_bytes(logs: Path, answer_path: str) -> tuple[bytes | None, str | None, str]:
    """The answer, its digest, and a note if the bytes changed in transit.

    The harness this replaces transformed answers on the way out: a redaction
    pass rewrote the character "1" in 8,743 places, corrupting both the answer
    and the oracle it was compared against, and the run scored zero. So the
    digest is taken inside the container and checked against what we read
    outside, and nothing in between is allowed to touch the bytes.
    """
    # The instruction is the only place the filename is decided; the container
    # made that path real, so read back exactly it rather than a second copy
    # of the name that can disagree with what the agent was told to write.
    path = logs / answer_path.removeprefix("/logs/")
    if not path.is_file():
        return None, None, ""
    answer = path.read_bytes()
    outside = hashlib.sha256(answer).hexdigest()
    inside = text(logs, "answer.sha")
    drift = "" if inside in ("", outside) else (
        f"answer bytes changed leaving the container: {inside} -> {outside}")
    return answer, outside, drift


def model_turns_cost(stream: str) -> tuple[str | None, int, float]:
    """What served the request, and what the whole trial cost.

    A trial can contain more than one result record: every subagent the model
    spawns closes with its own. Reading only the last one attributes the work
    of a fanned-out trajectory to its final branch - in the first sweep that
    reported 3 turns where 22 ran. Turns and cost are summed across all of
    them; the model is taken from the first, which is the top-level session.
    """
    served, turns, cost = None, 0, 0.0
    for line in stream.splitlines():
        if '"type":"result"' not in line.replace(" ", ""):
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        turns += int(record.get("num_turns") or 0)
        cost += float(record.get("total_cost_usd") or 0.0)
        if served is None:
            # The key is the id that served the turn. canonicalModel is Claude
            # Code's family name for it, and can lag behind a newer model.
            served = next(iter(record.get("modelUsage") or {}), None)
    return served, turns, cost


def capture(logs: Path, answer_path: str, seconds: float, note: str = "") -> Run:
    """Turn a finished trial directory into the facts of what happened."""
    from tbench.verdict import classify

    stream = text(logs, "stream.jsonl")
    exit_code = int(text(logs, "exit", "1") or 1)
    answer, digest, drift = answer_bytes(logs, answer_path)
    served, turns, cost = model_turns_cost(stream)
    return Run(classify(stream, exit_code, answer is not None), served, answer,
               digest, turns, cost, seconds, note or drift)
