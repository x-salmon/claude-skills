# Playtest: {Mod name} v{version}

{One sentence: what the mod does, in the player's words.}

**Kind:** mod · **Loader:** {BepInEx / MelonLoader / Forge / Fabric / SMAPI / ...} · **Game version:** {x.y.z}
**Status:** 0 passed · 0 failed · 0 blocked · {T} not run (of {T})
**Script:** written {YYYY-MM-DD} from {README / design doc} and `{source folder}` at v{version} · **Last run:** never

**Quick pass (about {N} min):** XX-01, XX-02, ... These cover the riskiest parts. Run them first if you only have one session.

<!--
How results are kept (record mode edits these):
  - [x] **Result:** PASS (run 2): what was seen, e.g. the exact screen text or log line
  - [ ] **Result:** FAIL (run 2): what the tester saw -> BUG-3
  - [ ] **Result:** BLOCKED (run 2): why, e.g. needs XX-04, which failed
  - [ ] **Result:** SKIPPED (run 2): reason
  - [ ] **Result:** not run
A tick means a person saw it work, and PASS carries the evidence. Nothing else ticks a box.
IDs never change. New tests take the next free number; retired tests stay, marked RETIRED.
Replace XX with a 2-5 letter prefix from the mod name (LM-01, NS-12). Do not use BUG.
Log field: `expect` spans should appear, `bad:` spans mean failure. {…} inside a span stands for
any text. Every span is copied from the source or a real log, never invented.
Check with: python <skill dir>/scripts/playtest.py validate PLAYTEST.md --source <project folder>
-->

## Before you start

- [ ] Back up the save you will use: copy `{save path, written with %USERPROFILE% or C:\Users\player style}` to `{backup folder}`.
- [ ] The installed copy is current: `{install path}` holds `{file}` from {build date}, and the version is {version}.
- [ ] {Enable the mod / restart the game. Note the loader's log file: `{log path}`, and that it is replaced on the next launch.}
- [ ] {Options screen: every option's exact on-screen label and default, from the scaffold's config keys. Restore afterwards.}
- [ ] {Debug access: console key, debug menu, launch option. Delete or undo afterwards.}
- [ ] {Options to set for testing, with the default to restore afterwards.}
- [ ] {Other mods: test with only this mod and its dependencies first.}

**Debug buttons and commands (every one the mod registers, exact labels):**

| Label or command | What it does |
|---|---|
| `{label}` | {effect} |

## Plan vs build

Where the docs and the code disagree. The tests follow the code.

| Docs say | Code does | Where |
|---|---|---|
| {...} | {...} | `{file}:{line}` |

## 1. Loads and installs

### XX-01 · Mod loads with the right version
- [ ] **Result:** not run
- **Setup:** Fresh launch, only this mod and its dependencies installed.
- **Do:**
  1. Start the game and reach the main menu.
  2. Open the loader's log file.
- **Expect:** The log shows the mod loaded at version {version}, with no error lines naming the mod.
- **Confirm:** Log file{, and the in-game mod list}.
- **Log:** expect `{load line copied from a real log}` (loader) · bad: `{failure line from the source that names this mod}`
  <!-- A line printed by the game or loader is not in the source: copy it from a real log and add (game) or (loader). -->

### XX-02 · Existing save loads with the mod
- [ ] **Result:** not run
- **Setup:** A save made without the mod. Backup taken.
- **Do:**
  1. Load the save.
- **Expect:** The save loads, the game runs for two minutes, and nothing is missing or broken.
- **Confirm:** Screen and log.

## 2. Main path

### XX-03 · {The core feature, as a short claim}
- [ ] **Result:** not run
- **Setup:** {Starting state and the fastest route: debug label in quotes, option, day, money.}
- **Do:**
  1. {Physical action, keys and buttons named as the game shows them.}
- **Expect:** {What a person will see. Exact on-screen text in quotes, numbers, and what must NOT happen.}
- **Confirm:** {Screen, menu, counter.}
- **Log:** expect `{literal line}` · bad: `{literal failure line}`

## 3. Branches and options

### XX-04 · {Each choice, ending, option value}
- [ ] **Result:** not run
- **Setup:** {...}
- **Do:**
  1. {...}
- **Expect:** {...}
- **Confirm:** {...}

## 4. Persistence

### XX-05 · State survives save, quit and reload
- [ ] **Result:** not run
- **Setup:** The state from XX-03 is in place.
- **Do:**
  1. Save, quit to the desktop, relaunch, load that save.
- **Expect:** {The same state: values, positions, items.}
- **Confirm:** {Where to look.}

## 5. Regressions and compatibility

### XX-06 · {A bug fixed earlier, or a known trap}
- [ ] **Result:** not run
- **Setup:** {...}
- **Do:**
  1. {...}
- **Expect:** {...}
- **Confirm:** {...}

## 6. Removal

### XX-07 · Save loads with the mod removed
- [ ] **Result:** not run
- **Setup:** A save made with the mod active, and a backup of it.
- **Do:**
  1. Disable or delete the mod, launch, load the save.
- **Expect:** The save loads. Mod content is gone or inert. No error screen, no stuck state.
- **Confirm:** Screen and log.

## 7. Performance spot check

### XX-08 · Frame rate and memory stay steady
- [ ] **Result:** not run
- **Setup:** The busiest scene the mod affects, using the game's FPS counter.
- **Do:**
  1. Note FPS with the mod's feature idle, then active, for two minutes each.
- **Expect:** No drop of more than {N} FPS and no steady climb in memory.
- **Confirm:** Counter readings, written in the PASS line.

## Not covered here

{What unit tests prove, what play cannot show, what needs hundreds of runs. One line each, with why.}

## Bugs

_None yet._

<!-- Bug format (record mode writes these):
### BUG-1 · symptom in a few words
**Status:** Open · **Severity:** Major · **Test:** XX-03 (run 1)
- **Seen:** what the tester reported, in their words
- **Expected:** from the test
- **Evidence:** log excerpt (about 10 lines), with file name; or "nothing in the log"
- **Likely cause (a guess until fixed):** `file:line`: why
When a retest passes: **Status:** Fixed (verified run 2).
-->

## Run history

| Run | Date | Version | Tested | Result |
|---|---|---|---|---|
