"""The docker backend's argument construction, tested with no Docker daemon.

The docker path cannot run on the machine this was built on, so what is tested
here is the part that decides what the container is asked to do: the mount, the
working directory, and the translation of every host path into the container's
own. That is where the Windows bug was - the run directory was handed to the
container as its working directory, so the daemon was told to `cd D:\\Falsify\\
api\\var\\runs\\r_abc`, which no Linux container can open.

What this does NOT establish: that a container actually starts, compiles and
runs a submission. Only a host with a Docker daemon can say that.

    python -m unittest discover -s tests -v
    python tests/test_sandbox_paths.py
"""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from judgekit import sandbox as sb                      # noqa: E402
from judgekit.problem import Problem                    # noqa: E402
from judgekit.runner import build_program               # noqa: E402
from judgekit.submission import _reference              # noqa: E402

WINDOWS_RUN = "D:\\Falsify\\api\\var\\runs\\r_abc"
WINDOWS_SPACE_RUN = "D:\\My Projects\\falsify\\api\\var\\runs\\r_abc"
POSIX_RUN = "/home/u/falsify/api/var/runs/r_abc"
POSIX_SPACE_RUN = "/home/u/my projects/falsify/api/var/runs/r_abc"


def _split(argv, image=sb.DEFAULT_IMAGE):
    """(the docker client's own arguments, the command the container runs)."""
    index = argv.index(image)
    return argv[:index], argv[index + 1:]


def _host_view(run_dir, container_path):
    """Where a container path lands on the host, given the one mount."""
    assert container_path.startswith(sb.CONTAINER_ROOT), container_path
    return Path(run_dir) / container_path[len(sb.CONTAINER_ROOT):].lstrip("/")


class MountAndWorkdirTest(unittest.TestCase):
    """The same three assertions for a Windows path, a POSIX path and a space."""

    def check(self, run_dir, host):
        argv = sb.docker_argv(run_dir, ["g++", "-O2", "-o", "out", "in.cpp"], docker="docker")
        client, command = _split(argv)

        self.assertEqual(client[client.index("-v") + 1], "%s:%s" % (host, sb.CONTAINER_ROOT))
        self.assertEqual(client[client.index("--workdir") + 1], sb.CONTAINER_ROOT)
        self.assertNotIn("--mount", client)

        # the host path is in the -v argument, and nowhere else in the whole argv
        joined = " ".join(argv)
        self.assertEqual(joined.count(host), 1, argv)
        for part in client:
            if part == "%s:%s" % (host, sb.CONTAINER_ROOT):
                continue
            self.assertNotIn(host, part)

        # ... and nothing host-shaped reached the container's own command
        self.assertEqual(command, ["g++", "-O2", "-o", "out", "in.cpp"])

    def test_windows_run_directory(self):
        self.check(WINDOWS_RUN, WINDOWS_RUN)

    def test_windows_run_directory_with_a_space(self):
        self.check(WINDOWS_SPACE_RUN, WINDOWS_SPACE_RUN)

    def test_posix_run_directory(self):
        run_dir = str(Path(tempfile.mkdtemp()) / "r_abc")
        self.check(run_dir, run_dir)

    def test_posix_run_directory_with_a_space(self):
        run_dir = str(Path(tempfile.mkdtemp()) / "my runs" / "r_abc")
        self.check(run_dir, run_dir)

    def test_windows_separators_are_normalised_for_the_client(self):
        argv = sb.docker_argv("D:/Falsify/api/var/runs/r_abc/", ["true"], docker="docker")
        client, _ = _split(argv)
        self.assertEqual(client[client.index("-v") + 1], "D:\\Falsify\\api\\var\\runs\\r_abc:/work")


