# Order-dependence bisection

## The problem

`test_victim` fails in the full suite and passes alone. Somewhere before it, a
test leaves behind state that breaks it (the polluter). The suite has 4,000
tests ahead of the victim. You do not want to read them all.

## The idea

Treat "does the victim fail after running exactly this list of earlier tests?"
as a yes/no experiment, and shrink the list until only the necessary tests
remain. This is delta debugging, in its `ddmin` form (Zeller and Hildebrandt).

```
bisect --target tests/test_a.py::test_victim
```

## Steps the tool takes

1. **Collect** every test id and choose the failing order: collection order by
   default, `--seed N` for the order a shuffled run used, or `--order-file`
   for any explicit list (one id per line).
2. **Predecessors** are the tests that ran before the victim in that order.
3. **Check alone**: run `[victim]`. If it already fails, it is not order
   dependent; it is broken or flaky on its own. The tool stops and says so.
4. **Check full**: run `predecessors + [victim]`. If the victim passes, this
   order does not reproduce the problem. Try another `--seed`, supply the real
   `--order-file`, or raise `--repeat` if the failure is intermittent. The
   tool stops here too rather than guess.
5. **Shrink** with ddmin:
   - Split the predecessors into 2 chunks. If the victim still fails after
     only one chunk, keep that chunk and start over.
   - Otherwise try each complement (everything except one chunk). If the
     victim still fails, keep the complement.
   - If nothing reduced, double the number of chunks and repeat.
   - Stop when chunks are single tests and none can be removed.
6. **Report** the remaining list. It is 1-minimal: removing any one test makes
   the victim stop failing.

Order is always preserved. Each probe is one pytest run with explicit node ids
in that order, so a probe costs one process start plus the tests in it.

## Cost

A single polluter among N predecessors takes about 2 log2(N) probes: for 4,096
tests, roughly 25 runs, each shorter than the last. Several jointly required
tests cost more. `--max-probes` caps the search (default 60); if it is hit the
tool says the result may not be minimal.

## Reading the result

- **One test**: the classic polluter. Open it and look for module globals,
  environment variables, files, caches, patched attributes, singletons or
  database rows it leaves behind.
- **Two or more**: the failure needs an interaction (A sets a flag, B reads
  it, the victim breaks). Fix the one that owns the leaked state.
- **`--find setup`** flips the question: find the smallest set of earlier
  tests the target *needs* in order to pass. Use it when a test passes in the
  suite but fails alone; the answer is the hidden fixture it relies on.

The `repro_command` in the output is a plain `pytest` command with the minimal
list and the victim, in order. Put it in the bug report.

## Caveats

- **Deterministic assumption.** ddmin assumes the same list gives the same
  result. If the victim is also flaky on its own, the search can be misled;
  use `--repeat 3` or more so a probe counts as failing when any of the
  repeats fails, and check the target alone with `run --runs 20` first.
- **Not monotonic.** If a test both pollutes and, with another test present,
  cleans up, removal can mask the failure. The 1-minimal result is still a
  correct reproduction, but may not be the only one.
- **Process-level state.** Probes run in a fresh process each time, so only
  state inside one pytest process (modules, environment, files, caches) can
  leak. Leaks through a shared file or database that persists between probes
  can make results inconsistent; clean those between probes.
- **Parallel runs.** Bisect under a single process. If the failure appears
  only with xdist, reproduce it in one process first.
- **Fixtures with wider scope.** Session or module scoped fixtures are shared
  by whatever tests happen to use them, so removing a test can change when
  the fixture is built. That is part of what you are looking for.
- **Command line length.** Explicit node ids go on the command line. Windows
  limits it to roughly 32,000 characters; the tool refuses with a clear
  message if you exceed that. Narrow the selection with pytest arguments after
  `--`.

## Getting the failing order

- From a shuffled hunt: the report prints the seed of each run, and the JSON
  holds each run's `order`. `flaky.py bisect --seed <seed> ...` regenerates
  that order exactly (our own shuffle). If the run used pytest-randomly or
  pytest-random-order, save the `order` list to a file and pass `--order-file`.
- From CI: dump the node ids in the order they ran (the JUnit XML lists them in
  run order) into a file.
