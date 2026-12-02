# Playtest: {App name} v{version}

{One sentence: what the app does, for its user.}

**Kind:** app · **Platform:** {web / desktop / mobile} · **Environment:** {browser and OS, or device}
**Status:** 0 passed · 0 failed · 0 blocked · {T} not run (of {T})
**Script:** written {YYYY-MM-DD} from {README / spec} at v{version} · **Last run:** never

**Quick pass (about {N} min):** XX-01, XX-02, ... The riskiest parts first.

<!--
Results: see PLAYTEST-mod.md for the full result-line format. PASS always carries what was seen.
Replace XX with a 2-5 letter prefix from the app name. IDs never change.
Check with: python <skill dir>/scripts/playtest.py validate PLAYTEST.md --source <project folder>
-->

## Before you start

- [ ] Use a test account or a copy of the data, never real user data: `{data location}`.
- [ ] Version under test: {version / commit}, installed from {source}.
- [ ] Logs or console: `{where errors show up}`. No log file? Say so; use the crash dialog text, Event Viewer > Windows Logs > Application, and the data file.
- [ ] Settings and data: `{path from the scaffold's data_locations, e.g. %APPDATA%\<app>\settings.json}`. Back it up; deleting it simulates a first run.
- [ ] Tray, menus and windows: list each one the scaffold found, with its exact title.
- [ ] Start state: {empty data / seeded sample data}.

## 1. Install and first run

### XX-01 · App starts on a clean machine
- [ ] **Result:** not run
- **Setup:** Fresh install or empty profile.
- **Do:**
  1. Launch the app.
- **Expect:** {The first screen, with exact text in quotes.} No errors in the console or log.
- **Confirm:** Screen and log.
- **Log:** bad: `{error line copied from the source}`

## 2. Main features

### XX-02 · {Feature, as a short claim}
- [ ] **Result:** not run
- **Setup:** {State and test data.}
- **Do:**
  1. {Action with exact button labels.}
- **Expect:** {Exact messages in quotes, values, and what must NOT happen.}
- **Confirm:** {Screen, stored data, exported file.}

## 3. Bad input and errors

### XX-03 · Invalid input shows a clear message
- [ ] **Result:** not run
- **Setup:** {The form or command.}
- **Do:**
  1. Submit empty, too long, and special-character input.
- **Expect:** A readable message for each; nothing is lost or half-saved.
- **Confirm:** Screen.

### XX-04 · Loss of network or disk is handled
- [ ] **Result:** not run
- **Setup:** {Disconnect network, or fill or lock the target folder.}
- **Do:**
  1. Trigger the feature that needs it.
- **Expect:** A clear error and a way to retry; no data lost.
- **Confirm:** Screen and log.

## 4. Data persistence

### XX-05 · Data survives restart
- [ ] **Result:** not run
- **Setup:** Create known data.
- **Do:**
  1. Quit fully, relaunch.
- **Expect:** The same data appears.
- **Confirm:** Screen.

### XX-06 · Data survives an upgrade
- [ ] **Result:** not run
- **Setup:** Data created by the previous version.
- **Do:**
  1. Install the new version over it.
- **Expect:** The data opens unchanged.
- **Confirm:** Screen and log.

## 5. Compatibility

### XX-07 · Works on the other supported platforms
- [ ] **Result:** not run
- **Setup:** {Second browser, OS, screen size.}
- **Do:**
  1. Repeat XX-02.
- **Expect:** Same result; layout usable.
- **Confirm:** Screen.

## 6. Performance spot check

### XX-08 · Large data stays responsive
- [ ] **Result:** not run
- **Setup:** {Seed N items.}
- **Do:**
  1. Open, search and scroll the list.
- **Expect:** Each action responds in under {N} seconds.
- **Confirm:** Write the timings in the PASS line.

## 7. Uninstall

### XX-09 · Uninstall or reset leaves nothing broken
- [ ] **Result:** not run
- **Setup:** Installed app with data.
- **Do:**
  1. Uninstall (or reset), reinstall, launch.
- **Expect:** Data is kept or removed as documented. First run works.
- **Confirm:** Screen.

## Not covered here

{What automated tests prove, what needs real users or hardware. One line each, with why.}

## Bugs

_None yet._

## Run history

| Run | Date | Version | Tested | Result |
|---|---|---|---|---|
