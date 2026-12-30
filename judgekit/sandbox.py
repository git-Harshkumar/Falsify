"""Where untrusted code actually runs.

v1's runner (runner.py) gives a wall-clock kill, an output cap, a private
working directory and, on POSIX, an address-space limit. Its own docstring says
what it does not give: no network isolation, no filesystem jail, no container.
That is right for a laptop and wrong for a server, because on a server the code
comes from strangers.

This module adds the missing part without changing what the pipeline decides.
A Sandbox is per-run and tiny: it wraps an argv so the same command runs inside
a disposable jail, and it says whether that jail is really there.

    docker   the deployment path: --network none, read-only root, tmpfs /tmp,
             memory / cpu / pid caps, one container per run, --rm. The run
             directory is mounted at one fixed path (/work) and that is the only
             directory the container sees, so no host path is ever handed to it
             (see container_command).
    bwrap    Linux without a Docker daemon: bubblewrap, --unshare-all (network,
             pid, ipc, uts, cgroup, user), read-only root, private /tmp.
    local    no jail at all. Exactly what the CLI does. It refuses to be
             selected unless JUDGE_ALLOW_UNSANDBOXED=1, so a public deployment
             cannot end up running a stranger's code on the host by accident.

If nothing is available the API refuses to execute. It does not fall back.
"""

from __future__ import annotations

import ntpath
import os
import posixpath
import re
import shutil
import subprocess
import uuid
from pathlib import Path

# One image, built from api/Dockerfile.sandbox: python3 + g++ and nothing else.
DEFAULT_IMAGE = os.environ.get("JUDGE_SANDBOX_IMAGE", "counterexample-judge:1.2")

DEFAULT_MEM_MB = int(os.environ.get("JUDGE_SANDBOX_MEM_MB", "512"))
DEFAULT_CPUS = os.environ.get("JUDGE_SANDBOX_CPUS", "1")
DEFAULT_PIDS = int(os.environ.get("JUDGE_SANDBOX_PIDS", "64"))

# The one directory a container can see. The host run directory is mounted here
# and nothing else is, so this is the only place inside the container where a
# run's files exist. Everything a command names is built from it.
CONTAINER_ROOT = "/work"

_WINDOWS_PATH = re.compile(r"^(?:[A-Za-z]:[\\/]|\\\\)")


