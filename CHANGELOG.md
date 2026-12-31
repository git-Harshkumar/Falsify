# A custom suite built under an older contract is set aside, not listed and runnable

The cache key was never the problem: `cache_key` hashes the statement, every sample
**and** `CONTRACT_VERSION`, so a suite built under contract 1 is not served for a
contract 2 request - the same statement is a cache miss and gets rebuilt. What was
missing is the other half. `_load_cache` loaded every folder regardless of the contract
it was built under, so an old suite stayed in `GET /api/problems`, stayed runnable by
id, and running it gave the old `meta.json declares no `format`` refusal with nothing on
screen to explain it.

- `CustomProblem` carries the `contract` it was built under; the record stamps
  `"contract": CONTRACT_VERSION`. A record with no stamp is a contract 1 record, which
  is the only version that ever shipped.
- `_load_cache` moves a suite built under any other contract to
  `<JUDGE_CUSTOM_DIR>/.stale/<key>`. Not deleted - moving it back is a rename - but not
  loaded, so it is not in the catalog and cannot be run by id.
- `limits().usage.set_aside` counts them, so an upgrade is visible instead of silent.
- A run naming a set-aside id now says why: "built under an older asset contract (1) ...
  Make the problem again from its statement and samples". Before it was the generic
  "no longer available", which reads like a typo.

`tests/test_cache_contract.py` pins all of it, including that the key changes when the
contract does and does not otherwise, and that the same statement is a miss - and so is
rebuilt - while an old entry sits in the cache.

# meta.json's `format` is required, checked, and can describe a count-then-pairs input

A generated suite whose `meta.json` had no `format` passed the self-check, was cached,
and then the run died at the first pasted solution:

    meta.json declares no `format`, so nothing says how the tokens of an input map onto
    the method's parameters. Add `format` (count_token, list_start, scalar_tokens) to
    meta.json, or give the solution a main().

The suite could judge a program that reads stdin and could never judge the class-shaped
paste this tool exists for, and nothing noticed until the end. Three things were wrong,
and all three are fixed.

## The contract now asks for it, and requires it