class ContainerCommandTest(unittest.TestCase):
    """Every path that crosses the boundary is translated, in one place."""

    def test_submission_and_output_become_container_paths(self):
        argv = sb.container_command(
            WINDOWS_RUN,
            ["g++", "-O2", "-std=c++17", "-pipe",
             "-o", WINDOWS_RUN + "\\build\\solution-abc123.exe",
             WINDOWS_RUN + "\\solution.cpp"])
        self.assertEqual(argv, ["g++", "-O2", "-std=c++17", "-pipe",
                                "-o", "/work/build/solution-abc123.exe",
                                "/work/solution.cpp"])
        for part in argv:
            self.assertNotIn("D:", part)
            self.assertNotIn("\\", part)

    def test_posix_submission_and_output_become_container_paths(self):
        argv = sb.container_command(
            POSIX_RUN, ["g++", "-o", POSIX_RUN + "/build/s.exe", POSIX_RUN + "/s.cpp"])
        self.assertEqual(argv, ["g++", "-o", "/work/build/s.exe", "/work/s.cpp"])

    def test_a_run_directory_with_a_space(self):
        argv = sb.container_command(WINDOWS_SPACE_RUN, [WINDOWS_SPACE_RUN + "\\build\\s.exe"])
        self.assertEqual(argv, ["/work/build/s.exe"])

    def test_the_run_directory_itself_maps_to_the_mount_point(self):
        self.assertEqual(sb.container_command(WINDOWS_RUN, [WINDOWS_RUN]), ["/work"])
        self.assertEqual(sb.container_command(POSIX_RUN, [POSIX_RUN + "/"]), ["/work"])

    def test_nested_directories_keep_their_shape(self):
        argv = sb.container_command(WINDOWS_RUN, [WINDOWS_RUN + "\\wrappers\\wrapper-x.cpp"])
        self.assertEqual(argv, ["/work/wrappers/wrapper-x.cpp"])

    def test_host_tools_become_the_names_the_image_has(self):
        cases = [
            ("C:\\Python313\\python.exe", "python3"),
            ("/usr/bin/python3.11", "python3"),
            ("C:\\msys64\\mingw64\\bin\\g++.exe", "g++"),
            ("x86_64-w64-mingw32-g++-posix.exe", "g++"),
            ("/usr/bin/clang++", "g++"),
            ("/usr/bin/g++-13", "g++"),
        ]
        for host, expected in cases:
            with self.subTest(host=host):
                self.assertEqual(sb.container_command(WINDOWS_RUN, [host]), [expected])

    def test_a_tool_outside_the_run_directory_does_not_raise(self):
        # sys.executable is the interpreter path in the real argv; it lives
        # outside the run directory on every host and must not be refused.
        self.assertEqual(sb.container_command(WINDOWS_RUN, [sys.executable]), ["python3"])

    def test_a_host_path_the_container_cannot_see_is_refused(self):
        for outside in ("/etc/passwd", "C:\\Windows\\System32\\cmd.exe", "/home/u/other/x.py"):
            with self.subTest(outside=outside):
                with self.assertRaises(sb.SandboxPathError) as caught:
                    sb.container_command(WINDOWS_RUN, [outside])
                self.assertIn(outside, caught.exception.message)
                self.assertIn(sb.CONTAINER_ROOT, caught.exception.message)

    def test_flags_and_relative_names_are_left_alone(self):
        argv = sb.container_command(
            WINDOWS_RUN, ["python3", "-X", "utf8", "-std=c++17", "-O2", "relative.py"])
        self.assertEqual(argv, ["python3", "-X", "utf8", "-std=c++17", "-O2", "relative.py"])


