"""A problem directory: meta.json + gen.py + validator.py + brute.py,
optionally explain.py and shrink.py.

Contract for the three required scripts (they are ordinary programs, so a later
milestone can let a model write them in any language):

  gen.py --shape S --seed N --n-cap C   prints one input on stdout
                                        may print "SIZE <label>" on stderr
  validator.py                          reads one input on stdin, exit 0 = valid,
                                        exit != 0 = invalid (reason on stderr)
  brute.py                              reads one input on stdin, prints the answer
  explain.py                            reads JSON on stdin, prints prose on stdout
  shrink.py                             reads {"input": text} on stdin, prints a
                                        JSON array of candidate inputs
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from . import shrink as generic_shrink
from .runner import run_command


class ProblemError(Exception):
    pass


def _tidy(text):
    """One input, without the trailing blank lines a generator may print.

    A generator that prints the value and then a newline has printed one line of content.
    A validator that counts lines must not be handed the difference: the shape of the
    input is what the generator wrote, not how it ended.
    """
    lines = [line.rstrip() for line in str(text).replace("\r\n", "\n").split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines) + "\n"


class Problem:
    def __init__(self, directory, workdir):
        self.dir = Path(directory).resolve()
        self.workdir = Path(workdir)
        meta_path = self.dir / "meta.json"
        if not meta_path.is_file():
            raise ProblemError("%s is not a problem directory (no meta.json)" % self.dir)
        try:
            self.meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise ProblemError("meta.json in %s is not valid JSON: %s" % (self.dir, exc))
        for required in ("gen", "validator", "brute"):
            if not (self.dir / (required + ".py")).is_file():
                raise ProblemError("%s is missing %s.py" % (self.dir, required))
        self.limits = self.meta.get("limits", {})
        self.time_limit_ms = int(self.meta.get("time_limit_ms", 2000))
        self.oracle_time_limit_ms = int(self.meta.get("oracle_time_limit_ms", 8000))
        self.answer = self.meta.get("answer", {"check": "tokens"})
        self.format = self.meta.get("format", {})
        self.multi_test = bool(self.meta.get("multi_test", False))

    # ---- description -----------------------------------------------------
    @property
    def name(self):
        return self.meta.get("name", self.dir.name)

    def n_cap(self):
        declared = int(self.limits.get("n", {}).get("max", 200))
        oracle = int(self.meta.get("oracle_max_n", 200))
        return max(1, min(declared, oracle))

    def limits_text(self):
        parts = []
        for key in ("t", "n", "m", "k", "a_i"):
            if key in self.limits:
                lo = self.limits[key].get("min")
                hi = self.limits[key].get("max")
                parts.append("%s <= %s <= %s" % (lo, key, hi))
        return ", ".join(parts)

    # ---- running the problem's own scripts -------------------------------
    def _run_script(self, name, stdin_text, timeout_ms, args=None, output_limit=1 << 16):
        script = self.dir / (name + ".py")
        cmd = [sys.executable, "-X", "utf8", str(script)] + list(args or [])
        return run_command(cmd, stdin_text, timeout_ms, self.workdir / ("script-" + name),
                           output_limit=output_limit)

    def generate_with_source(self, shape, seed, gen_override=None, n_cap=None):
        """(text, label, source). The harness builds the structural shapes from the
        declared layout; gen.py supplies the random ones and anything the harness
        cannot express. Nothing here invents an input the validator refuses."""
        if gen_override is None:
            from . import shapes as shapes_module
            try:
                text, label = shapes_module.build(self, shape, seed, n_cap=n_cap)
                return text, label, "harness"
            except shapes_module.CannotBuild:
                pass
            except Exception:                      # noqa: BLE001 - fall back, never crash
                pass
        text, label = self._generate_with_gen(shape, seed, gen_override, n_cap)
        return _tidy(text), label, "gen.py"

    def generate(self, shape, seed, gen_override=None, n_cap=None):
        text, label, _source = self.generate_with_source(shape, seed, gen_override, n_cap)
        return text, label

    def _generate_with_gen(self, shape, seed, gen_override=None, n_cap=None):
        script = Path(gen_override).resolve() if gen_override else self.dir / "gen.py"
        if not script.is_file():
            raise ProblemError("generator not found: %s" % script)
        cap = self.n_cap() if n_cap is None else int(n_cap)
        args = ["--shape", shape, "--seed", str(seed), "--n-cap", str(cap)]
        cmd = [sys.executable, "-X", "utf8", str(script)] + args
        res = run_command(cmd, "", 20000, self.workdir / "gen", output_limit=16 << 20)
        if res.status != "ok":
            raise ProblemError("generator %s failed on shape %s seed %d: %s %s"
                               % (script.name, shape, seed, res.status,
                                  res.stderr.strip()[:400]))
        label = ""
        for line in res.stderr.splitlines():
            if line.startswith("SIZE "):
                label = line[5:].strip()
        return res.stdout, label

    def validate(self, text):
        res = self._run_script("validator", text, 5000)
        if res.status == "timeout":
            return False, "validator timed out"
        if res.status != "ok":
            lines = (res.stderr or res.stdout).strip().splitlines()
            return False, lines[-1] if lines else "validator rejected the input"
        return True, ""

    # The oracle is the reference, not the candidate: it is allowed the room a large answer
    # needs. row_sums at its declared maximum prints 200000 numbers, and a 1 MiB cap made the
    # oracle itself fail there, which loses the declared-bound input rather than judging it.
    ORACLE_OUTPUT_LIMIT = 16 << 20

    def oracle(self, text):
        return self._run_script("brute", text, self.oracle_time_limit_ms,
                                output_limit=self.ORACLE_OUTPUT_LIMIT)

    def explain(self, payload):
        if not (self.dir / "explain.py").is_file():
            return ""
        res = self._run_script("explain", json.dumps(payload), 20000)
        return res.stdout.strip() if res.status == "ok" else ""

    def size_label(self, text):
        toks = text.split()
        ct = self.format.get("count_token")
        if ct is None or ct >= len(toks):
            return "tokens=%d" % len(toks)
        key = "t" if self.multi_test else "n"
        return "%s=%s" % (key, toks[ct])

    def shrink_candidates(self, text):
        if (self.dir / "shrink.py").is_file():
            # a shrinker for a large input emits large candidates, so the 64 KiB
            # default of a problem script is not enough here
            res = self._run_script("shrink", json.dumps({"input": text}), 20000,
                                   output_limit=1 << 20)
            if res.status == "ok":
                try:
                    data = json.loads(res.stdout)
                except ValueError:
                    data = []
                if isinstance(data, list):
                    for cand in data:
                        if isinstance(cand, str) and cand.strip():
                            yield cand
                    return
        for cand in generic_shrink.candidates(
                text,
                count_token=int(self.format.get("count_token", 0)),
                list_start=self.format.get("list_start"),
                scalar_tokens=self.format.get("scalar_tokens", [])):
            yield cand
