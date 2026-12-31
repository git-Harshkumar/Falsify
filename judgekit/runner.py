"""Run one program on one input, with the limits a laptop CLI can really enforce.

What this DOES do:
  * a wall-clock time limit per run, and it kills the whole process group
  * an output cap: a program that floods stdout is killed, not buffered
  * a private working directory per run, so a solution cannot scribble on yours
  * a stripped environment (no API keys, no PATH surprises)
  * on Linux/macOS only: an address-space cap via resource.setrlimit

What this does NOT do:
  * no container, no seccomp, no namespace
  * no network isolation - a solution CAN open a socket
  * no filesystem jail - a solution can read and write anywhere you can
  * no defence against code written to escape on purpose

So: this runs YOUR OWN solutions and your friends' solutions. It is not a place
to paste code from strangers on the internet.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from . import submission

IS_WINDOWS = os.name == "nt"
DEFAULT_OUTPUT_LIMIT = 1 << 20  # 1 MiB of stdout: far more than any answer needs


@dataclass
class RunResult:
    status: str            # "ok" | "timeout" | "runtime_error" | "output_limit"
    stdout: str = ""
    stderr: str = ""
    exit_code: object = None
    elapsed_ms: int = 0
    detail: str = ""

    @property
    def ok(self):
        return self.status == "ok"


def _kill(proc):
    try:
        if IS_WINDOWS:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           capture_output=True)
        else:
            os.killpg(os.getpgid(proc.pid), 9)
    except Exception:
        pass
    try:
        proc.kill()
    except Exception:
        pass
    try:
        proc.wait(timeout=5)
    except Exception:
        pass


def _cleanup(wrap, run_cmd):
    """Let the sandbox tear down after a kill (a container outlives its client)."""
    hook = getattr(wrap, "cleanup", None)
    if hook is None:
        return
    try:
        hook(run_cmd)
    except Exception:                                  # noqa: BLE001 - teardown only
        pass


def _read_capped(path, limit):
    try:
        with open(path, "rb") as fh:
            data = fh.read(limit)
    except OSError:
        return ""
    return data.decode("utf-8", "replace")


def _mem_limiter(mem_mb):
    """Return a preexec_fn that caps address space, or None where unsupported."""
    if IS_WINDOWS or not mem_mb:
        return None
    try:
        import resource
    except ImportError:
        return None

    def _apply():
        try:
            nbytes = int(mem_mb) * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (nbytes, nbytes))
            resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        except Exception:
            pass

    return _apply


def run_command(cmd, input_text, timeout_ms, workdir, output_limit=DEFAULT_OUTPUT_LIMIT,
                mem_mb=1024, wrap=None):
    """Run cmd on input_text. Never raises for the program's own behaviour.

    `wrap` is a sandbox hook: wrap(argv) -> argv that runs inside the jail (see
    judgekit/sandbox.py). Without it this is exactly v1.2's behaviour.
    """
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    stdin_path = workdir / "stdin.txt"
    stdout_path = workdir / "stdout.txt"
    stderr_path = workdir / "stderr.txt"
    stdin_path.write_text(input_text, encoding="utf-8")

    env = {
        "PATH": os.environ.get("PATH", ""),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONHASHSEED": "0",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    if IS_WINDOWS:
        for key in ("SYSTEMROOT", "SYSTEMDRIVE", "TEMP", "TMP", "PATHEXT", "USERPROFILE",
                    "COMSPEC", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE"):
            if key in os.environ:
                env[key] = os.environ[key]
    else:
        env["HOME"] = str(workdir)

    popen_kwargs = {}
    if IS_WINDOWS:
        popen_kwargs["creationflags"] = 0x00000200  # CREATE_NEW_PROCESS_GROUP
    else:
        popen_kwargs["start_new_session"] = True
        limiter = _mem_limiter(mem_mb)
        if limiter is not None:
            popen_kwargs["preexec_fn"] = limiter

    run_cmd = list(cmd)
    if wrap is not None:
        run_cmd = wrap(run_cmd)

    started = time.monotonic()
    try:
        with open(stdin_path, "rb") as fin, open(stdout_path, "wb") as fout, \
                open(stderr_path, "wb") as ferr:
            proc = subprocess.Popen(run_cmd, stdin=fin, stdout=fout, stderr=ferr,
                                    env=env, cwd=str(workdir), **popen_kwargs)
            deadline = started + (timeout_ms / 1000.0)
            status = "ok"
            while True:
                if proc.poll() is not None:
                    break
                if time.monotonic() > deadline:
                    status = "timeout"
                    _kill(proc)
                    _cleanup(wrap, run_cmd)
                    break
                try:
                    if stdout_path.stat().st_size > output_limit:
                        status = "output_limit"
                        _kill(proc)
                        _cleanup(wrap, run_cmd)
                        break
                except OSError:
                    pass
                time.sleep(0.005)
    except FileNotFoundError as exc:
        return RunResult("runtime_error",
                         detail="it never started: %r could not be run (%s)"
                                % (run_cmd[0], exc.strerror or exc))
    except OSError as exc:
        # Windows 193/216: the file is there but it is not a program Windows can load,
        # which is what a zero-byte or half-written binary looks like. Saying so is the
        # difference between "it would not start" and knowing the build is at fault.
        hint = ""
        if getattr(exc, "winerror", None) in (193, 216):
            hint = (" - the file is there but Windows will not load it as a program "
                    "(error %d), which a zero-byte or partly written binary also causes"
                    % exc.winerror)
        return RunResult("runtime_error",
                         detail="it never started: %r could not be run (%s)%s"
                                % (run_cmd[0], exc.strerror or exc, hint))

    elapsed = int((time.monotonic() - started) * 1000)
    out = _read_capped(stdout_path, output_limit)
    err = _read_capped(stderr_path, 4096)

    if status == "timeout":
        return RunResult("timeout", out, err, proc.returncode, elapsed,
                         "killed after %d ms" % elapsed)
    if status == "output_limit":
        return RunResult("output_limit", out, err, proc.returncode, elapsed,
                         "killed after writing more than %d bytes" % output_limit)
    if proc.returncode != 0:
        return RunResult("runtime_error", out, err, proc.returncode, elapsed,
                         "exit code %s" % proc.returncode)
    return RunResult("ok", out, err, proc.returncode, elapsed)


def _program_ready(exe):
    """A built program is a file with something in it. Empty is not a build."""
    try:
        return exe.is_file() and exe.stat().st_size > 0
    except OSError:
        return False


def _jail_tool(wrap, name):
    """Whether the jail itself provides a tool, so this host need not.

    A container brings its own python3 and g++, and the command it is given is
    resolved inside it. So a host without a C++ compiler can still compile in a
    container - which is the point of the docker backend - and asking the host
    first would refuse a run the jail could do.
    """
    return name in getattr(wrap, "tools", ())


def build_program(source, cache_dir, problem=None, wrap=None):
    """Turn a solution file into a command line. Returns (cmd, kind, note, wrapper).

    A file that is already a program is used as it is. A file in the shape an
    online judge hands you - a class with a method and no main - gets a generated
    wrapper first, and `wrapper` describes it so the report can say so out loud.

    `wrap` sandboxes the compile as well as the run, so a submitted .cpp is never
    handed to a compiler on the host when a jail is available.
    """
    original = Path(source).resolve()
    suffix = original.suffix.lower()
    if suffix not in (".py", ".cpp", ".cc", ".cxx"):
        return None, suffix, ("unsupported solution type %r - this runs .py and .cpp. The "
                              "submission adapter covers those two shapes; a .java file needs "
                              "its own wrapper and this build does not have one." % suffix), None

    plan = submission.analyse(original, problem)
    target = Path(plan.wrapper_path) if plan.wrapped else original

    if suffix == ".py":
        return [sys.executable, "-X", "utf8", str(target)], "python", "", plan

    compiler = shutil.which("g++") or shutil.which("clang++")
    if not compiler:
        if _jail_tool(wrap, "g++"):
            compiler = "g++"          # the jail has one; wrap() names it there
        else:
            return None, "c++", ("no C++ compiler on PATH. Install MinGW-w64 (or use a "
                                 ".py solution), then run this again."), plan
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()[:16]
    exe = cache_dir / (target.stem + "-" + digest + (".exe" if IS_WINDOWS else ""))
    if exe.is_file() and not _program_ready(exe):
        # A cached build with nothing in it is not a build. Trusting it is how a
        # zero-byte .exe reaches the launcher.
        try:
            exe.unlink()
        except OSError:
            pass
    if not exe.is_file():
        cmd = [compiler, "-O2", "-std=c++17", "-pipe", "-o", str(exe), str(target)]
        if wrap is not None:
            cmd = wrap(cmd)
        try:
            cp = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            return None, "c++", "compile timed out after 120 s", plan
        if cp.returncode != 0:
            return None, "c++", "compile failed:\n" + (cp.stderr or "")[-2000:], plan
        # Exit 0 is not the same as "a program was written". A scanner holding or
        # quarantining the fresh .exe, a full disk, or a read-only cache leaves
        # nothing or a partial file, and handing that path to the launcher is what
        # produced Windows error 216 in the timing stage.
        for _ in range(20):
            if _program_ready(exe):
                break
            time.sleep(0.05)
        if not _program_ready(exe):
            return None, "c++", (
                "the compiler exited 0 but %s %s, so there is no program to run. A virus "
                "scanner holding a freshly written .exe, a full disk, or a read-only "
                "cache does this; the launcher would only report that the file is not "
                "compatible with Windows." % (exe, "was never written" if not exe.is_file()
                                              else "is empty")), plan
    return [str(exe)], "c++", "", plan
