# flaky-test-hunter

A Claude Code skill and stdlib-only Python CLI that finds flaky tests. It runs
your suite many times, classifies every test, reruns failures alone, bisects
test-order dependence down to the polluting test, and reports likely causes
with the seeds and commands needed to reproduce each failure.

- **Verdicts**: `always-pass`, `always-fail` (genuinely broken), `flaky` (with
  pass rate), `order-dependent` (fails only in some orders, passes alone).
- **Runners**: pytest first-class (JUnit XML per run, collected ids, real
  shuffling); a generic adapter for anything that writes JUnit XML: jest
  (jest-junit), go test (go-junit-report), dotnet, cargo nextest, Maven,
  RSpec and more. See `references/junit-by-language.md`.
- **Modes**: same order, shuffled, or mixed; isolation reruns; ddmin bisection;
  `--until-fail`; run and time budgets.
- **Needs**: Python 3.8+ and, for the pytest adapter, pytest in the target
  project's environment. Nothing to pip install for the tool itself.

## Quick start

```
# from your project root
python scripts/flaky.py run --mode mixed --runs 10 -- tests/

# one suspect, stop at the first failure
python scripts/flaky.py run --runs 100 --until-fail -- tests/test_api.py::test_retry

# who pollutes this test?
python scripts/flaky.py bisect --target tests/test_cfg.py::test_default
```

## `flaky.py run`