class PipelineArgvTest(unittest.TestCase):
    """The argv the pipeline really builds, translated, with no daemon involved.

    `build_program` compiles through `wrap`, so a recording wrapper captures the
    exact compile command the docker backend would receive. The compile itself
    is stubbed out; everything up to the container is real.
    """

    class Recording:
        tools = ()

        def __init__(self, writes=True):
            self.calls = []
            self.writes = writes

        def __call__(self, cmd):
            self.calls.append(list(cmd))
            if self.writes and "-o" in cmd:
                # a real compiler writes its output, and the output is a program that
                # runs; a copy of this interpreter is runnable on every platform
                target = cmd[cmd.index("-o") + 1]
                return [sys.executable, "-c",
                        "import shutil,sys; shutil.copy(sys.executable, sys.argv[1])",
                        target]
            return [sys.executable, "-c", ""]      # a no-op that succeeds

    def setUp(self):
        if not (shutil.which("g++") or shutil.which("clang++")):
            self.skipTest("no C++ compiler on this host to build the argv with")
        self.tmp = Path(tempfile.mkdtemp())
        self.run_dir = self.tmp / "r_abc"
        self.run_dir.mkdir()
        self.problem = Problem(ROOT / "problems" / "kth_distinct", self.run_dir)
        self.solution = self.run_dir / "solution.cpp"
        self.solution.write_text(
            "class Solution {\n"
            "public:\n"
            "    string kthDistinct(vector<string>& arr, int k) { return arr[0]; }\n"
            "};\n", encoding="utf-8")

    def build(self):
        wrap = self.Recording()
        cmd, kind, note, plan = build_program(self.solution, self.run_dir / "build",
                                              self.problem, wrap=wrap)
        self.assertIsNotNone(cmd, note)
        return cmd, wrap.calls

    def test_the_compile_and_the_run_both_land_inside_the_mount(self):
        cmd, calls = self.build()
        compiles = [c for c in calls if "-o" in c]
        self.assertEqual(len(compiles), 1, calls)
        compile_argv = sb.container_command(self.run_dir, compiles[0])
        run_argv = sb.container_command(self.run_dir, cmd)

        for argv in (compile_argv, run_argv):
            for part in argv:
                if part.startswith("/"):
                    self.assertTrue(part.startswith(sb.CONTAINER_ROOT + "/"), part)
                    # it maps back into the mounted run directory, which is the
                    # only place the container can reach
                    self.assertTrue(_host_view(self.run_dir, part).parent.is_dir(), part)
        # the compiler reads a file that is really there, and writes the binary
        # the run step is given
        self.assertTrue(_host_view(self.run_dir, compile_argv[-1]).is_file(), compile_argv)
        # the compiler reads the generated wrapper, and writes the binary the
        # run step is given
        self.assertTrue(compile_argv[-1].endswith(".cpp"), compile_argv)
        self.assertTrue(compile_argv[-1].startswith("/work/wrappers/"), compile_argv)
        self.assertEqual(run_argv, [compile_argv[compile_argv.index("-o") + 1]])
        self.assertEqual(run_argv[0], "/work/build/" + Path(cmd[0]).name)
        # the build runs its own output once before handing it on, and that check
        # goes through the same mount as every later run
        checks = [c for c in calls if "-o" not in c]
        self.assertTrue(checks, "the build never checked that its output starts")
        for check in checks:
            self.assertEqual(sb.container_command(self.run_dir, check), run_argv)

    def test_a_compiler_that_writes_nothing_is_a_build_error(self):
        wrap = self.Recording(writes=False)
        cmd, kind, note, plan = build_program(self.solution, self.run_dir / "build2",
                                              self.problem, wrap=wrap)
        self.assertIsNone(cmd, "there is no program to run")
        self.assertIn("exited 0 but", note)
        self.assertIn("no program to run", note)

    def test_a_zero_byte_cached_build_is_rebuilt_not_trusted(self):
        wrap = self.Recording()
        cmd, kind, note, plan = build_program(self.solution, self.run_dir / "build3",
                                              self.problem, wrap=wrap)
        self.assertIsNotNone(cmd, note)
        Path(cmd[0]).write_bytes(b"")           # a scanner emptied it after the fact
        cmd2, kind2, note2, plan2 = build_program(self.solution, self.run_dir / "build3",
                                                  self.problem, wrap=wrap)
        self.assertIsNotNone(cmd2, note2)
        compiles = [c for c in wrap.calls if "-o" in c]
        self.assertEqual(len(compiles), 2, "the empty file should have been rebuilt")
        self.assertGreater(Path(cmd2[0]).stat().st_size, 0)

    def test_a_binary_this_machine_will_not_load_is_a_build_error(self):
        """The build has to run its own output, not just count its bytes.

        A file this host refuses to start is what a Linux jail's g++ leaves behind when
        it writes a .exe, and it is error 216 every time it is run.
        """
        class Foreign:
            tools = ()

            def __init__(self):
                self.calls = []

            def __call__(self, cmd):
                self.calls.append(list(cmd))
                if "-o" in cmd:
                    target = Path(cmd[cmd.index("-o") + 1])
                    target.write_bytes(b"\x7fELF" + b"\x00" * 60)
                    target.chmod(0o755)
                return [sys.executable, "-c", ""]

        wrap = Foreign()
        # as if this were the Windows host that reported error 216: the file is there,
        # it is not a PE, and no number of retries will change that
        import judgekit.runner as runner_mod
        was = runner_mod.IS_WINDOWS
        runner_mod.IS_WINDOWS = True
        try:
            cmd, kind, note, plan = build_program(self.solution, self.run_dir / "build4",
                                                  self.problem, wrap=wrap)
        finally:
            runner_mod.IS_WINDOWS = was
        self.assertIsNone(cmd, "a file this machine will not load is not a build")
        self.assertIn("will not load it", note)
        self.assertIn("7f 45 4c 46", note)
        self.assertIn("Linux program", note)
        self.assertIn("g++", note, "the error has to name the compiler")

    def test_no_host_path_survives_into_the_container(self):
        cmd, calls = self.build()
        compiles = [c for c in calls if "-o" in c]
        for argv in (sb.container_command(self.run_dir, compiles[0]),
                     sb.container_command(self.run_dir, cmd)):
            for part in argv:
                self.assertNotIn(str(self.run_dir), part)
                self.assertNotIn("\\", part)


