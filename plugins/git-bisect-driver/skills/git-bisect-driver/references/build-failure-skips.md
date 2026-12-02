# Build failures, skips and timeouts

## Skip = "I cannot tell"

Exit 125 tells git to skip the commit: neither good nor bad. Use it when the commit
cannot be judged for reasons unrelated to the bug: compile errors, missing lockfile,
a dependency that no longer resolves, a migration that needs a newer database.
Marking such commits bad blames innocent changes; marking them good hides the bug.

Detect it inside the test script, before examining the symptom:

```sh
make -s >/dev/null 2>&1 || exit 125
```

Extra skip codes: `--skip-code 77` (repeatable) for tools with their own convention
(automake test suites use 77 for "skipped").

## Timeouts

`--timeout SECONDS` kills the test run and its child processes (process group on
POSIX, `taskkill /T` on Windows) so a hung run cannot block the bisect.

- `--on-timeout skip` (default): a hang means "cannot tell". Right for slow CI-like
  environments and builds that stall for unrelated reasons.
- `--on-timeout bad`: a hang is the bug. Right when the regression is a deadlock or
  infinite loop. The end-point check applies too, so the bad commit must time out
  and the good commit must finish within the limit.

Choose a timeout several times longer than the slowest good run.

## Ambiguous results (exit 1)

If skipped commits sit between the last good and first bad commit, git cannot say
which of them introduced the bug. The report lists every candidate:

```
RESULT: ambiguous, skipped commits hide the first bad commit
Candidate range (any of these may be the first bad commit):
  1a2b3c4d5e  step 6
  5e6f7a8b9c  step 7
```

Make progress by:

1. Making the skipped commits testable: cherry-pick a build fix onto a temporary
   branch and bisect that, or let the test script patch the build
   (`git apply /abs/path/fix.patch || exit 125`, and the probe resets tracked
   files after every run).
2. Narrowing with a different symptom check that works without a full build
   (a static check, `git grep`, a unit-level test of one module).
3. Reading the diffs of the candidates yourself (`git show <sha>`); the range is
   usually small enough.

Report the range to the user rather than picking one.

## What counts as a "step"

`steps` in the report is the number of distinct commits that got a good or bad
verdict. Skipped commits are listed separately, and a commit is listed as skipped only
if the bisect actually visited it. Commits git never needed to test appear in neither.

## Too many skips

If most of the range is unbuildable, bisecting is the wrong tool until you can build.
Find the nearest buildable commits (`git log --oneline` plus a quick build loop), reset
the good/bad bounds to them, and rerun.
