# Flaky tests

A flaky test is the most common reason a bisect lands on the wrong commit. One
wrong "good" at a commit after the real culprit sends the search into the wrong
half forever; git cannot detect it.

## Tools

- `--repeat N`: run the test N times per commit.
- `--flaky any-fail` (default): a commit is bad if **any** run fails (stops at the
  first failure) and good only if **all** N runs pass. Use when the bug is
  intermittent: a present bug fails sometimes, an absent bug never does.
- `--flaky skip-mixed`: unanimous results stand; any disagreement makes the commit a
  skip. Use when the test is noisy even without the bug and you would rather get an
  ambiguous report than a confident wrong one. The report lists skipped commits.
- `--verify`: after the culprit is found, re-checks that its parent passes and it
  fails, with the same repeat settings.

## Choosing N

If the bug shows with probability p per run, N runs miss it with probability
(1-p)^N. For p = 0.25, N = 10 misses 5.6% of the time; N = 20 about 0.3%. A miss at
any commit is possible, and there are ~log2(commits) tested commits, so pick N for
(1-p)^N well under 1%. Measure p first by running the test 20-50 times at the bad
commit by hand.

The cost is N times per good commit; bad commits stop at the first failure, so
repeating is cheaper than it looks when the bug is common.

## Make it deterministic instead

Repeating treats the symptom. Better:

- Seed random generators and print the seed on failure.
- Inject or freeze the clock; avoid sleeps as synchronization.
- Use ephemeral ports and temp directories; never share state between runs.
- Disable network; use recorded fixtures.
- Fix CPU-count dependent behavior (thread counts) where the bug allows.
- For races, a stress loop inside the script (run the racy operation 1000 times)
  is faster than `--repeat` of a one-shot test.

## Reading the end-point check

If the end-point check refuses (exit 3) because the bad commit "passed", the test is
likely intermittent: raise `--repeat` and try again. If the good commit fails, the
test is flaky or the wrong commit was named; do not proceed.

## When results look wrong

If `--verify` fails (exit 4), the culprit is not reliably the first bad commit. Raise
`--repeat`, switch to a more specific test, or run `--flaky skip-mixed` to see how many
commits are untrustworthy.
