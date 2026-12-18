"""Repository-local environment defaults, read from a gitignored `.env`.

The harness needs two values it must never store: an OAuth token and the
data server URL. Both were documented as `export` lines, which means they
are re-typed every new shell and are one paste away from a scrollback.

This is a dozen lines of parsing rather than a dependency, because the
package declares none and a secret reader is a poor place to start.
"""

from __future__ import annotations

import os
from pathlib import Path

QUOTES = "\"'"


def load(path: Path) -> list[str]:
    """Set every variable named in `path` that is not already set.

    A value already in the environment always wins. An explicit `export` in
    the shell, or a value injected by CI, must not be silently replaced by a
    stale file on disk - the file is a default, not an override.

    Returns the names it set, so a caller can report where a value came from
    without ever reading the value itself.
    """
    if not path.is_file():
        return []

    applied: list[str] = []
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        name, separator, value = line.removeprefix("export ").lstrip().partition("=")
        name = name.strip()
        if not separator or not name:
            # Loud, with a line number. A typo that silently sets nothing is
            # exactly the failure this file exists to remove.
            raise ValueError(f"{path}:{number}: expected NAME=value, not {raw!r}")
        value = value.strip()
        if len(value) > 1 and value[0] == value[-1] and value[0] in QUOTES:
            value = value[1:-1]
        if name not in os.environ:
            os.environ[name] = value
            applied.append(name)
    return applied