class SandboxUnavailable(Exception):
    """Nothing on this host can jail a run, so nothing may be executed."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class SandboxPathError(SandboxUnavailable):
    """A command named a host path the jail cannot see.

    A jailed run gets one mounted directory, so a path outside it does not exist
    inside the jail. Handing the jail such a path anyway is a bug in this build:
    it would fail deep inside the compiler with a message about a missing file.
    This says which path and which directory, and the run is refused.
    """


def _is_windows_path(text):
    """A drive-letter or UNC path. True for `D:\\x` on any host, which is what
    lets the Windows case be tested on Linux."""
    return bool(_WINDOWS_PATH.match(text))


def _host_path(value):
    """A host path as a string that can be compared and handed to a client.

    Windows paths are normalised with ntpath rather than pathlib so the result
    does not depend on the host the code is running on: `D:\\a\\b\\` and
    `D:/a/b` have to compare equal on a Linux test box as well as on Windows.
    """
    text = str(value)
    if _is_windows_path(text):
        return ntpath.normpath(text)
    return str(Path(text).resolve())


def _looks_like_path(text):
    """An absolute path, of either flavour. Relative names are left alone: the
    jail's working directory is the mounted run directory, so they already mean
    the right thing."""
    return text.startswith("/") or _is_windows_path(text)


def _tool_alias(text):
    """The name a host tool has inside the image, or None if this is not a tool.

    The compile and the run both happen inside the jail, so a host path to a
    compiler or an interpreter has to become a name the image actually has. The
    image installs python3 and g++, which is why clang++ maps to g++.
    """
    base = posixpath.basename(ntpath.basename(str(text))).lower()
    if base.endswith(".exe"):
        base = base[:-4]
    if base.startswith("python"):
        return "python3"
    if "g++" in base or base == "c++":
        return "g++"
    return None


class ContainerPaths:
    """Host path -> the path the container has for it.

    The jail's filesystem is the run directory mounted at CONTAINER_ROOT, so
    this is the single place the two views are reconciled: anything crossing
    the boundary goes through to_container().
    """

    def __init__(self, host_root, container_root=CONTAINER_ROOT):
        self.host_root = _host_path(host_root)
        self.container_root = container_root
        self.windows = _is_windows_path(self.host_root)

    def _relative(self, host):
        """Path components below the root, () for the root itself, None outside."""
        if self.windows:
            root = ntpath.normcase(self.host_root)
            path = ntpath.normcase(host)
            sep = "\\"
        else:
            root, path, sep = self.host_root, host, "/"
        if path == root:
            return ()
        prefix = root if root.endswith(sep) else root + sep
        if not path.startswith(prefix):
            return None
        return tuple(part for part in path[len(prefix):].split(sep) if part)

    def to_container(self, path):
        """The container path for a host path, or None when it is not mounted."""
        rel = self._relative(_host_path(path))
        if rel is None:
            return None
        if not rel:
            return self.container_root
        return posixpath.join(self.container_root, *rel)


class Sandbox:
    """A jail for one run. `wrap` turns an argv into one that runs inside it."""

    name = "none"
    jail = False
    tools = ()          # what the jail itself provides, so the host need not

    def __init__(self, run_dir):
        self.run_dir = _host_path(run_dir)

    # -- to override -------------------------------------------------------
    def available(self):
        return False, "this host has no sandbox"

    def wrap(self, cmd):
        return list(cmd)

    def cleanup(self, wrapped_cmd):
        """Called after the runner had to kill the process group."""
        return None

    def describe(self):
        return {"backend": self.name, "jail": self.jail, "run_dir": self.run_dir}


class LocalSandbox(Sandbox):
    """No jail. Only for the owner's own machine, and only when asked for by name."""

    name = "local"
    jail = False

    def available(self):
        if os.environ.get("JUDGE_ALLOW_UNSANDBOXED") == "1":
            return True, ("no jail: JUDGE_ALLOW_UNSANDBOXED=1. This is the CLI's own "
                          "sandbox (time limit, output cap, temp dir). Never expose it.")
        return False, ("refused: JUDGE_ALLOW_UNSANDBOXED is not 1, and there is no jail "
                       "on this host")

    def describe(self):
        return {"backend": "local", "jail": False,
                "note": "no container, no network isolation, no filesystem jail"}


class BwrapSandbox(Sandbox):
    """bubblewrap: user namespaces, no network, read-only root, private /tmp."""

    name = "bwrap"
    jail = True

    def __init__(self, run_dir):
        super().__init__(run_dir)
        self.bwrap = shutil.which("bwrap")

    def available(self):
        if not self.bwrap:
            return False, "bwrap (bubblewrap) is not on PATH"
        try:
            probe = subprocess.run(
                self.wrap(["/bin/true"]), capture_output=True, text=True, timeout=20)
        except Exception as exc:                       # noqa: BLE001
            return False, "bwrap could not start: %s" % exc
        if probe.returncode != 0:
            return False, ("bwrap is installed but cannot create a namespace here "
                           "(unprivileged user namespaces are probably disabled): %s"
                           % (probe.stderr.strip().splitlines() or ["no output"])[-1])
        return True, "bubblewrap, user namespaces available"

    def wrap(self, cmd):
        return [self.bwrap, "--unshare-all", "--die-with-parent", "--new-session",
                "--cap-drop", "ALL",
                "--ro-bind", "/", "/",
                "--dev", "/dev",
                "--proc", "/proc",
                "--tmpfs", "/tmp",
                "--bind", self.run_dir, self.run_dir,
                "--chdir", self.run_dir,
                "--setenv", "HOME", "/tmp",
                "--", *[str(part) for part in cmd]]

    def describe(self):
        return {"backend": "bwrap", "jail": True,
                "isolation": "user namespace, network namespace, read-only root, "
                             "private /tmp, address-space cap",
                "run_dir": self.run_dir}