The prompt listed `format` as one of a dozen example keys and never said it was
required; the reply schema only cleaned it when it was there. A reply without one is
now rejected by name before any of its code runs (`meta.format is missing`), and the
prompt has its own block: the five layouts, when to use `cols` (the input never states
a row's width) and `rest: true` (the rows run to the end), and the sentence that the
format has to consume every token of every sample exactly. `CONTRACT_VERSION` is now
`2`, so suites cached under the old contract are rebuilt instead of reused.

## The self-check has a rule for it

Rule 3, `meta.json's format binds every official sample`, runs the same token
arithmetic the wrapper does - every token read once, the last one read last - against
the samples, and feeds the failure back for a retry:

    FAILED meta.json's format binds every official sample: sample 1 (samples.json #1)
    is 7 token(s) in 4 line(s) (1, 2, 2, 2): 2 token(s) after the last one the format
    uses (token 4): 4 2. The declared format reads token 0 = the count, the values
    from token 1.

A `multi_test` problem is the exception: no method call maps onto several cases in one
file, so all the harness reads there is `count_token`.

## The layout vocabulary can express the input

`format.matrix` required a `cols_token`, so a `vector<vector<int>>` could only be
filled from an input that states its own column count. `n`, then `n-1` lines of two
nodes - LeetCode's edge list, and any grid of a fixed width - has no such token, and
could not be described at all. Two additions:

    {"matrix": {"rows_token": 0, "cols": 2, "start": 1}}      a row count, then fixed-width rows
    {"matrix": {"rest": true, "cols": 2, "start": 1}}         a count, then fixed-width rows to the end

## And when a problem declares none, it is derived, not guessed

`judgekit/inputformat.py` is now the one place that knows the schema, the arithmetic
and the derivation; the contract, the self-check and the wrapper all read it.
`InputShape` asks it for a layout when a problem's `meta.json` has no `format` at all:
the layouts the samples' own lines and counts support, filtered to the ones that
consume every sample exactly, deduplicated by what they actually read, and returned
only when exactly one is left. Otherwise the wrapper refuses with the message above
plus what the samples did not settle. A declared format that disagrees with the
signature is still refused by name rather than overridden.

## New fixtures, and the demo proves all of it

`problems/star_graph` (n, then n-1 edges of two nodes), `specs/star_graph`, two
class-only C++ solutions, and three recorded replies in `stubs/`: one with the right
`format`, one with none, one whose format leaves two tokens over. `demo.py` grew five
scenarios (53 now): the suite accepted with its layout printed, both refusals with
their real output, and the wrapper convicting a wrong centre and clearing the right
one. `tests/test_input_format.py` adds 39 tests: the schema, the arithmetic, the
derivation, the contract, the self-check rule, and the generated wrapper compiled and
run in both languages.

# Fix: API environment loading and Gemini model default

The API now loads `.env` before constructing settings, matching the CLI while
preserving environment-variable precedence. The default Gemini model is updated
to `gemini-3.8-flash`, with `gemini-3.5-flash-lite` noted as a cheaper fallback.
Transient Gemini 429/5xx and network/timeout failures now retry within a bounded
provider timeout; client errors still fail immediately.

# Custom problems: paste a statement, get a suite

The workbench could judge six bundled problems and nothing else. The CLI could
already turn a statement into a test suite (`judge.py assets`); the site could
not reach that path. Now it can, and it is the same code.

## What was added

* `api/custom.py`: statement + samples -> a spec folder -> `build_assets` (the
  model writes gen/validator/brute, the six-rule self-check runs) -> a problem
  id the workbench can run. Nothing about the pipeline is reimplemented; a
  problem built this way is a `problems/` folder in a cache, run by the same
  `Problem`, the same search and the same verdict.
* The cache, which is the cost control: the key is a hash of the statement and
  every sample, normalised for line endings. A hit is served from disk, makes no
  model call, costs nothing and counts against no cap. It lives at
  `~/.counterexample/custom` (or `JUDGE_CUSTOM_DIR`), outside the repo and outside
  git.
* Caps, because the endpoint spends money: 5 new problems per client per hour, 20
  per day, 8000-byte statement, 6 samples, 3 attempts, one generation at a time.
  Each refusal names the number, and the numbers are in `/api/custom/limits` and
  under the form.
* No key, no spend: with `JUDGE_PROVIDER=gemini` and no `GEMINI_API_KEY` the
  endpoint answers 422 with a message naming the variable, and the form shows that
  message and disables the button. No stub fallback, ever.
* The web flow: "+ new" in the problems column opens a composer in the same
  frame as the workbench - statement, samples, the caps, and a generation panel
  that reports `attempt 1 of 3` and each self-check rule as it is decided. On
  success the problem is selected and ready to run.
* `GET /api/custom/limits`, `POST /api/custom/problems`,
  `GET /api/custom/problems/{id}`. `/api/problems` now includes custom problems,
  marked `source: custom`.

## Progress, without changing a decision

`judgekit/selfcheck.run_checks(..., on_check=)` and
`judgekit/assets.build_assets(..., on_step=)` take optional callbacks. They report
each check as it is decided; they do not change the checks, the order, the
attempts or what is written. The CLI passes neither and is byte-identical in
behaviour.

## Verified

* `tests/test_custom_problems.py`: 20 tests, no network, no key. The key is stable
  across line endings and changes with a sample; a second submission is a cache
  hit with **zero** provider calls; a problem with no samples never constructs a
  provider; no key / no stub folder / unknown provider refuse with the variable
  named; the hourly cap trips per client and a cache hit does not count against
  it; the daily cap trips across clients and survives a restart; the cache is
  outside the repo and a new process finds it.
* `tests/`: 50 tests pass (the 30 sandbox tests included).
* `demo.py`: 48/48, unchanged.
* API, bundled problems: the wrong class-only C++ submission convicted
  (`2 1 qszd tioc`, expected `qszd`, got `tioc`), the correct one cleared - so
  the custom path did not disturb the bundled one.
* API, custom problem end to end on the stub provider: a pasted Kth Distinct
  statement and its three samples generated in 0.5 s, 18/18 self-check rules
  shown one by one, then the wrong class-only Python solution convicted on
  `3 3 zi v i` (expected `i`, got `v`) after 13 oracle-checked tests and a
  minimisation from 14 tokens to 5.
* The same submission again: `cache: hit`, 3 ms, `provider_calls: 0`.
* Caps at `JUDGE_CUSTOM_PER_HOUR=1 JUDGE_CUSTOM_PER_DAY=2`: the second new problem
  from one client got 429 `rate_limited`, a second client's got 201, a third got
  429 `daily_limit`; `usage.today` read 2 of 2.

Not verified, and cannot be from here: that a real model writes a usable suite.
That needs a key and this build makes no paid call.

# Fix: the docker jail, on Windows

Found by running it, not by reading it. On Docker Desktop for Windows every
submission through the API failed before the container started:

    cannot run D:\Falsify\api\var\runs\r_x\solution.cpp:
    compile failed: docker: Error response from daemon: the working directory
    'D:\Falsify\api\var\runs\r_x' is invalid, it needs to be
    an absolute path

`judgekit/sandbox.py` gave the host run directory to the container three times -
as the mount destination, as `--workdir`, and inside the command - and a Linux
engine cannot open `D:\...`. This machine has no Docker daemon, which is exactly
why the first version shipped with it.

## One mount, one path

The run directory is mounted at `/work`, and that is the only directory the
container sees. `container_command()` is the single place a host path becomes a
container path: it maps anything under the run directory, renames a host compiler
or interpreter to the name the image has (`C:\msys64\mingw64\bin\g++.exe` -> `g++`,
`python.exe` -> `python3`), and refuses a host path that is neither - by name,
instead of handing the container a path it cannot open. The host path itself
appears once, in `-v`, which is the one place the Docker client expects one.
`docker_argv()` is the whole construction as a pure function, so the argv can be
tested with no daemon.

## Two more host paths, found by asking the same question twice

* The generated wrapper named its source absolutely
  (`#include "D:/Falsify/api/var/runs/r_x/solution.cpp"`), so a class-only
  submission would have failed to compile even after the mount was fixed. A
  source inside the run directory is now named relatively, resolved against the
  wrapper itself, so the pair works wherever that directory is mounted. A source
  outside it - the CLI's layout, a solution in the repo and a wrapper in a temp
  directory - stays absolute: a relative climb out of a temp directory does not
  survive a jail that shadows `/tmp`.
* `build_program()` required a `g++` on the host even when the compile was going
  to happen in a container that has one. A jail that provides a tool now says so
  (`Sandbox.tools`) and the host lookup is skipped.

## Verified

* `tests/`: 30 tests, no daemon. Windows, POSIX and spaced run directories;
  `-v <host>:/work`; `--workdir /work`; no host path anywhere in the container
  command; a path outside the mount refused by name; a class-only submission
  compiled and run through that argv, with `tests/fake_docker.py` applying the
  mount and mapping the container's paths back.
* `demo.py`: 48/48, unchanged.
* the API end to end with `JUDGE_SANDBOX=local`: health ready, a wrong C++
  submission convicted, a correct one cleared, a wrong Python one convicted, and
  503 `sandbox_unavailable` when `JUDGE_SANDBOX=docker` names a daemon that is
  not there.
* `bwrap`: argv unchanged, and it still runs the whole pipeline - a wrong
  class-only submission convicted, the fixed one cleared, inside the jail.

Still not verified, and cannot be from here: that a container starts. No Docker
daemon was available to this build.

# v1.2 - the website, and a real jail

React + Vite + TypeScript on the front, FastAPI on the back, and the back calls
the same `judgekit` the CLI calls. No second copy of the search, the
minimisation or the verdicts.

    python -m api.app          # API, and the built site on the same origin
    cd web && npm run dev      # or the dev server, proxying /api

## The pipeline became callable

`judgekit/engine.py` is the flow that used to live inside `cli.cmd_check`, moved
out unchanged and reporting itself as events: `start`, `plan`, `search_start`,
`attempt`, `minimising`, `minimise_step`, `timing_start`, `timing`, `result`.
`judgekit/console.py` renders those events into the report text, and both the CLI
and the API use it - the report under a result on the site is the CLI's own
output, character for character.

The CLI prints exactly what it printed in v1.2. `demo.py`: 48/48.

## What a server needs that a laptop does not

* `judgekit/sandbox.py`: `docker` (one container per run, `--network none`,
  read-only root, tmpfs `/tmp`, memory / cpu / pid caps, `--rm`), `bwrap`
  (bubblewrap, user + network namespaces, read-only root), or `local` (nothing,
  and it refuses to be selected unless `JUDGE_ALLOW_UNSANDBOXED=1`). With no jail
  the API refuses to execute at all: 503, and `/api/health` says why.
* A wall-clock budget per run. Hitting it reports **did not finish**, never a
  pass: `engine.BudgetExceeded`, exit 5, and `verdict.py` now says so.
* Caps on code size, tests, per-test time, queue width, concurrency, and a
  per-IP rate limit. A run names a problem id; the client never sends a path.

## Verified

* the kth_distinct counterexample through the API, unmodified class-only file:
  `2 1 qszd tioc`, expected `qszd`, got `tioc` - identical to the CLI's.
* a solution that opens a socket: `OSError: [Errno 101] Network is unreachable`
  inside the jail.
* an endless loop: killed at the limit, reported as a timeout.
* `JUDGE_SANDBOX=docker` on a host with no Docker: health `ready:false`, POST 503.

## Not verified

The machine this was built on has no Docker daemon, so the `docker` backend is
written and reviewed but was **not executed**; every jail claim above comes from
the `bwrap` backend, which was. The Dockerfile, `Dockerfile.sandbox` and
`render.yaml` are unbuilt and undeployed.

# v1.2 - the submission adapter

LeetCode's editor gives you a bare `class Solution` with no `main`, and v1
refused it, because v1 needed a program that reads stdin. The wrapper had to be
written by hand first, which put the solution and the harness in the same file.
This release writes that wrapper for you.

    entry   : no main() in the file - generated a wrapper around Solution::kthDistinct
    wrapper : reads stdin as token 0 = the count, token 1 -> k, n values from token 2 -> arr

## What it does

`judgekit/submission.py` decides what a solution file is. A C++ file with `main`
and a Python file that runs something at module level are programs, and are run
exactly as before - the adapter returns before touching them, so nothing about
v1's behaviour changes. Everything else is a submission: `class Solution` with one
public method in C++ or Python, or the plain-function Python form.

For a submission it reads the method's signature, maps each parameter onto the
problem's declared input (`format.count_token`, `list_start`, `scalar_tokens`,
and a new `format.matrix` for nested vectors), generates a wrapper, and runs
that. The wrapper includes the submitted file with the prelude LeetCode puts in
front of it (the standard headers and `using namespace std;`), so a class that
says `string` and `vector` compiles with no includes of its own.

