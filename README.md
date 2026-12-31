# counterexample finder

**Give it a problem and a solution, and it hands back the smallest input that
proves the solution wrong, plus the assumption that input disproves.**

It derives a search plan from the problem's own constraints, hunts for an input
your code gets wrong, and shrinks that input until nothing smaller still fails.
Every accusation is checked against a brute-force oracle before it is printed. If
the code is right, a second stage runs it at the declared maximum size and tells
you whether it is too slow.

LeetCode tells you that you failed. Codeforces tells you that you failed test 7.
Neither shows you the input, because the test data is the product. This does.

![the workbench: a real LeetCode submission, the minimised counterexample it fails on, expected against got](docs/screenshots/03-workbench-result.png)

A Python CLI and a web app over the same pipeline. C++ and Python in, a plan and a
counterexample out. MIT licensed.

## Run it

### The CLI

Three commands, from the folder that contains `judge.py`:

    python judge.py problems
    python judge.py check problems/pair_sum --solution solutions/pair_sum_dups.py
    python demo.py

If `python` is not on PATH on Windows, use `py`. Forward slashes work in both
shells, so every command here is copy-paste either way.

The second command prints a search plan, every test it ran, and then:

    ------------------------------------------------------------------------
    VERDICT: WRONG ANSWER
    ------------------------------------------------------------------------
    found by : shape all_equal, seed 0  (n=5)
    minimised: 7 tokens -> 5 tokens in 3 oracle-checked evaluations

    smallest input that still breaks it:

        3 0 0 0 0

      expected: 3
      got     : 1

    what it disproves:
      3 of the 3 values are 0, and k = 0 = 0 + 0.
      So the same value pair is satisfied by 3 different (i, j) pairs: ...

    reproduce:
      python judge.py check problems/pair_sum --solution solutions/pair_sum_dups.py --only-input counterexample.txt

The minimal input is also written to `counterexample.txt`, so the printed
reproduce line works as-is.

### The web app

The site is the same pipeline on a page: paste the class you submitted, watch the
plan execute, get the minimised counterexample back with a shareable link.

```bash

# 1. the API, from the repo root (Python 3.10+)
pip install -r api/requirements.txt
python -m api.app                    # http://127.0.0.1:8000

# 2. the web app, in another terminal
cd web && npm install && npm run dev  # http://127.0.0.1:5173, proxies /api to 8000
```

For a single process that serves both:

```bash
cd web && npm install && npm run build && cd ..
python -m api.app                    # serves web/dist at http://127.0.0.1:8000
```

Deep links worth knowing: `/workbench?problem=kth_distinct&example=wrong&run=1`
opens the workbench on a bundled problem, loads the buggy example and runs it.

The landing page, the plan running, and a share page:

![the landing page](docs/screenshots/01-landing.png)

![the workbench while the plan is running](docs/screenshots/02-workbench-running.png)

![a share page for a finished result](docs/screenshots/05-share.png)

### What you need

| | |
| --- | --- |
| the CLI | Python 3.9 or newer, nothing to install |
| the API | Python 3.10 or newer, `pip install -r api/requirements.txt` |
| the web app | Node 18 or newer, `npm install` |
| `.cpp` solutions | `g++` on PATH (MinGW-w64 on Windows). The API's docker jail brings
its own `g++`, so a server needs none |
| running submissions on a server | Docker, or Linux with bubblewrap |

## How the pieces fit

Four pieces, and the model only touches the first three, once:

| piece | what it is | who writes it |
| --- | --- | --- |
| generator | prints a valid input, driven by a shape name and a seed | a model, from the statement |
| validator | reads an input, exits non-zero if it breaks any declared constraint | a model, from the statement |
| brute force | slow, obviously correct solution: the oracle | a model, from the statement |
| checker | compares your output to the oracle's | the harness, not per problem |

Stress testing is generate -> run both -> compare -> repeat. Every existing tool
(cfstress, testlib, a shell script) assumes you can write the first three
yourself. The student who is stuck is stuck precisely because they cannot. So a
model writes those three files from the statement and then stops being involved:
finding the counterexample is deterministic search, which is why it is cheap and
why the same input comes back every time.

