# Manual QA technique

How to design checks that find bugs in little time.

## Design
- **One behaviour per check.** A failure should point at one thing.
- **Observable expectations.** Exact text in quotes, numbers, and what must not happen. If you cannot say what the tester will see, the check is not ready.
- **Fast setup.** Use debug tools, saved states or seeds to reach the situation in under a minute. Do not make the tester play an hour to reach one check.
- **Riskiest first.** Order by chance of failure times cost of failure. New UI, patched or hooked existing code, anything touching saves or data, and anything timed all rank high.
- **Boundaries and partitions.** Try empty, one, many, maximum; the first and last item; zero money; a full inventory. Test one value from each class of input rather than ten from the same class.
- **State matters.** Test fresh start, existing data, and data from an older version. Many bugs exist only in one of them.
- **Time and order.** Do things out of order, twice, and quickly. Interrupt (alt-tab, pause, quit mid-action).
- **Leave to automation what a machine does better.** Formulas, odds and parsers belong in unit tests. Say so under "Not covered here".

## Running
- Back up data before the session. Note versions, build, settings and other mods.
- Reproduce a failure once more before reporting. Note how often it happens.
- Change one thing at a time when narrowing down a failure; retest with the other mods removed.
- Time-box exploratory play: 15 to 30 minutes with a goal ("try to break the save system"), then write what you found as new checks.

## Recording
- Evidence beats opinion: the screen text, number or log line that showed the result goes in the PASS line.
- A failure report has steps, expected, actual, version and evidence. Title it with the symptom, not a guessed cause.
- Severity: Blocker (crash, lost data, cannot continue), Major (feature does not work), Minor (works but looks or reads wrong).
- Never tick a check you did not run. Blocked is not failed.

## After fixes
- Retest the failed check and its neighbours. Keep a regression check for each fixed bug.
- Mark a passed check stale when the code behind it changes.