class DockerSandbox(Sandbox):
    """One disposable container per run: no network, read-only root, capped.

    The host run directory is mounted at CONTAINER_ROOT, and that is the only
    directory the container has. Every host path in a command is translated on
    the way in (container_command), and the host path itself appears exactly
    once, in the -v argument, which is the one place the Docker client expects
    a host path. Before that, the run directory was also handed to the
    container as its working directory and as the mount destination, which no
    Linux container can open: on Docker Desktop for Windows the run directory
    is `D:\\...` and the daemon answers "the working directory ... is invalid,
    it needs to be an absolute path".
    """

    name = "docker"
    jail = True
    tools = ("python3", "g++")     # the image has these; the host need not

    def __init__(self, run_dir, image=None, mem_mb=DEFAULT_MEM_MB,
                 cpus=DEFAULT_CPUS, pids=DEFAULT_PIDS, docker=None):
        super().__init__(run_dir)
        self.image = image or DEFAULT_IMAGE
        self.mem_mb = int(mem_mb)
        self.cpus = str(cpus)
        self.pids = int(pids)
        self.docker = docker or shutil.which("docker")

    def available(self):
        if not self.docker:
            return False, "the docker CLI is not on PATH"
        try:
            probe = subprocess.run([self.docker, "info", "--format", "{{.ServerVersion}}"],
                                   capture_output=True, text=True, timeout=20)
        except Exception as exc:                       # noqa: BLE001
            return False, "docker could not be reached: %s" % exc
        if probe.returncode != 0:
            return False, ("no Docker daemon: %s"
                           % (probe.stderr.strip().splitlines() or ["docker info failed"])[-1])
        image = subprocess.run([self.docker, "image", "inspect", self.image],
                               capture_output=True, text=True, timeout=20)
        if image.returncode != 0:
            return False, ("the sandbox image %s is not built here; build it with "
                           "docker build -f api/Dockerfile.sandbox -t %s ."
                           % (self.image, self.image))
        return True, "docker %s, image %s" % (probe.stdout.strip(), self.image)

    def wrap(self, cmd):
        return docker_argv(self.run_dir, cmd, image=self.image, docker=self.docker,
                           mem_mb=self.mem_mb, cpus=self.cpus, pids=self.pids)

    def cleanup(self, wrapped_cmd):
        try:
            index = wrapped_cmd.index("--name")
            name = wrapped_cmd[index + 1]
        except (ValueError, IndexError):
            return None
        try:
            subprocess.run([self.docker, "rm", "-f", name], capture_output=True,
                           text=True, timeout=30)
        except Exception:                              # noqa: BLE001
            pass
        return None

    def describe(self):
        return {"backend": "docker", "jail": True, "image": self.image,
                "isolation": "no network, read-only root, tmpfs /tmp, %d MB memory, "
                             "%s cpu, %d pids, all capabilities dropped"
                             % (self.mem_mb, self.cpus, self.pids),
                "run_dir": self.run_dir,
                "mount": "%s:%s" % (self.run_dir, CONTAINER_ROOT)}


def container_command(host_run_dir, cmd):
    """The argv as the container must see it. Pure: no daemon, no filesystem.

    Three kinds of argument:
      * a host path under the run directory -> the path the container has for it
      * a host path to a tool (compiler, interpreter) -> the name the image has
      * anything else -> unchanged

    A host path that is neither under the run directory nor a tool cannot be
    named inside the container, so it raises instead of producing a compile that
    fails with a message about a missing file.
    """
    paths = ContainerPaths(host_run_dir)
    argv = []
    for part in cmd:
        text = str(part)
        if _looks_like_path(text):
            mapped = paths.to_container(text)
            if mapped is not None:
                argv.append(mapped)
                continue
            tool = _tool_alias(text)
            if tool is not None:
                argv.append(tool)
                continue
            raise SandboxPathError(
                "the docker jail mounts only %s, at %s, so %s does not exist inside "
                "the container" % (paths.host_root, CONTAINER_ROOT, text))
        # a bare tool name still has to be a name the image has: MinGW's
        # `x86_64-w64-mingw32-g++-posix.exe` is on PATH on a Windows host and
        # nothing like it exists in the container.
        argv.append(_tool_alias(text) or text)
    return argv