Nothing is written next to the solution: the wrapper lives in the run's temp
directory and goes with it. `--keep-temp` keeps it, and `--json` reports the same
facts under `"wrapper"`.

## What it refuses

Anything it cannot map exactly, by name, exit 2, no traceback: a pointer
parameter, two lists, a nested vector without `format.matrix`, a scalar count
that disagrees with `format.scalar_tokens`, a `multi_test` input, a class with two
public methods that both fit, a Python `def main()` that is never called, and
`.java`. A wrapper that read the input wrong would accuse a correct solution,
which is the one failure this tool exists to prevent, so guessing is not on the
table.

Python annotations are used when present. Without one, the tool reads the first
parameter as the list (or matrix) and prints that convention in the report
instead of deciding quietly.

## Also in this build

- `problems/row_sums` and its class-only solutions: a `vector<vector<int>>`
  parameter, a `vector<long long>` return, and a real bug to find (an `int`
  accumulator over a row that sums past 2^31).
- A problem can now spell its own booleans (`"answer": {"true_word": "True"}`),
  since a Python oracle prints `True` and a C++ one prints `true`.
- `problem.shrink_candidates` allows a shrinker 1 MiB of candidates instead of
  64 KiB. A shrinker for a large input emits large candidates, and the old cap
  silently fell back to the generic shrinker, which then produced candidates the
  validator threw away - the failure looked like "already minimal".
