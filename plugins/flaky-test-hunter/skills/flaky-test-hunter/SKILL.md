---
name: flaky-test-hunter
description: Find and diagnose flaky tests by running a suite many times and classifying every test as always-pass, always-fail, flaky (with pass rate) or order-dependent (passes alone, fails alongside certain tests). Repeats in the same or shuffled order with recorded seeds, reruns failures in isolation, stops early with --until-fail or budgets, and bisects order dependence to name the polluting test. pytest is first-class; any runner that writes JUnit XML works (jest, go test, dotnet, cargo nextest, Maven, RSpec). Reports pass rates, deduplicated errors, reproduction commands and likely causes. Use whenever a test "sometimes fails", CI goes red then green on rerun, a test passes alone but fails in the suite, or someone wants to find, reproduce, quarantine or fix intermittent tests.
---

# Flaky test hunter

A flaky test is one that passes and fails on the same code. Do not guess:
measure it, reproduce it, find what it depends on, then fix that.

Run everything through one CLI (Python 3.8+, stdlib only). The script path is
relative to this skill's folder.

```
python scripts/flaky.py run  [options] [-- runner args]
python scripts/flaky.py bisect --target TEST [options] [-- runner args]
```

## Workflow

1. **Establish the runner.** pytest project: nothing to set up. Anything else:
   get JUnit XML out of it (`references/junit-by-language.md`) and use
   `--runner generic --cmd "... {junit}"`. Run from the project root, or pass
   `--cwd`.
2. **Hunt.** Start with a mixed run so order effects show up too:
   ```
   python scripts/flaky.py run --mode mixed --runs 10 -- tests/
   ```
   For one suspect: `python scripts/flaky.py run --runs 50 --until-fail -- path/to/test.py::test_name`.
   Everything after `--` goes to pytest (paths, `-k`, `-m`, `-x`...).
3. **Read the verdicts.**
   - `always-fail`: genuinely broken. Not a flake; debug normally.
   - `flaky`: fails with identical order. Read the cause hints and
     `references/flakiness-taxonomy.md`.
   - `order-dependent`: passes alone, fails in the suite (or vice versa). Go to
     step 4.
   - `?` after a verdict means "suspected": isolation reruns did not back it
     up (use `--isolate all` or `--isolation-runs 5`).
4. **Bisect order dependence.** Use the `bisect:` command from the report. It
   returns the 1-minimal list of tests that must run before the victim to make
   it fail (`--find setup` finds what it needs in order to pass).
   `references/order-dependence-bisection.md` explains what it means.
5. **Fix the cause, not the symptom.** Never add a retry or widen a timeout as
   the fix. Clean up the polluter, inject the clock, seed the RNG, give each
   test its own temp dir and port, await what you start.
6. **Prove it.** Rerun with `--runs 50 --until-fail` (and `--mode shuffle`)
   against the fixed test. Report the pass rate before and after, with seeds.
7. **If it cannot be fixed now**, quarantine it with an owner and an expiry
   (`references/ci-quarantine.md`); do not skip it silently.

## Flags worth knowing

| Flag | Meaning |
|---|---|
| `--runs N` | run budget (default 10) |
| `--mode same\|shuffle\|mixed` | order of each run (default same) |
| `--seed S` | base seed; shuffled run i uses S+i, all recorded |
| `--until-fail` | stop after the first run with a failure |
| `--max-time SECS` | stop starting new runs after this long |
| `--isolate failing\|all\|none`, `--isolation-runs K` | rerun tests alone |
| `--engine auto\|builtin\|randomly\|random-order` | shuffling for pytest |
| `--json` | machine-readable report |
| `--runner generic --cmd ... --single-cmd ... --junit-file ...` | any JUnit runner |

Exit codes: 0 clean, 1 flaky or order-dependent found, 2 usage error,
3 only genuinely broken tests, 4 runner failed (no JUnit XML, collection
error).

## Rules

- One run proves nothing. State the number of runs and the pass rate. A 5%
  flake needs about 60 runs to be found 95% of the time.
- Report seeds and the reproduction commands the tool prints so someone else
  can replay the failure.
- Remove result caching (`go test -count=1`, `jest --ci`) or every run replays
  the first one.
- Do not change or delete the test just to turn it green. If a race lives in
  production code, the "flaky test" found a real bug.
- The tool runs the user's tests many times; warn before pointing it at a
  suite that touches shared databases, paid APIs or production services.

## References

- `references/flakiness-taxonomy.md`: causes, how to confirm each, fixes.
- `references/junit-by-language.md`: JUnit XML setup for pytest, jest, vitest,
  mocha, playwright, go, dotnet, nextest, Maven/Gradle, RSpec, PHPUnit.
- `references/order-dependence-bisection.md`: the ddmin procedure and caveats.
- `references/ci-quarantine.md`: detect, triage, quarantine, release, expire.
- `README.md`: every flag, examples and sample output.
