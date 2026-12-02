# CI quarantine practice

Finding a flaky test is half the work. The other half is keeping it from
wrecking the team's trust in the build while it is being fixed.

## Principles

1. **A red build must mean something.** If people re-run until green, they stop
   reading failures, and real regressions slip through.
2. **Quarantine is a short-term loan, not a fix.** Every quarantined test needs
   an owner, a ticket and an expiry date.
3. **Never silently retry.** Automatic retries make the failure rate invisible
   and let new flakes accumulate. If you retry, record every retry.
4. **Keep running the quarantined test.** A test that is skipped cannot be
   shown to be fixed. Run it in a separate, non-blocking job and watch its
   pass rate.

## A workable flow

1. **Detect.** Nightly (or on a schedule), run the suite with
   `flaky.py run --mode mixed --runs 10 --json --output hunt.json`, and also
   run `--mode shuffle` on every pull request touching tests. Exit code 1
   means flaky or order-dependent tests exist; 3 means only broken tests.
2. **Triage** each finding from the report:
   - always-fail: a real failure. Fix or revert now; do not quarantine.
   - order-dependent: run `bisect`, fix the polluter. Usually fixed in the
     same pull request that exposed it.
   - flaky: file a ticket with the report excerpt, pass rate, seeds and
     reproduction command (the hunter prints all of them).
3. **Quarantine** only what blocks the team *and* cannot be fixed this week.
   - Move the test id to a list the CI job reads (a text file, or a marker
     such as `@pytest.mark.quarantine`), and run quarantined tests in a
     separate, non-blocking step.
   - Record `owner`, `ticket`, `since`, `expires` next to each entry.
4. **Fix.** Use `flakiness-taxonomy.md` to match the error text to a cause.
5. **Release** from quarantine only after the fix has held: for example, 50
   consecutive passes with `flaky.py run --runs 50 --until-fail -- <test id>`
   (any failure stops early and tells you it is not fixed).
6. **Expire.** A scheduled job fails when an entry passes its expiry. The
   options at that point are fix, delete the test, or renew with a reason.

## Pytest example

```
# pyproject.toml
[tool.pytest.ini_options]
markers = ["quarantine: known flaky, tracked in the quarantine list"]
```
```
# main (blocking) job
python -m pytest -m "not quarantine"
# quarantine (non-blocking) job
python -m pytest -m quarantine || true
```
Keep the quarantine job's results visible (a summary comment or a dashboard);
"|| true" without visibility is just hiding the problem.

## Other ecosystems

Same shape, different syntax: Go `-skip` or build tags, Jest `testPathIgnorePatterns`
or a separate project, JUnit `@Tag("quarantine")` with Surefire groups, nextest
filtersets (`-E 'not test(quarantined)'`). Use whichever lets the quarantined
tests still run somewhere.

## Metrics worth tracking

- Flaky tests found, fixed and quarantined per week.
- Median age of quarantine entries (should fall).
- Re-run rate of builds (the hidden cost of flakiness).
- Pass rate of each quarantined test over time.

## What not to do

- Do not widen timeouts or add sleeps as a first response; see `Timeouts` and
  `Time and sleeps` in the taxonomy.
- Do not delete a flaky test because it is inconvenient; its failures may be a
  real bug (a race in production code looks exactly like a flaky test).
- Do not hunt only on your laptop. Many flakes show up only under CI load or
  with different core counts; hunt on the CI image when you can.
- Do not report a single run. One pass says nothing; use the pass rate over
  enough runs. For a 5% flake, 10 runs find it only about 40% of the time, 30
  runs about 79%, 60 runs about 95%.
