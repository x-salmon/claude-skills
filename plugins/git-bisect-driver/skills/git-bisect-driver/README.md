# git-bisect-driver

A Claude Code skill (plus a stdlib-only Python CLI) that finds the first bad
commit automatically. You supply "this worked at X and is broken at Y" and a test;
it validates the repo and the test, runs `git bisect run` through a wrapper that
handles skips, timeouts, flaky tests and output matching, always puts your repo
back, and prints a report.

## Install

As a plugin from the marketplace, or copy `skills/git-bisect-driver` to
`~/.claude/skills/git-bisect-driver`. Needs Python 3.9+ and git 2.30+ (for
`--first-parent`). No packages.

## Quick start

```bash
python scripts/bisect_driver.py --good v1.4.0 --script check.py
```

The test script's exit status is the verdict: `0` good, `125` skip (cannot test
this commit), any other non-zero bad.

## What happens

1. Checks you are in a repo, no bisect is running, `good` and `bad` resolve, are
   different, and `good` is an ancestor of `bad`.
2. Refuses a dirty tree (tracked changes) unless `--stash`, which stashes and later
   pops.
3. Copies `--script` to a temp directory outside the repo.
4. Runs the test at `good` (must pass) and at `bad` (must fail). Otherwise exits 3.
5. `git bisect start` / `git bisect run <probe>`. The probe runs your test with the
   timeout, `--match`, `--repeat` and skip rules, and resets tracked files after.
6. `git bisect reset`, then checks the original branch (or detached HEAD) back out
   and pops the stash, on success, error and Ctrl-C.
7. Optional `--verify`: culprit's parent passes and the culprit fails.
8. Prints the report.

## Flags

| Flag | Meaning |
|---|---|
| `--repo PATH` | Repository path (default `.`) |
| `--good REV` | Required. A commit where the test passes |
| `--bad REV` | A commit where the test fails (default `HEAD`) |
| `--script FILE` | Test script (`.py` run with this Python, `.sh` with bash, `.ps1` with PowerShell, otherwise executed directly). Copied outside the repo |
| `--cmd STRING` | Shell command instead of a script. Not copied; warns if its first word is a repo file. Exactly one of `--script` / `--cmd` is required |
| `--timeout SECONDS` | Kill a test run (and its child processes) after this long |
| `--on-timeout skip\|bad` | What a timeout means (default `skip`). Use `bad` for regressions that hang |
| `--match REGEX` | Output matching this counts as bad even if exit is 0 (a skip exit code still wins) |
| `--repeat N` | Run the test N times per commit |
| `--flaky any-fail\|skip-mixed` | `any-fail` (default): one failing run is bad, good needs all runs good. `skip-mixed`: runs that disagree make the commit a skip |
| `--skip-code N` | Extra exit code meaning skip (repeatable; 125 always does) |
| `--stash` | Consent to stash tracked changes and restore them after |
| `--verify` | Re-check the culprit: parent passes, culprit fails |
| `--first-parent` | Follow only first parents (see references/merges-and-first-parent.md) |
| `--path P` | Only consider commits touching P (repeatable) |
| `--json` | Print the report as JSON |
| `--quiet` | No progress lines on stderr |

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Culprit found (and verified, if `--verify`) |
| 1 | Ambiguous: skipped commits leave several candidates |
| 2 | Refused: not a repo, bad revision, good == bad, good not an ancestor, dirty tree without `--stash`, bisect in progress, bad option value |
| 3 | End-point check failed (test did not pass at good, or did not fail at bad) |
| 4 | `--verify` failed |
| 5 | git or internal error, or bisect ended without a result |
| 130 | Interrupted |

Argument errors (missing `--good`, neither `--script` nor `--cmd`) also exit 2.

## Examples

```bash
# Basic
python scripts/bisect_driver.py --good v2.0 --script check.py

# A test that takes long and sometimes hangs; hangs are the bug
python scripts/bisect_driver.py --good v2.0 --script check.py --timeout 60 --on-timeout bad

# Exit 0 but prints a warning when broken
python scripts/bisect_driver.py --good abc1234 --script run.py --match 'DeprecationWarning|Traceback'

# Intermittent failure: a commit is bad if any of 8 runs fails
python scripts/bisect_driver.py --good v2.0 --script check.py --repeat 8

# Shell one-liner, merge-level answer, JSON for another tool
python scripts/bisect_driver.py --good v2.0 --cmd "python -m pytest -q tests/test_io.py" --first-parent --json

# Limit to one subsystem, with consent to stash local work, and verify
python scripts/bisect_driver.py --good v2.0 --script check.py --path src/parser --stash --verify
```

## Report

Text and `--json` carry the same data: `status` (`found`, `ambiguous`, `refused`,
`error`, `interrupted`), `culprit` (`sha`, `author_date`, `subject`, `parents`,
`is_merge`, `files` with status letters, `diffstat`), `steps` (commits tested),
`skipped` (shas), `candidates` (when ambiguous), `verified`, `first_parent`,
`paths`, `warnings`, `restored` (`branch`, `head`, `ok`, `notes`) and `exit_code`.
Author names and emails are deliberately not reported.

## Tests

```bash
python -m pytest tests -q -p no:cacheprovider
```

The tests build invented git repos with a known regression in a temp directory
and exercise every path above, on Windows and Linux.

## References

- `references/writing-test-scripts.md`
- `references/flaky-tests.md`
- `references/merges-and-first-parent.md`
- `references/build-failure-skips.md`
- `references/safety-and-recovery.md`
