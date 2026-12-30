"""Minimal .env loader, standard library only.

A file named .env next to judge.py is read before anything else runs, so a key
can live in a file instead of in the terminal (where PowerShell keeps it in its
history file) or in the environment of every shell.

Rules, deliberately simple:
  KEY=value            sets KEY unless it is already in the environment
  KEY="quoted value"   quotes are stripped
  # comment            ignored
  blank lines          ignored
Nothing is exported back to the parent shell, and a real environment variable
always wins over the file.
"""

from __future__ import annotations

import os
from pathlib import Path

ENV_FILENAME = ".env"


def find_env_file(start=None):
    """The .env next to judge.py, which is the project root."""
    here = Path(start) if start else Path(__file__).resolve().parent.parent
    path = here / ENV_FILENAME
    return path if path.is_file() else None


def load_env(start=None, override=False):
    """Read the .env file, if there is one. Returns the keys it set."""
    path = find_env_file(start)
    if path is None:
        return []
    set_keys = []
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if not key:
            continue
        if key in os.environ and not override:
            continue
        os.environ[key] = value
        set_keys.append(key)
    return set_keys
