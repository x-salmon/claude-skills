# Taxonomy of flaky-test causes

A flaky test is one that passes and fails on the same code. The test is not
random; something it depends on is. Every cause below is a hidden input the
test does not control. For each: how it looks, how to confirm it, how to fix it.

The hunter links to these sections by name, so keep the headings.

## Reading the hunter's verdicts first

| Verdict | What it means | Where to look |
|---|---|---|
| always-fail | Fails every run, alone and in the suite. Genuinely broken. | The code or the test, not this doc. |
| flaky | Fails some runs even with an identical order, or fails alone sometimes. | Time, randomness, network, async, files, ports. |
| order-dependent | Fails only after certain other tests (or only alone), passes otherwise. | Test order dependence, global state. |

Pass rate matters. A 95% test costs you a red build roughly one run in twenty;
a 50% test is usually a race or a shared resource; a test at 0% in full runs
but 100% alone is order dependence, not flakiness.

## Time and sleeps

**Looks like**: `assert elapsed < 0.5` fails on a busy machine; a test that
passes at noon and fails at 00:01; `expired`, `deadline`, `ttl`; a fixed
`sleep(0.1)` before an assertion; failures clustered on slow CI runners or
around daylight-saving changes and month ends.

**Confirm**: run with `--mode same --runs 50` on a loaded machine (run a CPU
burner alongside); search the test and code under test for `sleep`, `now()`,
`time.time()`, `Date.now()`; freeze the clock and see if the failure vanishes.

**Fix**
- Inject the clock. Production code takes a `now()` callable or a clock object;
  the test passes a fake and advances it explicitly.
- Replace "sleep then assert" with "wait until condition, with a ceiling":
  poll every few milliseconds for up to several seconds. The pass path stays
  fast; the ceiling only matters on a slow machine.
- Never assert that something took *less* than N milliseconds in a unit test.
  Benchmarks belong in a separate, non-gating job.
- Use UTC and fixed zones in tests. Pin "today" instead of reading it. Avoid
  tests that straddle midnight, month end or a DST boundary.

## Randomness

**Looks like**: failures with no pattern; `random`, `uuid`, `shuffle`,
`Falsifying example`; property-based tests that fail once in a hundred runs;
sampling code that occasionally picks the bad case.

**Confirm**: grep for RNG use; set the seed from an environment variable and
loop on a failing seed. With property-based tools the failing example is the
reproduction: save it.

**Fix**
- Create one `Random(seed)` per test, log the seed, and let a failing seed be
  replayed (`TEST_SEED=123`).
- For property-based tests, keep the tool's example database in CI and pin
  every failure as an explicit regression example.
- If the test is "usually fine", the code under test has a real bug on some
  inputs. Treat the failing seed as a bug report, not noise.
- Do not seed with the wall clock inside the test; that just hides the seed.

## Network and external services

**Looks like**: `ConnectionError`, `Max retries exceeded`, `getaddrinfo`,
`ECONNRESET`, HTTP 502/503, TLS errors, DNS failures; failures correlated with
time of day or with the CI provider's network.

**Confirm**: run the test with networking disabled. If it fails fast and
deterministically, it was reaching the network. Check the log for outbound
hosts.

**Fix**
- Stub at the boundary: a fake HTTP client, a recorded cassette, or an
  in-process fake server bound to an ephemeral port on localhost.
- Keep a small, separate integration suite for real services, with retries
  and an alert, and keep it out of the merge gate.
- Block the network in unit tests so an accidental call fails loudly and
  deterministically (for example, a fixture that patches socket creation).

## Shared files and ports

