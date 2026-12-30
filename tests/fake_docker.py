#!/usr/bin/env python3
"""A stand-in for the docker client, for the one test that needs a container.

This build machine has no Docker daemon, so the docker backend cannot be run
for real here. This script does the part of `docker run` that the backend's
correctness depends on, and nothing else:

  * it reads the same argv the backend builds (`docker run ... image cmd...`)
  * it takes the one `-v host:container` mount, and the `--workdir`
  * it refuses if the working directory is not the mount point, or if any
    argument the container is given is an absolute path outside the mount -
    that is the Windows bug, in one line
  * it runs the command with the container's paths mapped back onto the host
    directory, in that directory, with stdin/stdout/stderr passed through

So a submission compiled and run through this is a submission compiled and run
through exactly the paths the container would see. What it does NOT prove:
that a container starts, that the image has the tools, or anything about the
namespaces, the caps or the read-only root. Only a Docker host can say that.
"""

import os
import subprocess
import sys

FLAGS_WITH_VALUE = {
    "--name", "--network", "--tmpfs", "--memory", "--memory-swap", "--cpus",
    "--pids-limit", "--cap-drop", "--security-opt", "-v", "--mount", "--workdir",
    "--env", "--user", "-u", "--entrypoint", "--platform",
}
BOOLEAN_FLAGS = {"--rm", "-i", "-t", "--read-only", "--init", "--privileged"}


def die(message):
    sys.stderr.write("fake docker: %s\n" % message)
    raise SystemExit(125)


def parse(argv):
    if not argv or argv[0] != "run":
        die("only `run` is emulated, got %r" % (argv[:1],))
    mount = workdir = None
    env = {}
    index = 1
    while index < len(argv):
        flag = argv[index]
        if flag in BOOLEAN_FLAGS:
            index += 1
            continue
        if flag in FLAGS_WITH_VALUE:
            if index + 1 >= len(argv):
                die("%s needs a value" % flag)
            value = argv[index + 1]
            if flag == "-v":
                if ":" not in value:
                    die("-v %r is not host:container" % value)
                mount = value.rsplit(":", 1)
            elif flag == "--mount":
                parts = dict(piece.split("=", 1) for piece in value.split(",") if "=" in piece)
                mount = [parts.get("source", parts.get("src")), parts.get("target", parts.get("dst"))]
            elif flag == "--workdir":
                workdir = value
            elif flag == "--env":
                key, _, val = value.partition("=")
                env[key] = val
            index += 2
            continue
        if flag.startswith("-"):
            die("unknown flag %r" % flag)
        return mount, workdir, env, flag, argv[index + 1:]
    die("no image in the argv")


def main():
    argv = sys.argv[1:]
    mount, workdir, env, image, cmd = parse(argv)
    if not mount or not mount[0] or not mount[1]:
        die("no bind mount: the container would see nothing of the run directory")
    host, container = mount
    if not os.path.isdir(host):
        die("the mounted host directory %r does not exist (is it shared with "
            "Docker Desktop?)" % host)
    if workdir != container:
        die("the working directory %r is not the mount point %r: inside the "
            "container that path does not exist" % (workdir, container))

    translated = []
    for part in cmd:
        if part == container or part.startswith(container + "/"):
            translated.append(host + part[len(container):])
        elif part.startswith("/"):
            die("the container is given %r, an absolute path outside the mount at %r"
                % (part, container))
        else:
            translated.append(part)

    child_env = dict(os.environ)
    child_env.update(env)
    try:
        return subprocess.run(translated, cwd=host, env=child_env).returncode
    except FileNotFoundError:
        die("the container has no %r (image %s)" % (translated[0], image))


if __name__ == "__main__":
    raise SystemExit(main())