def docker_argv(host_run_dir, cmd, image=DEFAULT_IMAGE, docker="docker",
                mem_mb=DEFAULT_MEM_MB, cpus=DEFAULT_CPUS, pids=DEFAULT_PIDS,
                name=None):
    """The whole `docker run` argv for one run of `cmd`. Pure: no daemon needed.

    `host_run_dir` is the only host path in the result, and it is in the -v
    argument, where the Docker client expects one. Note that -v splits on `:`,
    so a POSIX run directory with a colon in it cannot be expressed this way;
    drive-letter paths are handled by the Docker client itself.
    """
    host_root = _host_path(host_run_dir)
    return [docker, "run", "--rm", "-i",
            "--name", name or ("judge-" + uuid.uuid4().hex[:12]),
            "--network", "none",
            "--read-only",
            "--tmpfs", "/tmp:rw,size=64m,mode=1777",
            "--memory", "%dm" % int(mem_mb),
            "--memory-swap", "%dm" % int(mem_mb),
            "--cpus", str(cpus),
            "--pids-limit", str(int(pids)),
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "-v", "%s:%s" % (host_root, CONTAINER_ROOT),
            "--workdir", CONTAINER_ROOT,
            "--env", "HOME=/tmp",
            "--env", "TMPDIR=/tmp",
            "--env", "PYTHONDONTWRITEBYTECODE=1",
            image, *container_command(host_root, cmd)]


BACKENDS = {"docker": DockerSandbox, "bwrap": BwrapSandbox, "local": LocalSandbox}


def make(run_dir, backend=None):
    """Pick a sandbox for one run. `auto` tries docker, then bwrap, then nothing."""
    backend = (backend or os.environ.get("JUDGE_SANDBOX", "auto")).strip().lower()
    if backend == "none":
        raise SandboxUnavailable(
            "JUDGE_SANDBOX=none: this API runs submitted code, so it refuses to start "
            "without a jail. Install Docker (or bubblewrap) and set JUDGE_SANDBOX=docker.")
    if backend == "auto":
        order = ["docker", "bwrap"]
        reasons = []
        for name in order:
            box = BACKENDS[name](run_dir)
            ok, why = box.available()
            if ok:
                return box
            reasons.append("%s: %s" % (name, why))
        raise SandboxUnavailable(
            "no sandbox is available on this host, so nothing will be executed. "
            + "; ".join(reasons)
            + ". Install Docker and build api/Dockerfile.sandbox, or install "
              "bubblewrap. JUDGE_ALLOW_UNSANDBOXED=1 exists for the owner's own "
              "machine only.")
    if backend not in BACKENDS:
        raise SandboxUnavailable(
            "unknown JUDGE_SANDBOX=%r: use auto, docker, bwrap, local or none" % backend)
    box = BACKENDS[backend](run_dir)
    ok, why = box.available()
    if not ok:
        raise SandboxUnavailable("%s sandbox is not usable: %s" % (backend, why))
    return box


def probe(run_dir=None, backend=None):
    """What this host can do, without running anything of the user's.

    Used by /api/health so the answer to "will it run code here" comes from a
    real attempt at creating the jail, not from an assumption. It reports the
    backend that `make` would actually pick: when JUDGE_SANDBOX names one, only
    that one counts, so health cannot say "ready" for a jail that a run would
    then refuse.
    """
    wanted = (backend or os.environ.get("JUDGE_SANDBOX", "auto")).strip().lower()
    report = {"backend": None, "jail": False, "checks": [], "reasons": [],
              "configured": wanted}
    order = ("docker", "bwrap", "local") if wanted == "auto" else (
        (wanted,) if wanted in BACKENDS else ())
    if not order:
        report["reasons"].append(
            "JUDGE_SANDBOX=%r is not a backend: use auto, docker, bwrap, local or none"
            % wanted)
    for name in order:
        box = BACKENDS[name](run_dir or os.getcwd())
        ok, why = box.available()
        report["checks"].append({"backend": name, "ok": ok, "detail": why})
        if ok and report["backend"] is None:
            report["backend"] = name
            report["jail"] = box.jail
        if not ok:
            report["reasons"].append("%s: %s" % (name, why))
    if report["backend"] is None:
        report["reasons"].append(
            "nothing can jail a run: the API will refuse to execute submissions")
    return report