The brute force is the oracle, and everything here trusts it over the solution
under test: a disagreement means the solution is wrong, never the oracle. That is
why the oracle has to answer the official samples correctly before it is allowed
to judge anything - see [the self-check](#the-self-check-which-is-the-part-that-decides-whether-this-is-trustworthy).

Two stages, in this order, and the second one only runs when the first finds
nothing:

1. **correctness.** Generate inputs from the declared constraints, validate
   them, compare your solution against the brute force, and at the first
   disagreement shrink the input while the disagreement survives.
2. **timing.** The oracle is the slow one, so it cannot come to the sizes where
   slowness shows. This stage runs your solution alone, at sizes up to the
   declared maximum, and measures it. No oracle, no expected answer, nothing
   compared - and it never says "wrong".

## The five commands

    python judge.py check  TARGET --solution FILE     search, then time
    python judge.py assets SPEC   --out DIR           statement -> checked suite
    python judge.py timing TARGET --solution FILE     the timing stage alone
    python judge.py plan   TARGET                     the plan, before any run
    python judge.py problems                          what is bundled

`TARGET` is either a problem folder (`meta.json`, `gen.py`, `validator.py`,
`brute.py`) or a spec folder (`statement.md` plus samples). `check` takes both:
given a spec it writes the assets, self-checks them, and then runs both stages on
the result. That is why "statement in, counterexample out" is one command:

    python judge.py check specs/pair_sum --stub stubs/pair_sum --solution solutions/pair_sum_dups.py

`timing` and `plan` take a prepared problem only, and say so if you hand them a
statement.

Useful flags on `check`: `--only-input FILE` (judge one input, no search),
`--no-minimise`, `--no-timing`, `--timing-limit-ms`, `--timing-full`,
`--max-tests`, `--json`, `--quiet`, `--keep-temp`. On `assets`: `--force`,
`--attempts`, `--json`.

## Submitting your LeetCode code as it is

LeetCode's editor gives you a class and nothing else:

```cpp
class Solution {
public:
    string kthDistinct(vector<string>& arr, int k) {
        ...
    }
};
```

No `main`, no stdin. Before this build you had to write the wrapper yourself
before the tool would run the file, and a wrapper you write by hand is the one
piece of the experiment that is not your solution. Now the tool writes it:

    python judge.py check problems/kth_distinct --solution solutions/kth_distinct_class_only.cpp

    solution: solutions/kth_distinct_class_only.cpp   [c++]
    entry   : no main() in the file - generated a wrapper around Solution::kthDistinct
    wrapper : reads stdin as token 0 = the count, token 1 -> k, n values from token 2 -> arr

The report says it generated a wrapper and names the function it called, so
nothing about the run is hidden. The wrapper is written inside the run's temp
directory, never next to your file, and it is deleted with the temp directory;
`--keep-temp` leaves it there if you want to read it. `--json` carries the same
facts under `"wrapper"`.

**What counts as already a program, and is left untouched:** a C++ file with a
`main`, and a Python file that does anything at module level - calls `main()`,
has an `if __name__ == "__main__"` block, or runs any top-level statement that is
not an import, a def or a class. Those files are run exactly as v1 ran them.

**What gets wrapped:** `class Solution` with one public method, in C++ or Python,
and the plain-function Python form (`def kthDistinct(arr, k):` with no class).

| the parameter | read from the input as |
| --- | --- |
| `int`, `long long`, `short`, `size_t` | one token, parsed as an integer |
| `string` | one token, as it stands |
| `bool` | `1`, `true` or `True` |
| `double`, `float` | one token, parsed as a number |
| `vector<int>`, `vector<long long>`, `vector<string>`, `vector<bool>`, `vector<double>` | `n` tokens from the list start |
| `vector<vector<int>>`, `vector<vector<long long>>`, `vector<vector<string>>` | the rows and columns the format declares, then the cells |

`const` and `&` on any of those are fine, since the wrapper passes a local
variable. A `vector` parameter is filled from `format.list_start` and its length
comes from `format.count_token`; a nested vector needs `format.matrix`. The
layout is read from `meta.json`, and it can say any of these:

    {"count_token": 0, "list_start": 1}                          a count, then that many values
    {"count_token": 0, "scalar_tokens": [1], "list_start": 2}     a count, a scalar, then values
    {"matrix": {"rows_token": 0, "cols_token": 1, "start": 2}}    rows and columns, then cells
    {"matrix": {"rows_token": 0, "cols": 2, "start": 1}}          a row count, then fixed-width rows
    {"matrix": {"rest": true, "cols": 2, "start": 1}}             a count, then fixed-width rows
                                                                 running to the end of the input

`problems/row_sums` is the two-count example, with a `vector<vector<int>>`
parameter and a `vector<long long>` return. `problems/star_graph` is the `rest`
example: `n`, then `n - 1` lines of two nodes each, where the first token counts
nodes and not edges, so no count token in the input is the row count.

    wrapper : reads stdin as token 0 = the count, rows of 2 value(s) from token 1 to the end -> edges

**When `meta.json` declares no `format` at all**, the wrapper derives one from the
problem's official samples (`samples.json`, or `samples/*.in`). It is not a guess:
`judgekit/inputformat.py` offers only the layouts the samples' own lines and
counts support, keeps the ones that consume every sample exactly, and returns one
only when exactly one reading is left. When two readings survive, it refuses
rather than picking one, and says which two. When it does derive a layout, the
report says so under the wrapper line:

    wrapper : reads stdin as token 0 = the count, rows of 2 value(s) from token 1 to the end -> edges
              meta.json declares no `format`, so this layout was derived from the 3 official
              sample(s): the first line holds a count, then rows of 2 to the end of the input.

A format that *is* declared and does not fit the signature is not overridden: the
refusal below names the disagreement, because the author said something and it is
worth knowing it was not honoured.

The return value is printed the way the answer check compares it: one token per
value, space separated, nested vectors one row per line. A `double` is
printed as the shortest text that reads back as the same number, which is what
`print(x)` does in Python. A `bool` is printed as `true`/`false` unless the
problem says otherwise - a problem whose brute force prints `True` declares it:

    "answer": {"check": "tokens", "true_word": "True", "false_word": "False"}

**What is refused, and why that matters.** A wrapper that reads the input wrong
would accuse a correct solution, so anything it cannot map exactly is refused by
name, with exit 2 and no traceback:

| the file | the refusal |
| --- | --- |
| no main and no class Solution | "has no main() and no `class Solution`, so there is nothing to call" |
| class Solution with no public method | "has no public method returning the answer" |
| two public methods that both fit | "has 2 public methods that all fit this problem's input (a, b), so this build will not guess" |
| TreeNode, ListNode, any pointer | "parameter `TreeNode* root` has a type this build cannot build from an input of tokens" |
| a multi_test problem (several cases in one file) | "one call to a method does not map onto that" |
| two list parameters, or a list where the format declares none | named, with what the format does declare |
| a scalar count that disagrees with format.scalar_tokens | "the method takes 2 scalar parameter(s) but meta.json's format declares 1" |
| a nested vector with no format.matrix | "is a vector<vector<...>> but meta.json's format describes a flat list" |
| no `format` at all, and the samples do not settle one | the message above, then "The N official sample input(s) do not settle one either: ..." |
| a Python file whose only function is `def main()` and never calls it | "defines main() but never calls it" |

Python annotations are used when they are there: `List[int]`, `List[str]`,
`List[List[int]]`, `List[List[str]]`, `int`, `str`, `float`, `bool`. Without an
annotation there is nothing to read, so the tool follows one convention and
prints it in the report rather than deciding quietly:

    no type annotation on `arr`, `k`, so `arr` is read as the list and the rest
    as scalars in input order; annotate them to remove the guess

LeetCode's own Python template always has annotations, so the annotated path is
the normal one. Java is not supported: `.java` is refused, not guessed at.

## The search plan is derived from the constraints, not typed out

`meta.json` declares the bounds. `judgekit/search.py` reads them and decides which
shapes are worth running, and why. For `problems/pair_sum`:

    search plan (derived from the limits above, in this order):
       1. random_tiny    x8  n <= 4, small values: the cheapest place for a logic bug to show itself
       2. min_n          x2  n at its declared minimum (1): degenerate sizes are the first thing
                             most solutions get wrong
       3. all_negative   x2  values at the declared minimum (-2000000000): ...
       4. all_equal      x2  every element identical: ...
       5. extreme_values x1  2 * max|value| = 4000000000 > 2^31-1: ...
       6. random_small   x4  n <= 12, wider value range than random_tiny
       7. sorted_asc     x1  already sorted: ...
       8. sorted_desc    x1  reverse sorted: ...
       9. random_medium  x2  n up to 200: ...
      10. max_n          x1  n = 400, the largest input the brute-force oracle can still check

Every line is a claim about a constraint that is actually in `meta.json`. Lower
the value bound and the overflow shape disappears on its own; add a `t` and the
multi-test shape appears. Search stops at the first disagreement, then the
minimiser takes over: delete chunks of the input, push individual values towards
0, keep any candidate that still disagrees. Every candidate goes through the
validator first, so a malformed shrink cannot fake a failure.

## The self-check, which is the part that decides whether this is trustworthy

A generated suite is never used to judge a solution until it has answered the
official samples. Seven rules, in this order:

1. every generated file compiles
2. `meta.json` loads and declares a usable size bound
3. `meta.json`'s `format` **consumes every official sample exactly**: every token
   read once, and the last one read last
4. the validator accepts **every official sample input**
5. the brute force reproduces **every official sample answer**
6. for every shape the search plan will ask for, the generator produces an input
   the validator accepts **and** the brute force answers inside its time limit
7. if the model wrote `explain.py`, it runs on one sample without crashing

Rules 4 and 5 are the ones that matter for correctness: a brute force that
disagrees with the official samples is a wrong oracle, and a wrong oracle accuses
correct solutions. Rule 6 is what stops a generator from emitting `n=0` and having
the validator throw every single test away.

Rule 3 is what stops a suite from being accepted, cached, and then failing at the
first pasted solution. `format` is what the wrapper reads to fill a method's
parameters, and a suite without one can only judge a program that reads stdin. The
check runs the same arithmetic the wrapper does, on the samples, and the failure
says what did not add up:

    FAILED meta.json's format binds every official sample: sample 1 (samples.json #1)
    is 7 token(s) in 4 line(s) (1, 2, 2, 2): 2 token(s) after the last one the format
    uses (token 4): 4 2. The declared format reads token 0 = the count, the values
    from token 1.

On failure the failing checks go back to the model with the observed values, and
after `--attempts N` (default 3) failures it refuses, exits 3, and writes nothing:

    ========================================================================
    REFUSED: no usable test suite
    ========================================================================
    reason   : the model never produced a usable suite in 3 attempt(s): ...
               attempt 1: 1 of 20 checks failed (sample 2 answered by brute.py)
               attempt 2: 1 of 20 checks failed (sample 2 answered by brute.py)
               attempt 3: 1 of 20 checks failed (sample 2 answered by brute.py)
    kept     : refused/pair_sum/attempt-3  (the model's last reply, for inspection)

    Nothing was written to a problem folder. A suite whose brute force
    disagrees with the official samples would accuse correct solutions, so
    this refuses instead of handing one back.

## The timing stage

    python judge.py timing problems/pair_sum --solution solutions/pair_sum_quadratic.py

* Sizes come from `limits.n.max`, not from a number in the code: six rungs, two
  close together at the bottom, then four times apart, ending at the declared
  maximum.
* One throwaway run at the smallest legal input measures the start-up floor, and
  that is printed and subtracted before fitting.
* A run over the limit ends the ladder; larger sizes after a timeout would only
  waste time.
* At most `--timing-points` runs (default 6), each killed at `--timing-limit-ms`
  (default: the problem's own `time_limit_ms`).
* Every input is generated by the problem's own `gen.py` and passes its
  `validator.py` first.

    limit    : 2000 ms per run (--timing-limit-ms)
       n                time
       776             26 ms
       3104           252 ms
       12416         2001 ms   KILLED at the 2000 ms limit

    growth   : t ~ n^2.00 over 2 point(s), n = 776 .. 3104  (two points: a line through two dots, weak)

    VERDICT: TOO SLOW (MEASURED) - killed at the 2000 ms limit on a legal
             input of n = 12416, inside the declared maximum of 200000.
             This is a timing verdict, not a wrong-answer verdict: the
             answer at these sizes was never checked.

The prediction is deliberately hard to trigger: three points in the fit, an
exponent of at least 1.4, the same story between the last two points, and a
predicted time at least four times the limit. `--timing-full` forces the maximum
to be measured anyway. Because the two lowest rungs sit near the start-up floor,
whether the gate fires at all depends on how quiet the machine is - which is why
the verdict says which of the two it is, every time.

Skipped is not cleared. A maximum below 2000, a generator that cannot produce a
legal large input, or `--no-timing` all print `TIMING NOT MEASURED` and say so in
as many words.

## The verdicts, and the exit codes

Every verdict and every exit code lives in `judgekit/verdict.py`. Nothing else
invents one.

| verdict | what was established | exit |
| --- | --- | --- |
| `WRONG ANSWER` | the output disagreed with the oracle on a valid input | 1 |
| `RUNTIME ERROR` | it crashed on a valid input | 1 |
| `TIME LIMIT EXCEEDED` | it produced nothing inside the per-test limit, during the search | 1 |
| `OUTPUT LIMIT EXCEEDED` | it flooded stdout | 1 |
| `NO COUNTEREXAMPLE FOUND` | every generated test agreed with the oracle; evidence, not proof | 0, then the timing stage |
| `TIMING OK` | it finished the declared maximum inside the limit. Measured | 0 |
| `TOO SLOW (MEASURED)` | a run on a legal input at or below the declared maximum was killed at the limit | 4 |
| `TOO SLOW (PREDICTED)` | no run went over the limit; the growth fit says the maximum is out of reach, so that run was skipped | 4 |
| `DID NOT COMPLETE` | it crashed on a large input, so there was nothing to time | 5 |
| `TIMING NOT MEASURED` | the stage was skipped, with the reason printed | 0 |
| `REFUSED` | no usable suite was produced; nothing was written | 3 |

Bad invocation or a bad path is exit 2. Exit 1 means a counterexample was found
and only that: the timing stage never produces it, because timing never produces
a wrong-answer verdict.

## The spec format

A spec is the problem as you have it, before any assets exist. Nothing in it is
ever executed.

    specs/pair_sum/
        statement.md        the problem statement, pasted or typed, in Markdown
        samples/            official samples, one pair per case
            01.in
            01.out
        samples.json        OR this instead of samples/:
                            [{"input": "...", "output": "..."}]

* `statement.md` is required and must not be empty. Everything in it goes to the
  model verbatim, so paste the whole statement including its constraints.
* Samples are required: at least one. `samples/` uses matching `.in` and `.out`
  files, sorted by name; `samples.json` wins if both exist.
* Without samples there is no way to check the generated suite, and an unchecked
  suite can accuse a correct solution. A spec with no samples is refused before
  the model is called.
* The folder name becomes the problem name and the default output directory
  (`specs/pair_sum` -> `problems/pair_sum`).

Bundled: `pair_sum`, `max_subarray`, `count_distinct` (multi-test, `samples.json`).

## The asset contract

`python judge.py assets SPEC --out DIR` writes, only after every check passes:

    DIR/meta.json               the constraints the model inferred
    DIR/gen.py                  the generator
    DIR/validator.py            the validator
    DIR/brute.py                the brute-force oracle
    DIR/shrink.py               optional, only if the model wrote one
    DIR/explain.py              optional, only if the model wrote one
    DIR/statement.md            a copy of the statement it worked from
    DIR/samples.json            the samples it was checked against
    DIR/generated/manifest.json which provider, which attempt, every check, notes

The model returns ONE JSON object, with code as strings inside it:

    {
      "meta": {
        "name": "Pairs with sum k",
        "limits": {"n": {"min": 1, "max": 200000},
                   "k": {"min": -4000000000, "max": 4000000000},
                   "a_i": {"min": -2000000000, "max": 2000000000}},
        "format": {"count_token": 0, "list_start": 2, "scalar_tokens": [1]},
        "oracle_max_n": 400,
        "answer": {"check": "tokens"},
        "multi_test": false,
        "time_limit_ms": 2000,
        "oracle_time_limit_ms": 8000
      },
      "gen_py": "...", "validator_py": "...", "brute_py": "...",
      "shrink_py": "optional", "explain_py": "optional",
      "notes": "optional, one or two sentences on what it assumed"
    }

`limits` uses the keys the statement actually has: `n` for the size, `t` for the
test-case count, `a_i` for the value range, one key per extra scalar. Every entry
needs an integer `min` and `max` with `min <= max`, and `n` is mandatory because
the plan needs a size bound. `answer.check` is `tokens` (exact,
whitespace-normalised) or `float` (with `epsilon`).

`format` is required, and the prompt says so in those words. It is the layout the
wrapper reads to fill a pasted method's parameters, and a reply without one is
rejected by name (`meta.format is missing`) before any of its code runs. The
prompt lists the five layouts, says to use `cols` when the input never states a
row's width and `rest: true` when the rows run to the end, and warns that the
format has to consume every token of every sample exactly. A `multi_test` problem
is the one exception in what is *checked*: its input holds several cases, so no
method call maps onto it and all the harness reads from `format` there is
`count_token`, which labels the run.

The programs are ordinary programs:

    gen.py --shape S --seed N --n-cap C    one input on stdout, "SIZE <label>" on stderr
    validator.py                           one input on stdin; exit 0 valid, non-zero invalid
    brute.py                               one input on stdin, answer on stdout
    shrink.py                              {"input": text} on stdin, JSON array of candidates
    explain.py                             counterexample JSON on stdin, prose on stdout

The generator must answer every shape name the plan can derive from its own
limits. The prompt lists them, and that list is generated from the same table the
plan is built from (`judgekit/search.py`), so the two cannot drift apart.

### What is rejected, and with what message

Parsing happens before any generated code runs. The reply is accepted as bare
JSON, as one fenced block, or as JSON with prose before or after it (a truncated
object is still refused). `compile()` is used, never `exec()`.

| the reply | what happens |
| --- | --- |
| prose, not JSON at all | `the reply is not JSON (...)`, plus the first 400 characters |
| a JSON list instead of an object | `the reply is a JSON list, not an object` |
| missing `gen_py` / `validator_py` / `brute_py` / `meta` | `the reply is missing brute_py` |
| a code field that is not a string, or is empty | `gen_py must be a string of Python source` |
| code that will not parse | `gen_py does not compile: SyntaxError at line 7: ...` |
| `limits` empty, or a key without min/max | named field by field |
| `min > max`, missing `n`, negative `n.min` | `meta.limits.n has min 10 > max 5` |
| `answer.check` that is neither `tokens` nor `float` | `meta.answer.check is 'exact'; use "tokens" or "float"` |
| no `format`, or one that cannot be read | `meta.format is missing. ... Declare one of: ...`, or `meta.format cannot be used: ...` |

A rejection is not fatal: the message goes back to the model as feedback and the
attempt budget is spent on a retry.

## How to add a problem

There are two ways in, and neither needs a change to the engine.

**Write the folder by hand.** Copy `problems/pair_sum` and replace the files:

    problems/my_problem/
        meta.json        the constraints, the input format, the answer check
        gen.py           --shape S --seed N --n-cap C  -> one input on stdout
        validator.py     reads an input, exits non-zero if it breaks a constraint
        brute.py         the oracle: slow, obviously correct
        shrink.py        optional: problem-specific shrinking
        explain.py       optional: the prose under "what it disproves"
        statement.md     optional here; specs/<name>/statement.md is read first

`meta.json` is what everything else is derived from, so start there. `limits.n` is
mandatory (`min` and `max`); every other key is a constraint the statement
actually has. The plan, the shrinker and the timing ladder all read those
numbers, so a tighter bound buys a shorter search for free.

Look before you run:

    python judge.py plan   problems/my_problem
    python judge.py check  problems/my_problem --solution solutions/my_wrong.py
    python judge.py timing problems/my_problem --solution solutions/my_slow.py

`plan` prints the shapes those limits imply and why each one is worth running. If
a shape you expected is missing, the bound that would have produced it is the
thing to look at.

**Let the model write it from the statement.** Put the statement and its official
samples in a spec folder, then generate and self-check the suite:

    specs/my_problem/statement.md
    specs/my_problem/samples/01.in  01.out  02.in  02.out

    python judge.py assets specs/my_problem --out problems/my_problem --provider gemini --attempts 3

Nothing is written unless every rule in
[the self-check](#the-self-check-which-is-the-part-that-decides-whether-this-is-trustworthy)
passes, and `problems/my_problem/generated/manifest.json` records which attempt was
accepted and what was checked. Read it before trusting the result. With no key,
`--provider stub --stub DIR` replays a recorded reply instead.

**The site picks it up on restart.** `api/catalog.py` lists every folder under
`problems/` that has a `meta.json`, so a new problem appears in the workbench with
no code change. Its statement comes from `specs/<name>/statement.md` when that
exists, and from `problems/<name>/statement.md` otherwise.

If the problem should stay honest, add a scenario to `demo.py` as well. That is
where the claims in this README are checked.

## Bring your own problem

The six bundled problems are not the only thing the workbench can judge. Paste a
statement, add a sample or two, and the same model-backed path the CLI uses
writes the test suite for it:

    workbench -> "+ new" in the problems column -> paste -> Generate problem

![the new-problem form: the statement, its samples, and the caps under the button](docs/screenshots/06-new-problem.png)

What happens, in this order, with nothing hidden behind a spinner:

1. **The statement and every sample are hashed.** If that hash is already on
   disk, the suite is served from the cache: no model call, no cost, the same
   problem id. The same problem submitted twice is generated once.
2. **The model writes the suite** - `gen.py`, `validator.py`, `brute.py`,
   `meta.json`, and optionally `shrink.py` and `explain.py` - exactly as
   `judge.py assets` does, under the same contract and the same three attempts.
3. **The seven-rule self-check runs**, live, rule by rule, against your samples. A
   suite whose brute force disagrees with your sample answers is refused, and the
   reason is shown instead of a problem.
4. **Only an accepted suite is cached**, at `<JUDGE_CUSTOM_DIR>/<hash>/problem/`,
   outside the repo and outside git. The problem then appears in the workbench
   like a bundled one: pick it, paste a solution, run.

![generation in progress: attempt 1, each self-check rule as it is decided](docs/screenshots/07-generating.png)

![the wrong class-only Kth Distinct solution, judged against a problem made from a paste](docs/screenshots/08-custom-counterexample.png)

The workbench shows what the pipeline decided and nothing else: `attempt 1 of 3`,
then one line per rule (`gen.py compiles`, `sample 1 answered by brute.py`,
`gen.py all_equal (seed 0)`), then either `self-check passed: 18 of 18 rules` or
the failures that stopped it.

### What it costs, and the caps

One model call per attempt, three attempts maximum, and only for a statement that
has never been seen before. The cache is the cost control that matters: the same
problem, submitted again by anyone, costs nothing and never reaches the model.

| cap | default | variable |
| --- | --- | --- |
| new problems per client per hour | 5 | `JUDGE_CUSTOM_PER_HOUR` |
| new problems per day, all clients | 20 | `JUDGE_CUSTOM_PER_DAY` |
| statement | 8000 bytes | `JUDGE_CUSTOM_STATEMENT_BYTES` |
| samples per problem | 6 | `JUDGE_CUSTOM_SAMPLES` |
| bytes per sample | 20000 | `JUDGE_CUSTOM_SAMPLE_BYTES` |
| attempts | 3 | `JUDGE_CUSTOM_ATTEMPTS` |
| generations in flight | 3 | `JUDGE_CUSTOM_PENDING` |

The numbers are printed under the form and returned by `GET /api/custom/limits`,
so nobody has to read this table to find out why a request was refused. A cache
hit counts against no cap. The daily counter survives a restart (`usage.json`,
next to the cache), so restarting the API is not a way to spend past the cap.

### No key, no spend, no pretending

With `JUDGE_PROVIDER=gemini` and no `GEMINI_API_KEY`, `POST /api/custom/problems`
answers **422 `statement_not_enabled`** with a message naming the missing
variable, and the form shows that message and disables the button instead of
offering a dead one. There is no stub fallback: a stub that answered anyway would
hand back a suite for a different problem, and the workbench would then judge
your solution against test data that has nothing to do with your statement.

`JUDGE_PROVIDER=stub JUDGE_STUB_DIR=<folder>` is the one way to run this flow on
recorded replies (the tests below do). It is explicit, and the form says so under
the button.

### The endpoints

| | |
| --- | --- |
| `GET /api/custom/limits` | can this server build a suite, at which caps, and how much of today's cap is spent |
| `POST /api/custom/problems` | `{statement, samples: [{input, output}]}` -> `201 {id, status, cache, problem, poll}` |
| `GET /api/custom/problems/{id}?after=N` | that generation's steps since N, then the problem |

A generation's steps are `queued`, `provider`, `stage`, `attempt`, `check` (one
per self-check rule, with `ok` and `detail`), `accepted`, `reply_rejected`,
`ready`, `refused` or `error`. A refusal carries the message and the attempt
history, so a failed generation is readable rather than mysterious.

| refusal | status | when |
| --- | --- | --- |
| `statement_not_enabled` | 422 | no key, no stub folder, or an unknown `JUDGE_PROVIDER` |
| `bad_request` | 400 | empty statement, no samples, a sample with no input or output |
| `statement_too_large`, `too_many_samples`, `sample_too_large` | 413 | over a size cap, with both numbers in the message |
| `rate_limited` | 429 | this client's hourly cap, `Retry-After` set |
| `daily_limit` | 429 | the global daily cap |
| `busy` | 429 | a generation is already running and the queue is full |

### What a generated suite is, and what it is not

It is checked against **your samples only**. A bug the generated brute force
shares with your solution stays invisible, exactly as with `judge.py assets` -
the warning is in the cache entry's `record.json` next to the checks that ran.

The generated scripts (`gen.py`, `validator.py`, `brute.py`) are model-written and
run on the host, outside the jail: the sandbox covers the submitted solution, not
the harness. That is the same trust model as the CLI, and it is the sharp edge of
this feature on a public deployment - run it where the statements are yours, or
keep it behind auth.

## Wiring in Gemini with your own key

**No key ships with this, and the test suite makes no paid API calls.** The live
adapter is unverified against a real key, so expect to debug the first live call.
Generation tests use recorded replies through the stub provider; retry tests mock
Gemini's HTTP responses.

1. Get a key from Google AI Studio. Put it in a file called `.env` next to
   `judge.py`, which is read automatically and is gitignored. The API reads the
   same project-root `.env` with either `python -m api.app` or
   `uvicorn api.app:app`; real environment variables still win over the file.

       GEMINI_API_KEY=your-key
       JUDGE_MODEL=gemini-3.8-flash

   `.env.example` is there to copy. A real environment variable always wins over
   the file, so this also works if you prefer the shell:

       $env:GEMINI_API_KEY="your-key"          Windows, current window only
       setx GEMINI_API_KEY "your-key"          Windows, new terminals after
       export GEMINI_API_KEY=your-key          macOS / Linux

2. Run one problem with the real provider:

       python judge.py assets specs/pair_sum --out problems/pair_sum_gen --provider gemini --attempts 3

3. Read `problems/pair_sum_gen/generated/manifest.json` before trusting it: it
   records the provider, the accepted attempt and every check that ran.

`JUDGE_MODEL` overrides the model name (default `gemini-3.8-flash`). The request
is one `POST` to `.../v1beta/models/<model>:generateContent` with
`x-goog-api-key`, `temperature: 0.2` and `responseMimeType: application/json`,
through `urllib` from the standard library. A suite build permits up to three
model attempts; transient 429/5xx or network/timeout failures get up to three
upstream tries within the provider timeout. If `gemini-3.8-flash` is unavailable
on your key's tier, `gemini-3.5-flash-lite` is a cheaper alternative.

### The stub provider (what the generation tests run on)

`--provider stub --stub DIR` replays recorded replies. No network, no key, no
spend.

    stubs/pair_sum/attempt1/          a reply assembled from real files:
        meta.json  gen.py  validator.py  brute.py  shrink.py?  explain.py?  notes.txt?
    stubs/malformed_json/attempt1.txt a raw reply returned verbatim

Attempt N uses `attemptN` if it exists, else the highest attempt below N, else the
lowest available. Bundled: `pair_sum`, `max_subarray`, `count_distinct` (good),
plus `broken_brute`, `broken_then_fixed`, `malformed_json`, `missing_brute`,
`syntax_error`, `bad_meta`.

## The demo

    python demo.py                 the story, then every suite (48 scenarios)
    python demo.py --suite story   only the story (5 acts)
    python demo.py --suite 1       only the correctness suite (7)
    python demo.py --suite 2       only the generated-assets suite (14)
    python demo.py --suite 3       only the timing suite (11)
    python demo.py --suite 4       only the submission-shape suite (11)

It runs the real CLI in a subprocess for every scenario, checks the exit code and
the words printed, writes `demo-transcript.txt`, and exits 0 only if everything
behaved. The only thing faked is the model: the stub replays recorded replies.

The story is the tour: a statement and its samples go in and a checked suite comes
out; that suite convicts the duplicate two-pointer on `3 0 0 0 0`; the correct
solution is cleared and timed at the declared maximum; the quadratic is caught by
the timing stage because no correctness test can see it; and a wrong brute force
is refused rather than shipped.

Scenario 5 of suite 1 and scenario 6 of suite 2 are the trust pair: a broken
generator cannot make a correct solution look wrong, because the validator
rejects its output first, and a wrong brute force cannot reach a problem folder at
all, because the official samples catch it.

Suite 4 is the submission adapter, and its first two scenarios are the ones that
matter: a real class-only LeetCode submission and the same logic with a
hand-written `main` must both come back with `2 1 qszd tioc`. Same counterexample,
same words, with and without the wrapper.

## The tests

    python -m unittest discover -s tests -v      # 30 tests, no Docker needed

`demo.py` runs the CLI in subprocesses; these run the parts a subprocess cannot
reach. `tests/test_sandbox_paths.py` builds the docker argv for a Windows run
directory, a POSIX one and one with a space, and asserts the same three things
each time: the mount is `-v <host>:/work`, the working directory is `/work`, and
no host path appears anywhere in the command the container is given. It also
checks that a host path the container could not see is refused by name, that the
generated wrapper names its source relatively, that `bwrap` still runs the whole
pipeline, and - through `tests/fake_docker.py`, which applies the mount and maps
the container's paths back - that a class-only submission compiles and runs.

## The web app, in depth

Nothing about the search, the minimisation, the timing stage or the verdicts is
reimplemented on the web side. `api/service.py` calls
`judgekit.engine.run_check(...)`, the same function `judge.py check` calls, and the
report text the site shows is the CLI's own output replayed through
`judgekit/console.py`. If the two ever disagree, that is a bug with one cause.

What follows is the part that only matters once the tool is on a server.

### Where a submission runs

The CLI's sandbox is a wall-clock limit, an output cap and a temp directory, and
its own docstring says that is not a container. On the internet the code comes
from strangers, so the API adds a real one (`judgekit/sandbox.py`), chosen by
`JUDGE_SANDBOX`:

| backend | what it gives | when |
| --- | --- | --- |
| `docker` | one container per run: `--network none`, read-only root, tmpfs `/tmp`, 512 MB, 1 CPU, 64 pids, all capabilities dropped, `--rm` | the deployment path |
| `bwrap` | bubblewrap: user + network namespace, read-only root, private `/tmp` | Linux without a Docker daemon |
| `local` | nothing. Exactly the CLI's behaviour | only when `JUDGE_ALLOW_UNSANDBOXED=1` |
| `auto` (default) | docker, else bwrap, else refuse | development |

The `docker` backend mounts the run directory at one fixed path, `/work`, and
that is the only directory the container sees. Every path in the command is
translated before it goes in - the submission, the generated wrapper, the
compiled binary, the interpreter - and the host path itself appears once, in the
`-v` argument, which is the one place the Docker client wants one. Nothing in the
container's view depends on where the host keeps the run directory, which is why
the same code works when that directory is `D:\Falsify\api\var\runs\r_abc`.

The first version of this backend did not do that: it also used the run directory
as the container's working directory and as the mount destination, so on Docker
Desktop for Windows every run died with

    the working directory 'D:\Falsify\api\var\runs\r_x' is invalid,
    it needs to be an absolute path

and a class-only submission had a second wall behind it, because the generated
wrapper included its source by absolute host path.

What is still unproven here: that a container starts. The machine this was built
on has no Docker daemon, so no `docker run` was ever executed. What is tested
instead, with no daemon: the argv (`tests/`, 30 tests) and, through a stand-in
that applies the one mount and runs the command with the container's paths mapped
back to the host, a real class-only C++ submission compiling and running. The
`bwrap` backend was exercised for real, end to end, on the same pipeline. On a
Docker host, check that `/api/health` reports `docker` before you trust a run.

If no jail is available the API **refuses to execute**: `POST /api/runs` answers
503 `sandbox_unavailable`, `/api/health` reports `ready:false` with the reason,
and the workbench disables Run and says why. There is no fallback to running
untrusted code on the host.

A run also gets a wall-clock budget (`JUDGE_RUN_BUDGET_S`, default 90 s). A run
that hits it is reported as **did not finish**, never as a pass.

Caps, all settable by environment variable: code 64 KiB, 60 tests, 5000 ms per
test, 20 runs per hour per IP, 240 requests per minute, 2 concurrent runs with a
queue of 8, finished results kept 24 hours. Generating a problem from a pasted
statement has its own caps, and they are the ones that bound spending: 5 new
problems per client per hour, 20 per day, an 8000-byte statement, 6 samples, and
one generation at a time - see [the caps table](#what-it-costs-and-the-caps). The client never sends a path: a run
names a problem id that must be in the server's own catalog, and bundled example
solutions are looked up by name from `solutions/`.

### Endpoints

| | |
| --- | --- |
| `GET /api/health` | what this server can do, asked by trying to create the jail |
| `GET /api/problems` | bundled problems with statements and samples |
| `GET /api/problems/{id}/examples` | the bundled example solutions for one problem |
| `GET /api/custom/limits` | the suite builder's caps, usage, and why it is off if it is |
| `POST /api/custom/problems` | statement + samples -> a generated problem (see [above](#bring-your-own-problem)) |
| `GET /api/custom/problems/{id}?after=N` | that generation's progress, then the problem |
| `POST /api/runs` | `{problem_id, language: "cpp"\|"python", code, options}` |
| `GET /api/runs/{id}?after=N` | status plus the events since sequence N |
| `GET /api/results/{slug}` | a finished result, for its permalink |
| `GET /r/{slug}` | the share page |

A run's events are the pipeline's own steps: `sandbox`, `start`, `plan`,
`search_start`, `attempt` (one per test), `minimising`, `minimise_step`,
`timing_start`, `timing`, `finished`.

### Deploying

**web → Vercel.** Root directory `web`. `vercel.json` is included. Set
`VITE_API_BASE` to the API origin (no trailing slash); with it empty the site
expects the API to serve it from the same origin.

**api → a host with Docker.** Build both images:

```bash
docker build -f api/Dockerfile.sandbox -t counterexample-judge:1.2 .
docker build -f api/Dockerfile -t counterexample-api .
docker run -p 8000:8000 -v /var/run/docker.sock:/var/run/docker.sock \
       -v counterexample-runs:/data counterexample-api
```

Mounting the daemon socket is what lets the API start a container per run. That
is a real privilege: anything that can reach the socket can start any container.
Keep the API private behind the site, and do not expose it to the open internet
without thinking about that.

`render.yaml` is included and describes the same service, but Render's managed
runtime does not expose a Docker socket, so on Render the honest options are
`JUDGE_SANDBOX=bwrap` (if the platform allows user namespaces) or a host that
gives you Docker. If neither works, the service refuses every run and says so in
`/api/health` - the intended failure, not a silent one.

Environment variables, api only:

| variable | default | meaning |
| --- | --- | --- |
| `JUDGE_SANDBOX` | `auto` | `docker`, `bwrap`, `local`, `auto` |
| `JUDGE_SANDBOX_IMAGE` | `counterexample-judge:1.2` | the image a run starts |
| `JUDGE_RUNS_DIR` | `api/var/runs` | where run directories and permalinks live |
| `JUDGE_CORS_ORIGINS` | localhost:5173 | comma separated, the web origin |
| `JUDGE_RUN_BUDGET_S` | `90` | wall clock per run |
| `JUDGE_MAX_CONCURRENT` / `JUDGE_MAX_QUEUE` | `2` / `8` | width of the queue |
| `JUDGE_RUNS_PER_HOUR` | `20` | per client IP |
| `JUDGE_RUN_TTL_HOURS` | `24` | how long a share link lives |
| `GEMINI_API_KEY` + `JUDGE_PROVIDER=gemini` | unset | enables problems built from a *pasted* statement (the model writes gen/validator/brute). Off by default: it spends money per new problem. |
| `JUDGE_CUSTOM_DIR` | `~/.counterexample/custom` | the generated-suite cache. Outside the repo on purpose; mount it if the container should keep it. |
| `JUDGE_CUSTOM_PER_HOUR` / `JUDGE_CUSTOM_PER_DAY` | `5` / `20` | new problems per client per hour, and per day for everyone |
| `JUDGE_CUSTOM_STATEMENT_BYTES` / `JUDGE_CUSTOM_SAMPLES` | `8000` / `6` | the size caps on one request |
| `JUDGE_STUB_DIR` | unset | with `JUDGE_PROVIDER=stub`, the recorded replies to replay (tests only) |

## Limits

### What this build does not do

* **It cannot find a bug the brute force also has.** The oracle is the ceiling on
  everything here, and a model-written oracle is a weaker ceiling than a
  hand-written one.
* **No second fast reference solution.** The timing stage measures the candidate
  alone, so it can say "too slow" but never "too slow and also wrong".
* **No memory verdict**, no per-test accumulation: one run at a time, wall clock,
  an address-space cap on Linux/macOS only.
* **No interactive problems, no special judges, no partial scoring.**
* **The submission adapter reads a class with a method, nothing more.** A design
  problem (an object with several methods called in sequence), a `void` method
  that prints, a linked list or tree built from tokens, and Java are all refused
  rather than guessed at. So is a `multi_test` problem, where one call per input
  file does not map onto several cases.
* **The model's quality is not measured here.** Every test runs on recorded
  replies, because this must work with no key and no spend. What is proven is the
  pipeline and the checks, not how good Gemini is at writing `brute.py`.
* **A generated `explain.py` is only checked for compiling and running.** Its
  prose is not verified, and if the model omits it the verdict simply has no
  "what it disproves" section.
* **Timing does not transfer between machines.** A solution 20% under the limit
  here can be over it on a slower laptop. That is why `MEASURED` names the size
  and the limit, and why every number is printed.
* **The timing stage says nothing about whether the answer is right at those
  sizes**, and nothing about the worst case: it runs one generated input per size.
* **Windows 11 is still unproven.** The code avoids POSIX-only calls (`taskkill`
  instead of `killpg`, `setx` instead of `export`) but has only been run on Linux.

### The CLI's sandbox, and what it does not do

It does: a wall-clock limit per run that kills the whole process group, a cap on
stdout, a fresh working directory per run, a stripped environment (no API keys),
and on Linux/macOS an address-space cap via `setrlimit`.

It does not: containerise anything, filter syscalls, block the network, or jail
the filesystem. A solution can open a socket and read anything you can read, and
nothing here stops code written to escape on purpose.

So: run your own solutions, and your friends' solutions, in it. Do not build a
public "paste your code here" service on this sandbox alone. The web app in this
repo is that service, and it does not run a submission on the host: see
[where a submission runs](#where-a-submission-runs).

### What the web app does not do

* **A pasted statement with no bundled problem** needs the model-backed suite
  builder, which costs money per run and is off unless you turn it on. The
  workbench shows the server's reason instead of pretending.
* **Java** is still unsupported (the CLI's limits are the site's limits).
* **No accounts.** Share links are unlisted, not private: anyone with the link
  sees the code and the result, and they expire after `JUDGE_RUN_TTL_HOURS`.
* **Runs are not durable across a restart** beyond the finished `result.json`
  files in `JUDGE_RUNS_DIR`.

## Layout

    judge.py                 the CLI
    demo.py                  the demo and the acceptance suites
    tests/                   the docker backend's argv, and the jail, with no daemon
    judgekit/
      cli.py                 the five commands, one target resolver, dispatch
      engine.py              one run as a stream of events, shared by the CLI and the API
      console.py             those events rendered into the report text
      verdict.py             every verdict, its wording, and its exit code
      problem.py             loads a problem folder, runs its scripts
      search.py              the shape table, the plan, the test loop
      minimise.py            greedy shrinking while the disagreement survives
      shrink.py              generic shrinker for count-then-values inputs
      runner.py              process execution: time limit, output cap, temp dir
      submission.py          the submission adapter: detect the shape, generate a wrapper
      sandbox.py             docker / bubblewrap / local, used by the API
      report.py              terminal output
      spec.py                a statement folder
      contract.py            the prompt, the reply schema, rejection
      providers.py           stub and gemini providers
      selfcheck.py           the seven rules
      assets.py              retry loop, refusal, writing the suite
      timing.py              the size ladder, the fit, the timing verdicts
      dotenv.py              a .env next to judge.py, without a dependency
    api/                     FastAPI: imports judgekit, serves the built site
    web/                     React + Vite + TypeScript
    problems/                the fixtures: pair_sum, max_subarray, count_distinct,
                             kth_distinct, tiny_pairs (n <= 300, the skip path),
                             row_sums (a matrix, for the nested-vector wrapper),
                             star_graph (a count then pairs, for `rest`)
    specs/                   statement + samples for the same problems
    stubs/                   recorded model replies, good and bad
    solutions/               correct and deliberately wrong candidate solutions
    docs/screenshots/        the images in this README

`demo-transcript.txt` and `counterexample.txt` are written by a run and are not in
the repo.

## Licence

MIT. See [LICENSE](LICENSE).