class WrapperPathsTest(unittest.TestCase):
    """A generated wrapper names its source relatively, so the run directory can
    be mounted anywhere - which is what the container needs."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.run_dir = self.tmp / "r_abc"
        self.run_dir.mkdir()
        self.problem = Problem(ROOT / "problems" / "kth_distinct", self.run_dir)

    def test_cpp_wrapper_includes_the_source_relatively(self):
        from judgekit.submission import analyse
        source = self.run_dir / "solution.cpp"
        source.write_text(
            "class Solution {\npublic:\n"
            "    string kthDistinct(vector<string>& arr, int k) { return arr[0]; }\n};\n",
            encoding="utf-8")
        plan = analyse(source, self.problem)
        text = Path(plan.wrapper_path).read_text(encoding="utf-8")
        self.assertIn('#include "../solution.cpp"', text)
        self.assertNotIn(str(self.run_dir), text)

    def test_python_wrapper_loads_the_source_relatively(self):
        from judgekit.submission import analyse
        source = self.run_dir / "solution.py"
        source.write_text(
            "class Solution:\n"
            "    def kthDistinct(self, arr, k):\n"
            "        return arr[0]\n", encoding="utf-8")
        plan = analyse(source, self.problem)
        text = Path(plan.wrapper_path).read_text(encoding="utf-8")
        self.assertIn("_HERE = _os.path.dirname(_os.path.abspath(__file__))", text)
        self.assertIn("_os.path.join(_HERE, '../solution.py')", text)
        self.assertNotIn(str(self.run_dir), text)

    def test_a_wrapper_beside_its_source_names_it_bare(self):
        self.assertEqual(_reference("/tmp/x", "/tmp/x/solution.py"), "solution.py")

    def test_a_source_outside_the_run_directory_is_named_absolutely(self):
        """The CLI's layout: a solution in the repo, a wrapper in a temp dir.

        bwrap shadows /tmp and ro-binds /, so a relative climb out of the run
        directory does not resolve inside the jail; the absolute path does.
        """
        from judgekit.submission import analyse
        outside = Path(tempfile.mkdtemp()) / "outside.cpp"
        outside.write_text(
            "class Solution {\npublic:\n"
            "    string kthDistinct(vector<string>& arr, int k) { return arr[0]; }\n};\n",
            encoding="utf-8")
        plan = analyse(outside, self.problem)
        text = Path(plan.wrapper_path).read_text(encoding="utf-8")
        self.assertIn('#include "%s"' % outside.resolve().as_posix(), text)
        self.assertNotIn('"../', text)

    @unittest.skipUnless(shutil.which("g++"), "needs g++ to prove the wrapper compiles")
    def test_the_wrapper_still_compiles_and_runs_after_the_directory_moves(self):
        """The property the container relies on: the pair works at any path."""
        import subprocess
        from judgekit.submission import analyse
        source = self.run_dir / "solution.cpp"
        source.write_text(
            "class Solution {\npublic:\n"
            "    string kthDistinct(vector<string>& arr, int k) { return arr[0]; }\n};\n",
            encoding="utf-8")
        plan = analyse(source, self.problem)
        moved = self.tmp / "somewhere else" / "r_abc"
        moved.parent.mkdir()
        shutil.move(str(self.run_dir), str(moved))

        wrapper = moved / "wrappers" / Path(plan.wrapper_path).name
        exe = moved / "build" / "solution"
        exe.parent.mkdir(parents=True)
        compiled = subprocess.run(["g++", "-O2", "-std=c++17", "-o", str(exe), str(wrapper)],
                                  capture_output=True, text=True)
        self.assertEqual(compiled.returncode, 0, compiled.stderr)
        ran = subprocess.run([str(exe)], input="2 1 qszd tioc\n", capture_output=True,
                             text=True, timeout=30)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertEqual(ran.stdout.strip(), "qszd")


class DockerSandboxTest(unittest.TestCase):

    @staticmethod
    def _without_name(argv):
        """The argv minus its --name pair, which is a fresh uuid every call."""
        index = argv.index("--name")
        return argv[:index] + argv[index + 2:]

    def test_wrap_is_the_pure_argv(self):
        box = sb.DockerSandbox(WINDOWS_RUN, docker="docker")
        cmd = ["g++", "-o", WINDOWS_RUN + "\\b.exe", WINDOWS_RUN + "\\s.cpp"]
        wrapped = box.wrap(cmd)
        expected = sb.docker_argv(WINDOWS_RUN, cmd, image=box.image, docker="docker",
                                  mem_mb=box.mem_mb, cpus=box.cpus, pids=box.pids)
        self.assertEqual(self._without_name(wrapped), self._without_name(expected))
        self.assertTrue(wrapped[wrapped.index("--name") + 1].startswith("judge-"))

    def test_describe_names_the_mount(self):
        described = sb.DockerSandbox(WINDOWS_RUN, docker="docker").describe()
        self.assertEqual(described["mount"], "%s:%s" % (WINDOWS_RUN, sb.CONTAINER_ROOT))

    def test_cleanup_finds_the_container_name(self):
        box = sb.DockerSandbox(POSIX_RUN, docker="true")     # /bin/true: no daemon needed
        wrapped = box.wrap(["python3", POSIX_RUN + "/s.py"])
        self.assertIn("--name", wrapped)
        self.assertIsNone(box.cleanup(wrapped))

    def test_the_jail_says_what_it_provides(self):
        self.assertIn("g++", sb.DockerSandbox(POSIX_RUN, docker="docker").tools)
        self.assertEqual(sb.LocalSandbox(POSIX_RUN).tools, ())


class BwrapUnchangedTest(unittest.TestCase):
    """The other jail still binds the run directory where it already is."""

    def test_argv_is_what_it_was(self):
        box = sb.BwrapSandbox(POSIX_RUN)
        box.bwrap = "/usr/bin/bwrap"            # no which() lookup, no daemon
        argv = box.wrap(["python3", POSIX_RUN + "/s.py"])
        self.assertEqual(argv[:3], ["/usr/bin/bwrap", "--unshare-all", "--die-with-parent"])
        self.assertIn("--ro-bind", argv)
        index = argv.index("--bind")
        self.assertEqual(argv[index + 1:index + 3], [POSIX_RUN, POSIX_RUN])
        self.assertEqual(argv[argv.index("--chdir") + 1], POSIX_RUN)
        self.assertEqual(argv[-2:], ["python3", POSIX_RUN + "/s.py"])

    def test_the_jail_still_runs_a_submission(self):
        with tempfile.TemporaryDirectory() as run_dir:
            box = sb.BwrapSandbox(run_dir)
            ok, why = box.available()
            if not ok:
                self.skipTest("bwrap cannot jail a run on this host: %s" % why)
            from judgekit.runner import run_command
            result = run_command([sys.executable, "-c", "print(6*7)"], "", 20000, run_dir,
                                 wrap=box.wrap)
        self.assertEqual(result.status, "ok", result.detail)
        self.assertEqual(result.stdout.strip(), "42")

    @unittest.skipUnless(shutil.which("g++"), "needs g++ to build the submission")
    def test_the_whole_pipeline_runs_inside_the_jail(self):
        """The API's path - search, oracle, verdicts - with every solution run
        inside bubblewrap, which is the jail this host can actually create."""
        from judgekit.engine import CheckOptions, run_check
        from judgekit.problem import Problem as P
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "run"
            run_dir.mkdir()
            box = sb.BwrapSandbox(run_dir)
            ok, why = box.available()
            if not ok:
                self.skipTest("bwrap cannot jail a run on this host: %s" % why)
            problem = P(ROOT / "problems" / "kth_distinct", run_dir)
            options = CheckOptions(max_tests=8, minimise=False, timing=False)
            for name, verdict in (("kth_distinct_class_only.cpp", "fail"),
                                  ("kth_distinct_fixed_class_only.cpp", "pass")):
                with self.subTest(solution=name):
                    # the API writes the submission into the run directory, which
                    # is the directory the jail binds
                    solution = run_dir / "solution.cpp"
                    shutil.copy(str(ROOT / "solutions" / name), str(solution))
                    result = run_check(problem, solution, options, wrap=box.wrap)
                    self.assertEqual(result.verdict, verdict, result.detail.get("errors"))


@unittest.skipUnless(os.name == "posix", "the fake docker client is a POSIX script")
@unittest.skipUnless(shutil.which("g++"), "needs g++ to build the submission")
class DockerContractTest(unittest.TestCase):
    """The docker argv, executed against a stand-in for the container.

    `tests/fake_docker.py` reads the same argv the backend builds, mounts the one
    directory at the one path, refuses a working directory that is not the mount
    point or a container argument outside it, and then runs the command with the
    container's paths mapped back. So the compile and the run really happen,
    through the paths a container would see - which is the part the Windows bug
    broke. It says nothing about a real container starting.
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.docker = self.tmp / "docker"
        shutil.copy(str(Path(__file__).resolve().parent / "fake_docker.py"), str(self.docker))
        self.docker.chmod(0o755)

    def test_a_class_only_submission_compiles_and_runs(self):
        from judgekit.engine import CheckOptions, run_check
        from judgekit.problem import Problem as P
        run_dir = self.tmp / "r_abc"
        run_dir.mkdir()
        box = sb.DockerSandbox(run_dir, docker=str(self.docker))
        problem = P(ROOT / "problems" / "kth_distinct", run_dir)
        options = CheckOptions(max_tests=8, minimise=False, timing=False)
        for name, verdict in (("kth_distinct_class_only.cpp", "fail"),
                              ("kth_distinct_fixed_class_only.cpp", "pass")):
            with self.subTest(solution=name):
                solution = run_dir / "solution.cpp"
                shutil.copy(str(ROOT / "solutions" / name), str(solution))
                result = run_check(problem, solution, options, wrap=box.wrap)
                self.assertEqual(result.verdict, verdict, result.detail.get("errors"))

    def test_a_python_submission_compiles_and_runs(self):
        from judgekit.engine import CheckOptions, run_check
        from judgekit.problem import Problem as P
        run_dir = self.tmp / "r_py"
        run_dir.mkdir()
        box = sb.DockerSandbox(run_dir, docker=str(self.docker))
        problem = P(ROOT / "problems" / "kth_distinct", run_dir)
        solution = run_dir / "solution.py"
        shutil.copy(str(ROOT / "solutions" / "kth_distinct_class_only_wrong.py"), str(solution))
        result = run_check(problem, solution,
                           CheckOptions(max_tests=60, minimise=False, timing=False),
                           wrap=box.wrap)
        # a fail, not a pass: the wrapper really loaded and ran the submission
        self.assertEqual(result.verdict, "fail", result.detail.get("errors"))
        self.assertNotEqual(result.expected, result.got)


if __name__ == "__main__":
    unittest.main(verbosity=2)
