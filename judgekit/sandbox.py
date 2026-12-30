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
             memory / cpu / pid caps, one container per run, --rm.
    bwrap    Linux without a Docker daemon: bubblewrap, --unshare-all (network,
             pid, ipc, uts, cgroup, user), read-only root, private /tmp.
    local    no jail at all. Exactly what the CLI does. It refuses to be
             selected unless JUDGE_ALLOW_UNSANDBOXED=1, so a public deployment
             cannot end up running a stranger's code on the host by accident.

If nothing is available the API refuses to execute. It does not fall back.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import uuid
from pathlib import Path

# One image, built from api/Dockerfile.sandbox: python3 + g++ and nothing else.
DEFAULT_IMAGE = os.environ.get("JUDGE_SANDBOX_IMAGE", "counterexample-judge:1.2")

DEFAULT_MEM_MB = int(os.environ.get("JUDGE_SANDBOX_MEM_MB", "512"))
DEFAULT_CPUS = os.environ.get("JUDGE_SANDBOX_CPUS", "1")
DEFAULT_PIDS = int(os.environ.get("JUDGE_SANDBOX_PIDS", "64"))


class SandboxUnavailable(Exception):
    """Nothing on this host can jail a run, so nothing may be executed."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


class Sandbox:
    """A jail for one run. `wrap` turns an argv into one that runs inside it."""

    name = "none"
    jail = False

    def __init__(self, run_dir):
        self.run_dir = str(Path(run_dir).resolve())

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
    """One disposable container per run: no network, read-only root, capped."""

    name = "docker"
    jail = True

    def __init__(self, run_dir, image=None, mem_mb=DEFAULT_MEM_MB,
                 cpus=DEFAULT_CPUS, pids=DEFAULT_PIDS):
        super().__init__(run_dir)
        self.image = image or DEFAULT_IMAGE
        self.mem_mb = int(mem_mb)
        self.cpus = str(cpus)
        self.pids = int(pids)
        self.docker = shutil.which("docker")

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
        name = "judge-" + uuid.uuid4().hex[:12]
        return [self.docker, "run", "--rm", "-i",
                "--name", name,
                "--network", "none",
                "--read-only",
                "--tmpfs", "/tmp:rw,size=64m,mode=1777",
                "--memory", "%dm" % self.mem_mb,
                "--memory-swap", "%dm" % self.mem_mb,
                "--cpus", self.cpus,
                "--pids-limit", str(self.pids),
                "--cap-drop", "ALL",
                "--security-opt", "no-new-privileges",
                "--mount", "type=bind,src=%s,dst=%s" % (self.run_dir, self.run_dir),
                "--workdir", self.run_dir,
                "--env", "HOME=/tmp",
                "--env", "PYTHONDONTWRITEBYTECODE=1",
                self.image, *[str(part) for part in cmd]]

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
                "run_dir": self.run_dir}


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