**Looks like**: `FileExistsError`, `PermissionError`, `WinError 32` ("used by
another process"), `database is locked`, `Directory not empty`, `Address already
in use`, `Too many open files`; tests that pass alone and fail when run in
parallel or twice at once; leftovers from a previous crashed run.

**Confirm**: run two copies of the suite at the same time. If failures appear,
tests share a path, a database file or a port.

**Fix**
- One temp directory per test: `tmp_path` (pytest), `t.TempDir()` (Go),
  `mkdtemp` elsewhere. Never write fixed names into the source tree or `/tmp`.
- Bind servers to port 0 and read back the assigned port.
- Close files, sockets and database connections in teardown; on Windows an
  open handle blocks deletion, which shows up as a flaky cleanup error.
- Give each parallel worker its own database or schema name.

## Global state

**Looks like**: `already registered`, `already initialized`, mock call counts
that are off by one, environment variables that "leak", a cache that is warm in
some orders and cold in others, singletons configured by an earlier test.
Often reported by the hunter as order-dependent.

**Confirm**: run the failing test alone (it passes), then run the bisect
command to find the test that leaves state behind.

**Fix**
- Reset in fixtures, not in the test body, so cleanup runs even on failure:
  restore `os.environ`, clear module-level caches, reset singletons, undo
  monkeypatches (use the framework's patch helpers; they auto-restore).
- Avoid import-time side effects and module-level mutable defaults.
- Prefer constructing objects per test over sharing a module-wide instance.
- Make the polluter clean up after itself; do not make the victim defensive.
  Fixing the victim hides the leak for the next test.

## Timeouts

**Looks like**: `TimeoutError`, `timed out`, `deadline exceeded`,
`Timeout of 5000ms exceeded`; fails more on a loaded CI runner, passes on a
developer laptop; the first test in a module is slowest (cold start).

**Confirm**: the pass-time distribution. Run `--runs 30` and compare durations
of passing and failing runs; if passes cluster near the limit, the limit is the
bug.

**Fix**
- Raise the ceiling well above the 99th percentile on your slowest runner, but
  make the test finish early when the condition is met, so it stays fast.
- Remove avoidable cold starts: build and warm fixtures once per session.
- If something genuinely takes unbounded time, test the timeout path with a
  fake that never answers, and the success path with a fake that answers
  instantly. Do not test with real waiting.

## Async and concurrency races

**Looks like**: `Event loop is closed`, `Task was destroyed but it is
pending`, `coroutine was never awaited`, deadlocks, an assertion on state that
a background task has not produced yet, results that depend on thread timing.
Fails at a steady low rate, with different failures each time.

**Confirm**: add a short random delay inside the code under test; if the
failure rate jumps, it is a race. Run with a thread or loop debugger enabled.

**Fix**
- Await or join everything the test starts. Do not return from a test while a
  task is still running.
- Synchronise with events, latches, barriers or queues, not sleeps.
- Assert on the final, settled state only.
- Give each test its own event loop and thread pool; shut them down in
  teardown.
- For shared mutable data, protect it with a lock or make it immutable. A race
  in production code is a real bug that the test merely found.

## Unordered collections

**Looks like**: a test compares a list built from a set or dict and fails when
the order changes; a `PYTHONHASHSEED`-dependent order; results from a
database query without `ORDER BY`; filesystem listings assumed sorted.

**Confirm**: run with different hash seeds (`PYTHONHASHSEED=0`, `1`, `2`).

**Fix**: sort before comparing, compare as sets or multisets, add an explicit
`ORDER BY`, and sort directory listings.

## Test order dependence

**Looks like**: passes alone, fails in the full suite (or the reverse); fails
only under `--mode shuffle` or with a plugin such as pytest-randomly; starts
failing when someone adds an unrelated test earlier in the file.

Three shapes, from the hunter's point of view:
1. **Polluter then victim**: a test leaves state that breaks a later test.
2. **Missing setup**: a test only passes because an earlier test happened to
   set something up. It fails when run alone.
3. **Interaction**: two or more earlier tests together cause the failure.

**Confirm and find**: run the bisect command (see
`order-dependence-bisection.md`). It returns a 1-minimal set of tests that
reproduces the failure, usually one.

**Fix**: make the polluter clean up, or make the setup test's work an explicit
fixture the victim requests. Then keep shuffling in CI so the next one is
caught the day it is written.

## How to triage an unknown flake

1. Reproduce cheaply. `flaky.py run --runs 30 --isolate failing -- <test id>`
   gives a pass rate and, if it fails alone sometimes, rules out order.
2. Look at the rate. Near 50% suggests a race or shared resource; a few
   percent suggests timing or randomness; 0% in full runs but 100% alone is
   order dependence.
3. Run `--mode mixed` so the report separates same-order from shuffled
   behaviour.
4. Read the first error message for each failure (the report deduplicates
   them), then match it against the sections above.
5. If still unclear, make the test louder: log seeds, timestamps, thread ids,
   temp paths and environment, and rerun until it fails with the data in hand.
6. Do not "fix" it by adding a retry. Retries move the failure rate, they do
   not remove the cause. If you must retry to unblock, quarantine it
   (see `ci-quarantine.md`) and file the real fix.