- The banner prints the real version, `v1.2.0`, instead of a hard-coded `v1`.
- Suite 4 in `demo.py`: 11 scenarios over the adapter, including a real
  LeetCode submission and the same logic with a hand-written `main`, which must
  both return `2 1 qszd tioc`. 48 scenarios in total.

# v1 - the integration

The tool grew one milestone at a time, and each milestone rebuilt the previous
one from scratch. The code worked, but it carried the seams of that history. v1
collapses them. No check, verdict, exit code or demo scenario
was dropped; the count went from 31 to 37.

## One entry point

    before: judge.py run --problem DIR | run --spec DIR --assets-out DIR | assets | timing | plan | problems
    after:  judge.py check TARGET | assets SPEC | timing TARGET | plan TARGET | problems

`check` takes a problem folder or a spec folder and does the right thing with
either. Before, `run --spec` was a second path that generated the assets, then
mutated its own parsed arguments (`args.problem = ...`) and fell through into the
run code; it now goes through the same resolver as everything else. The
`--assets-from-llm` alias is gone: it was a leftover from the milestone-1 TODO,
and `--spec` (now just "a spec folder as TARGET") is the feature.

`run` is not kept as an alias. The rename is the one thing an existing habit has
to learn, and the reproduce line printed by every report uses the new form.

