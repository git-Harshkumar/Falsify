"""A spec folder: the problem as a human has it, before any assets exist.

    specs/pair_sum/
        statement.md        the problem statement, pasted or typed
        samples/            official samples: 01.in with 01.out, 02.in with 02.out, ...
        samples.json        alternative to samples/: [{"input": "...", "output": "..."}]

Nothing in a spec folder is ever executed. It is data for the model, and the
samples are the yardstick the generated assets are checked against.
"""

from __future__ import annotations

import json
from pathlib import Path


class SpecError(Exception):
    pass


class Spec:
    def __init__(self, directory, statement, samples):
        self.dir = Path(directory).resolve()
        self.name = self.dir.name
        self.statement = statement
        self.samples = samples          # list of {"input": str, "output": str, "where": str}

    def __len__(self):
        return len(self.samples)


def _clean_input(text):
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if text and not text.endswith("\n"):
        text += "\n"
    return text


def _clean_output(text):
    return text.replace("\r\n", "\n").replace("\r", "\n").strip("\n")


def _from_json(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise SpecError("%s is not valid JSON: %s" % (path, exc))
    if isinstance(data, dict):
        data = data.get("samples")
    if not isinstance(data, list):
        raise SpecError('%s must be a list of {"input": ..., "output": ...} objects '
                        '(or an object with a "samples" list)' % path)
    samples = []
    for index, item in enumerate(data, 1):
        if not isinstance(item, dict):
            raise SpecError("%s sample %d is not an object" % (path, index))
        for key in ("input", "output"):
            if key not in item:
                raise SpecError('%s sample %d has no "%s" string' % (path, index, key))
            if not isinstance(item[key], str):
                raise SpecError('%s sample %d: "%s" must be a string' % (path, index, key))
        samples.append({"input": _clean_input(item["input"]),
                        "output": _clean_output(item["output"]),
                        "where": "%s #%d" % (path.name, index)})
    return samples


def _from_dir(path):
    ins = sorted(p for p in path.iterdir() if p.suffix.lower() == ".in")
    if not ins:
        raise SpecError("%s has no .in files" % path)
    samples = []
    for in_path in ins:
        out_path = in_path.with_suffix(".out")
        if not out_path.is_file():
            raise SpecError("%s has no matching %s" % (in_path, out_path.name))
        samples.append({"input": _clean_input(in_path.read_text(encoding="utf-8")),
                        "output": _clean_output(out_path.read_text(encoding="utf-8")),
                        "where": "%s/%s" % (path.name, in_path.name)})
    return samples


def load(directory):
    """Read a spec folder. Raises SpecError with a message worth reading."""
    directory = Path(directory).expanduser()
    if not directory.is_dir():
        raise SpecError("no such spec folder: %s" % directory)

    statement_path = directory / "statement.md"
    if not statement_path.is_file():
        raise SpecError("%s has no statement.md" % directory)
    statement = statement_path.read_text(encoding="utf-8")
    if not statement.strip():
        raise SpecError("%s is empty" % statement_path)

    json_path = directory / "samples.json"
    dir_path = directory / "samples"
    if json_path.is_file():
        samples = _from_json(json_path)
        where = str(json_path)
    elif dir_path.is_dir():
        samples = _from_dir(dir_path)
        where = str(dir_path)
    else:
        raise SpecError("%s has no samples: add samples.json or a samples/ folder with "
                        ".in and .out files. Without official samples the generated "
                        "assets cannot be checked, and an unchecked suite is worse than "
                        "no suite." % directory)

    if not samples:
        raise SpecError("%s (%s) holds no samples" % (directory, where))
    return Spec(directory, statement, samples)
