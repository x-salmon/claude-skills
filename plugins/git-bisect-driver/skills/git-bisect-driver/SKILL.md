---
name: git-bisect-driver
description: Find the first bad commit automatically with a safe, validated git bisect. Use this whenever the user says "this worked at some commit or tag and is broken now", "when did this break", "which commit introduced this bug or regression", "find the commit that broke the build/test/performance", "bisect this", or asks to track down a regression across history, even if they never say "bisect". Validates the repo and that good is an ancestor of bad, confirms the test passes at good and fails at bad before starting, drives `git bisect run` with skip (exit 125), timeout, output-match and flaky-test handling, always restores the original branch and HEAD (even on Ctrl-C), and reports the culprit commit, date, subject, files, diffstat, steps and skipped commits. Also teaches how to write a fast, quiet, deterministic test script.
---

# git-bisect-driver

Bisecting by hand fails in predictable ways: a flaky test sends it down the wrong
half, a broken build gets marked "bad", the test script is swapped out by the very
checkouts it is judging, and the repo is left detached in the middle of history.
This skill wraps `git bisect run` so those failures are refused up front or handled.

The core rule: **a bisect is only as good as its test.** The tool proves the test
passes at the good commit and fails at the bad one before spending any steps. If
that check refuses, fix the test or the commits; never bypass it.

## Workflow

1. **Get two commits and a symptom.** Ask for (or find with `git log`/`git tag`) a
   commit where it worked (`--good`) and one where it is broken (`--bad`, default
   `HEAD`). If the user has no good commit, look at tags, releases, or probe older
   commits yourself (`git log --oneline -n 50`, then try the test on a few).
2. **Write the test script** (rules below). Put it anywhere *outside* the repo, or
   in it: the tool copies `--script` files to a temp dir before the first checkout.
3. **Run the driver** from anywhere:

   ```bash
   python ~/.claude/skills/git-bisect-driver/scripts/bisect_driver.py \
       --repo . --good v1.4.0 --bad HEAD --script /tmp/check.py --verify --json
   ```

4. **Read the result** and act on the exit code (table below). Report the culprit
   commit, date, subject and files to the user, then look at the diff
   (`git show <sha>`) to explain *why* it breaks, not just *which* commit.

Useful flags: `--timeout 60 --on-timeout skip|bad`, `--match REGEX`,
`--repeat N` (flaky), `--first-parent` (merge-heavy history), `--path DIR`
(limit to commits touching a path), `--stash` (only with the user's consent),
`--verify`, `--json`. Full list in README.md.

## Exit codes

| Code | Meaning | What to do |
|---|---|---|
| 0 | Culprit found | Report it; read the diff |
| 1 | Ambiguous: skips hide it | Report the candidate range; make skipped commits testable (see references/build-failure-skips.md) |
| 2 | Refused: dirty tree, good not ancestor of bad, bad revision, bisect already running | Fix the precondition; offer `--stash` only with consent |
| 3 | End-point check failed: test did not pass at good or fail at bad | Fix the test or pick different commits |
| 4 | `--verify` failed | Test is unreliable; see references/flaky-tests.md |
| 5 | git or internal error | Read the message; repo is still restored |
| 130 | Interrupted | Repo is restored |

## Writing the test script

The script runs at every commit the bisect visits. Exit status is the verdict:
**0 = good, 1 (or any 1-127 except 125) = bad, 125 = cannot test, skip this commit.**

- **Fast.** It runs about log2(N) times plus two end checks; each second here is
  multiplied. Run the narrowest check that shows the symptom (one test file, one
  assertion, one `curl`), not the full suite.
- **Quiet.** Print nothing on success and a single line on failure. The tool keeps
  the last 1500 characters of output for refusals; walls of text just hide the cause.
- **Deterministic.** Pin seeds, fix clocks, avoid network and ports in use, and do
  not depend on ambient state. If it still fails sometimes, use `--repeat 5`
  (a commit is bad if any run fails). Never "fix" flakiness by retrying inside
  the script silently.
- **Detect the right symptom.** Test for the *specific* bug, not "the suite is
  green": otherwise an unrelated, older failure gets blamed. If the symptom is
  only a message, use `--match 'regex'` so exit 0 with that output counts as bad.
- **Exit 125 when the commit itself is untestable**: the build does not compile,
  a dependency is missing, the fixture cannot be created. Do this in the script,
  before judging the symptom:

  ```python
  import subprocess, sys
  if subprocess.run(["make", "-s"], capture_output=True).returncode != 0:
      sys.exit(125)          # cannot build this commit: skip, do not blame it
  ```

- **Never test with uncommitted or in-repo test files that checkout swaps out.** A
  test file that exists only in your working tree vanishes or changes when git checks
  out an older commit, and then every old commit "fails" for the wrong reason. Keep
  the script outside the repo; `--script` copies it to a temp dir automatically so the
  version you wrote is the version used at every commit. Helper files the script
  needs must be referenced by absolute path outside the repo (or be self-contained).
  `--cmd` is not copied; the tool warns if its first word is a file inside the repo.
- **Do not leave tracked changes behind.** The tool resets tracked files after each
  run, but write build output to a gitignored or temp directory so checkouts stay
  clean.
- **Never read or write the bisect state** (`.git/BISECT_*`) from the script.

## Judgement calls

- Long, merge-heavy history: try `--first-parent` first (fast, finds the merge),
  then drill in by running again with `--good <merge>^1 --bad <merge>^2`. See
  references/merges-and-first-parent.md.
- Many commits do not build: expect exit 1 (ambiguous). Report the range; do not
  guess a single commit.
- The tool refuses a dirty tree. Do not pass `--stash` without the user saying yes;
  it hides their changes (restored afterwards) and a failed restore needs manual
  `git stash pop`.
- If something goes wrong mid-run, check `git status` and read
  references/safety-and-recovery.md before improvising.

## References

- references/writing-test-scripts.md: templates, symptoms, exit codes, fixtures
- references/flaky-tests.md: `--repeat`, `--flaky`, proving determinism
- references/merges-and-first-parent.md: merge commits, `--first-parent`, drilling in
- references/build-failure-skips.md: exit 125, timeouts, ambiguity, candidate ranges
- references/safety-and-recovery.md: what is guaranteed, stash, manual recovery