## One owner for the verdicts and the exit codes

New `judgekit/verdict.py`: the verdict names, the words printed for them, and the
exit codes. Before, the kind-to-text mapping existed twice (`cli._kind` and
`report._kind_text`), the timing verdict names were defined in `timing.py` and
re-exported through `report.py`, and the exit code for a timing result was
computed in `cli._timing_exit`. Now `TimingResult.exit_code` asks `verdict.py`,
and `cli.py` returns that.

## One shape table

`contract.py` carried its own copy of the shape vocabulary that `search.py`
builds the plan from. Those two lists had to be kept in step by hand, and a
mismatch would have had the prompt demand a shape the plan never runs. Now
`search.SHAPES` is the only table: the plan filters it by the problem's limits,
and the prompt renders it. The prompt text is byte-identical to before.

## One demo

`demo.py`, `demo_m2.py` and `demo_tle.py` were three copies of the same forty-line
runner with different scenario lists. They are now one `demo.py`: a five-act story
that walks the tool end to end, then the three suites behind `--suite 1|2|3`, all
through one runner that also checks for tracebacks, leftover processes and files
that should not have been written.

## One README

The old README was ordered by milestone, so the quick start appeared three times
and the honest-limits section was spread across it. It is now ordered for someone
who has never seen the tool: QUICKSTART, what it does, the five commands, the spec
format, the asset contract, the self-check, the verdict table, the plan, the
timing stage, the Gemini wiring, the demo, and the limits - all kept.

## Removed

* `judgekit/llm.py` - a tombstone that raised `LLMNotConfigured`. Its job moved to
  `providers.py` in milestone 2 and nothing imported it.
* `--assets-from-llm`, `run`'s `--problem`/`--spec` pair, and the `getattr(args,
  ...)` shuffling in `_generate` that existed to serve both callers.
* `report._ratio_text` (a second copy of `timing._ratio`), `report._short` (now
  `report.short_path`, used by both `report` and `cli`).

## Changed wording, not behaviour

* The banner says `counterexample finder  -  v1`.
* The reproduce line prints `python judge.py check ... --only-input
  counterexample.txt`, which is the command that actually exists now.

## One scenario made honest

Suite 3's "quadratic whose inner loop is in C" asserted `TOO SLOW (PREDICTED)`.
The prediction gate needs three usable points in the growth fit, and the two
lowest rungs of the ladder sit near the start-up floor, so whether the gate fires
depends on how quiet the machine is: the same code produced `PREDICTED` on one run
and `MEASURED` on the next. The scenario now requires a labelled timing verdict
with its evidence (exit 4, and either the measured size or "this is a prediction"),
and a new scenario 4b renders the prediction's exact wording from a predicted
result, so the wording is still pinned deterministically. That is 11 timing
scenarios instead of 10.

## v1.1

- A `.env` file next to `judge.py` is now read at startup (`judgekit/dotenv.py`,
  standard library only). A real environment variable still wins over the file.
  `.env.example` is included and `.env` is gitignored. This exists because the
  Windows shell keeps `$env:...` lines in its history file, so a key typed into
  the terminal is not really private.
- The 2053 "Kth Distinct String in an Array" problem and its spec are bundled,
  with a wrong C++ solution and a correct one, as a worked example of a problem
  where the failure is not numeric.
