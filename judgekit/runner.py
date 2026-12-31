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
        # Windows 193/216: the file is there but it is not a program Windows can load.
        # What the file starts with says which kind of wrong it is - an ELF from a Linux
        # toolchain, a zero-byte leftover, or a real PE for another architecture.
        hint = ""
        if getattr(exc, "winerror", None) in (193, 216):
            hint = (" - Windows will not load it as a program (error %d)" % exc.winerror)
        facts = _launch_facts(run_cmd[0])
        if wrap is not None and list(run_cmd) != list(cmd):
            facts += "; it was launched through %s" % Path(str(run_cmd[0])).name
        elif wrap is None:
            facts += "; it was launched on this host, with no sandbox"
        return RunResult("runtime_error",
                         detail="it never started: %r could not be run (%s)%s - %s"
                                % (run_cmd[0], exc.strerror or exc, hint, facts))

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


def _compiler_identity(compiler):
    """What the compiler says it is. A build error has to name it, or the next question
    is which compiler ran."""
    try:
        cp = subprocess.run([compiler, "--version"], capture_output=True, text=True,
                            timeout=20)
        line = (cp.stdout or cp.stderr or "").strip().splitlines()
        if line:
            return "%s (%s)" % (compiler, line[0][:120])
    except Exception:                                  # noqa: BLE001 - a message, not a step
        pass
    return compiler


def _first_bytes(path, count=8):
    """The first bytes of a file, and what they say it is. A wrong-architecture toolchain
    and a Linux binary named .exe both look like "it will not start" until you look."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(count)
    except OSError:
        return "nothing readable"
    if not head:
        return "nothing at all"
    kind = ""
    if head[:2] == b"MZ":
        kind = " - a Windows program"
    elif head[:4] == b"\x7fELF":
        kind = " - a Linux program, which this machine cannot load"
    elif head[:2] == b"#!":
        kind = " - a script"
    return " ".join("%02x" % byte for byte in head) + kind


def _format_ok(exe):
    """Does this file look like a program for this system, before anything runs it?

    Windows loads PE files, which start with MZ. A Linux binary named .exe is an ELF,
    and Windows refuses it with error 216 however many times it is run - which is what
    a Linux jail's g++ produces when the jail is asked to build a .exe.
    """
    try:
        with open(exe, "rb") as fh:
            head = fh.read(4)
    except OSError:
        return False
    if IS_WINDOWS:
        return head[:2] == b"MZ"
    return head[:4] == b"\x7fELF" or head[:2] in (b"MZ", b"#!")


def _launch_facts(path):
    """What was actually at the path a launch was about to run.

    The question after "it never started" is always the same: is the file there, how
    big is it, is it the same file the other stage ran, and is it even a program for
    this system. Answer it here rather than leaving it to be guessed.
    """
    path = Path(path)
    if not path.exists():
        return "%s does not exist" % path
    try:
        size = path.stat().st_size
        digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    except OSError as exc:
        return "%s exists but could not be read (%s)" % (path, exc)
    return "%s is %d bytes, sha256 %s, starts with %s" % (path, size, digest,
                                                          _first_bytes(path, 4))


def _runs_elsewhere(wrap):
    """True when a container, not this host, is what loads the program.

    A docker sandbox on Windows builds and runs inside a Linux image, so its output is
    an ELF and that is correct: this host never loads it. Judging the file by this
    host's format there would refuse a build that works.
    """
    box = getattr(wrap, "__self__", None)
    return getattr(box, "name", "") == "docker"


def _starts(exe, cache_dir, wrap):
    """Does this machine load the file at all?

    Run once on empty input. A program that exits non-zero on empty input started, and
    that is all this asks; a program the OS refuses to load did not, and no run after it
    will either.
    """
    run = run_command([str(exe)], "", 2000, Path(cache_dir) / "smoke", wrap=wrap)
    return not (run.exit_code is None and "never started" in (run.detail or ""))


def _compile(compiler, target, exe, wrap):
    """Run the compiler once. None when it produced a program, a note when it did not."""
    cmd = [compiler, "-O2", "-std=c++17", "-pipe", "-o", str(exe), str(target)]
    if wrap is not None:
        cmd = wrap(cmd)
    try:
        cp = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return "compile timed out after 120 s"
    if cp.returncode != 0:
        return "compile failed:\n" + (cp.stderr or "")[-2000:]
    # Exit 0 is not the same as "a program was written". A scanner holding the fresh
    # .exe, a full disk, or a read-only cache leaves nothing or a partial file.
    for _ in range(20):
        if _program_ready(exe):
            return None
        time.sleep(0.05)
    return ("the compiler exited 0 but %s %s, so there is no program to run. A virus "
            "scanner holding a freshly written .exe, a full disk, or a read-only cache "
            "does this." % (exe, "was never written" if not exe.is_file() else "is empty"))


def _unloadable(compiler, exe, head):
    return ("the compiler %s built %s, but this machine will not load it: the file starts "
            "with %s. That is what a binary built for another system looks like - a Linux "
            "jail's g++ writing a .exe, or a toolchain for the wrong architecture. Build "
            "with a compiler for this machine, or run the program where it was built."
            % (_compiler_identity(compiler), Path(exe).name, head))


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
    def usable():
        return (_program_ready(exe)
                and (_runs_elsewhere(wrap) or _format_ok(exe))
                and _starts(exe, cache_dir, wrap))

    if exe.is_file() and not usable():
        # A cached build that is empty, or that this machine will not load, is not a
        # build. Trusting it on the strength of its name is how one bad entry is handed
        # to every run that happens to hash the same way.
        try:
            exe.unlink()
        except OSError:
            pass
    if not exe.is_file():
        for attempt in (1, 2):
            note = _compile(compiler, target, exe, wrap)
            if note is not None:
                return None, "c++", note, plan
            if usable():
                break
            head = _first_bytes(exe)       # read it before it goes
            try:
                exe.unlink()               # a file this machine refuses is not worth keeping
            except OSError:
                pass
            if attempt == 2:
                return None, "c++", _unloadable(compiler, exe, head), plan
    return [str(exe)], "c++", "", plan
