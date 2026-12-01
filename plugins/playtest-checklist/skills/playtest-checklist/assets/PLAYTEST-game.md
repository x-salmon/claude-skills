# Playtest: {Game name} build {version or commit}

{One sentence: what the game is, in the player's words.}

**Kind:** game · **Engine:** {Godot / Unity / Unreal / ...} · **Platform:** {Windows / Linux / console}
**Status:** 0 passed · 0 failed · 0 blocked · {T} not run (of {T})
**Script:** written {YYYY-MM-DD} from {README / design doc} at build {version} · **Last run:** never

**Quick pass (about {N} min):** XX-01, XX-02, ... The riskiest parts first.

<!--
Results: see PLAYTEST-mod.md for the full result-line format. PASS always carries what was seen.
Replace XX with a 2-5 letter prefix from the game name. IDs never change.
Check with: python <skill dir>/scripts/playtest.py validate PLAYTEST.md --source <project folder>
-->

## Before you start

- [ ] Test the exported build, not the editor: {export preset / build number}. Note whether it is a debug or release build.
- [ ] Back up or clear save data: `{save folder}`.
- [ ] Log file location: `{log path}`; logging enabled: {yes/no}.
- [ ] {Debug keys or cheats, and how to turn them off.}
- [ ] Hardware and OS noted in Run history.

**Debug keys and commands (exact names):**

| Key or command | What it does |
|---|---|
| `{key}` | {effect} |

## 1. Install and launch

### XX-01 · Build launches to the main menu
- [ ] **Result:** not run
- **Setup:** A clean copy of the build on a machine without the editor if possible.
- **Do:**
  1. Launch the build.
  2. Wait for the main menu.
- **Expect:** The main menu appears within {N} seconds. Audio plays. No error dialogs.
- **Confirm:** Screen and log.
- **Log:** bad: `{error line copied from the source or a real log}`

## 2. Core loop

### XX-02 · {Core loop works end to end}
- [ ] **Result:** not run
- **Setup:** New game.
- **Do:**
  1. {Physical action.}
- **Expect:** {What a person will see and hear, with exact text in quotes.}
- **Confirm:** {Where to look.}

## 3. Progression and content

### XX-03 · {Each level, quest or item that can be reached}
- [ ] **Result:** not run
- **Setup:** {Debug skip or save to start from.}
- **Do:**
  1. {...}
- **Expect:** {...}
- **Confirm:** {...}

## 4. Save and load

### XX-04 · Progress survives quit and relaunch
- [ ] **Result:** not run
- **Setup:** Mid-game state with known values (note them).
- **Do:**
  1. Save, quit, relaunch, load.
- **Expect:** The noted values match.
- **Confirm:** Screen.

### XX-05 · Old save still loads after an update
- [ ] **Result:** not run
- **Setup:** A save from the previous build.
- **Do:**
  1. Load it in the new build.
- **Expect:** It loads, or the game explains clearly that it cannot.
- **Confirm:** Screen and log.

## 5. Settings and input

### XX-06 · Settings persist and apply
- [ ] **Result:** not run
- **Setup:** Main menu, options screen.
- **Do:**
  1. Change resolution, volume and one control binding. Relaunch.
- **Expect:** All three are as set. The remapped control works in play.
- **Confirm:** Screen.

## 6. Edge cases

### XX-07 · Alt-tab, pause and resize do not break the game
- [ ] **Result:** not run
- **Setup:** Mid-game.
- **Do:**
  1. Alt-tab away for a minute, return; pause and resume; resize the window.
- **Expect:** Play continues. Timers, audio and input behave.
- **Confirm:** Screen.

## 7. Performance spot check

### XX-08 · Frame rate holds in the heaviest scene
- [ ] **Result:** not run
- **Setup:** The heaviest scene, FPS counter on.
- **Do:**
  1. Play two minutes.
- **Expect:** At least {N} FPS, no growing stutter, memory steady.
- **Confirm:** Write the readings in the PASS line.

## 8. Uninstall

### XX-09 · Uninstall leaves no broken state
- [ ] **Result:** not run
- **Setup:** Installed build with saves.
- **Do:**
  1. Uninstall, reinstall, launch.
- **Expect:** Saves are kept or cleanly removed, as designed. No crash on first launch.
- **Confirm:** Screen.

## Not covered here

{Balance, long-run economy, anything needing many hours. One line each, with why.}

## Bugs

_None yet._

## Run history

| Run | Date | Version | Tested | Result |
|---|---|---|---|---|