Everything after a bare `--` goes to the runner (for pytest: paths, node ids,
`-k`, `-m`, `-x`, `-p`, ...). Paths and node ids are recognised by existing on
disk and are replaced by explicit ids in shuffled runs; options are kept.
Avoid passing `-q`/`-qq` for collection (it changes pytest's listing format).

| Flag | Default | Meaning |
|---|---|---|
| `--runner pytest\|generic` | pytest | which adapter |
| `--cwd DIR` | `.` | directory to run from |
| `--python EXE` | this python | interpreter used for `python -m pytest` |
| `--runs N` | 10 | number of full runs (run budget) |
| `--mode same\|shuffle\|mixed` | same | `same`: collection order each run. `shuffle`: seeded random order each run. `mixed`: alternate (same, shuffled, same, ...) |
| `--seed S` | random | base seed. Shuffled run with index i uses `S+i`. Printed and in the JSON |
| `--engine auto\|builtin\|randomly\|random-order` | auto | how shuffled pytest runs are ordered. `auto` uses pytest-randomly (`--randomly-seed`) or pytest-random-order (`--random-order-seed`) when installed, otherwise `builtin`: our own seeded shuffle, passed as explicit node ids |
| `--until-fail` | off | stop after the first run in which anything fails (or the run errors) |
| `--max-time SECS` | none | stop starting new runs after this many seconds (at least one run always happens). Isolation reruns are limited by `--max-isolate` and `--isolation-runs`, not this |
| `--timeout SECS` | 900 | kill any single run after this long; it is recorded as a run error and excluded from the counts |
| `--isolate failing\|all\|none` | failing | which tests to rerun alone, each in a fresh process |
| `--isolation-runs K` | 3 | alone reruns per test |
| `--max-isolate N` | 25 | cap on the number of tests isolated |
| `--json` | off | print the report as JSON instead of text |
| `--all` | off | text report also lists always-pass tests |
| `--output FILE` | none | also write the rendered report to a file |
| `--keep-junit DIR` | none | copy each run's JUnit XML into DIR |
| `--quiet` | off | no per-run progress on stderr |
| `--cmd`, `--single-cmd`, `--junit-file` | | generic adapter, below |

Exit codes: `0` nothing flaky and nothing failing; `1` flaky or order-dependent
tests found; `2` usage error; `3` only always-fail tests; `4` the runner could
not produce results (collection error, no JUnit XML on every run).

### Generic adapter

```
python scripts/flaky.py run --runner generic \
  --cmd 'npx jest --ci --reporters=jest-junit' --junit-file junit.xml \
  --single-cmd 'npx jest --ci --reporters=jest-junit -t {name}' \
  --runs 10
```
- `--cmd`: shell command that writes JUnit XML. `{junit}` becomes a fresh
  per-run path (shell-quoted), `{seed}` the run's seed. `FH_JUNIT` and
  `FH_SEED` are also set in the environment.
- `--junit-file`: where the command writes if the path is fixed (globs allowed,
  e.g. `target/surefire-reports/TEST-*.xml`). Stale matches are deleted
  before each run.
- `--single-cmd`: command that runs one test; may use `{test}` (the full
  `classname::name` id), `{name}`, `{classname}` and `{junit}`. Without it,
  isolation is skipped and the report says so.
- Shuffling needs `{seed}` in `--cmd` (for example `go test -shuffle={seed}`).
- Test ids are `classname::name` from the XML.
- `bisect` needs explicit test ordering, so it is pytest-only.

## `flaky.py bisect`

```
python scripts/flaky.py bisect --target TEST [--seed S | --order-file FILE]
                               [--find polluter|setup] [--repeat K]
                               [--max-probes N] [--json] [-- pytest args]
```
`--target` is a node id or a unique substring. The failing order is the
collection order, the builtin shuffle for `--seed`, or the ids in
`--order-file` (one per line). `--find setup` searches for the tests the
target needs in order to pass. `--repeat K` counts a probe as a hit if any of
K runs hits (use for intermittent targets). Exit `1` when a minimal set is
found, `0` when the target is not order dependent or the order does not
reproduce it, `4` on runner errors. Details: `references/order-dependence-bisection.md`.

## Output

```
flaky-test-hunter 1.0.0  runner=pytest  runs=4 (4 same-order, 0 shuffled)  elapsed=8.0s  stopped: run budget reached
6 tests: 3 always-pass, 1 flaky, 1 order-dependent, 1 always-fail, 0 skipped

VERDICT          PASSED   RATE  ALONE   TEST
flaky            2/4      50%   1/2     tests/test_flaky.py::test_every_other_call
order-dependent  0/4      0%    2/2     tests/test_chain.py::test_victim
always-fail      0/4      0%    0/2     tests/test_broken.py::test_always_broken

First error per test (deduplicated):
  [1] tests/test_flaky.py::test_every_other_call
      AssertionError: unlucky call
  ...
Likely causes:
  tests/test_chain.py::test_victim
    - Test order or shared state between tests (passes alone, fails in a full run): Find the polluting test ...
Seeds:
  run 2: seed=21 failed=2 passed=4
Reproduce:
  tests/test_chain.py::test_victim
    failing run: python -m pytest -p no:randomly
    alone: python -m pytest -p no:randomly tests/test_chain.py::test_victim
    bisect: python .../flaky.py bisect --target tests/test_chain.py::test_victim
```
- **VERDICT**: a trailing `?` means *suspected*: not confirmed by isolation.
- **PASSED / RATE**: passes over full runs (skips and crashed runs excluded).
- **ALONE**: passes / reruns when run alone; `-` if not isolated.
- **First error**: the first failure message per test, clipped to three lines;
  tests with the same message (numbers and addresses ignored) are grouped.
- **Likely causes**: up to three per test from error text and test name, each
  linking into `references/flakiness-taxonomy.md`.
- **Seeds / Reproduce**: every shuffled run's seed, the exact command of the
  first failing run, a single-test command, and the bisect command for
  order-dependent tests. Re-running a seed reproduces the order exactly with
  the builtin engine.

`--json` returns the same data: `runs[]` (mode, seed, command, duration, pass
and fail counts, `order`, error), `isolation_runs[]`, `summary`, `tests[]`
(id, verdict, confidence, passes, fails, `pass_rate`, `by_order`, `alone`,
`failing_seeds`, `error`, `causes`, `repro`), `error_groups[]` and `notes[]`.

## How verdicts are decided

Over all full runs (same-order and shuffled) plus isolation reruns:

| Pattern | Verdict |
|---|---|
| never fails | always-pass |
| fails every full run, fails alone too | always-fail |
| fails every full run, passes alone | order-dependent |
| mixed results, and mixed even within same-order runs | flaky |
| mixed results, alone reruns all pass or all fail | order-dependent |
| mixed results, alone reruns mixed | flaky |
| no isolation data: stable in same-order runs, different in shuffled | order-dependent (suspected) |
| otherwise | flaky |

## Limits

- A suite is run many times: make sure that is safe (no paid APIs, shared
  databases or production services). Per-run output is not shown; use
  `--keep-junit` and the commands in the report to dig in.
- Parallel runners (xdist, Jest workers) are allowed, but order experiments are
  only meaningful single-process.
- The pytest adapter relies on `pytest --collect-only -q` and on JUnit class
  names to map results to node ids. Unusual layouts (duplicate module names,
  custom `classname` hooks) fall back to `classname::name` ids; shuffled runs
  then lose their mapping, so isolate such tests with `--runner generic`.
- Windows limits command lines to about 32,000 characters; the builtin shuffle
  refuses beyond that and asks you to narrow the selection or use a plugin.
- Killing a timed-out run kills its process tree (`taskkill /T` on Windows,
  process group elsewhere).
- JUnit XML comes from your own tests and is parsed with the standard library;
  do not point `--keep-junit` or `--junit-file` at untrusted files.

## Files

```
.claude-plugin/plugin.json                      (one level up)
SKILL.md                    skill instructions for Claude
scripts/flaky.py            CLI entry point (run, bisect)
scripts/fh_runners.py       pytest + generic adapters, process executor
scripts/fh_junit.py         JUnit XML parsing
scripts/fh_classify.py      per-test verdicts
scripts/fh_bisect.py        ddmin
scripts/fh_causes.py        cause hints from error text
scripts/fh_report.py        report builder + text/JSON renderers
references/                 taxonomy, JUnit by language, bisection, CI quarantine
tests/                      pytest suite (fixture projects are generated in temp dirs)
```

## Tests

```
python -m pytest tests -q -p no:cacheprovider
```
The suite uses invented projects whose "flaky" behaviour is driven by counters
in a state directory, so the tool's own tests are deterministic. The fixture
projects are written to a temp dir at test time and are never collected as
tests of this skill.
