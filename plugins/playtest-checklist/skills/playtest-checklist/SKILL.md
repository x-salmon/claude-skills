---
name: playtest-checklist
description: Write a manual test plan (PLAYTEST.md) for a game mod, game build or app, then record the results with evidence. Reads the project (README, design docs, source, config, debug commands, recent commits, mod manifest) and writes step-by-step checks with IDs, checkboxes, exact debug labels, expected results and real log lines; in record mode it marks pass, fail or blocked from the user's report or a pasted log and turns failures into bugs. Use whenever something is "built, needs testing", "installed, needs an in-game test", or the user asks to write a test plan, QA checklist or playtest script for their mod or game or app, or says how a session went ("TS-03 failed", "record my playtest results", "1 to 6 passed"). Works for any engine or loader (Unity, BepInEx, MelonLoader, Unreal, Godot, Minecraft Forge/Fabric/NeoForge, Skyrim/SKSE, Source, Stardew SMAPI, RimWorld) and for ordinary apps.
---

# Playtest checklist

Code can pass every automated test and still do nothing in the real game or app: a hook never fires, a label shows its raw key, a patch target is missing. Only a person using it finds that, and a person's time is the scarce resource. This skill makes each minute count. It writes a script where every check says how to get there fast, what exactly should happen, and where the proof is. Afterwards it turns "it didn't work" into a bug someone can fix.

Two modes. Pick by what the user is doing:

- **Write**: no PLAYTEST.md yet, or the user wants one written or refreshed.
- **Record**: the user is reporting how a session went.

If both apply ("I tested it, and add tests for the new feature"), record first, then update.

## Rules that never bend

1. **Never mark a check passed without evidence.** A tick means a person saw it work, and the PASS line says what they saw. "Didn't get to it" stays `not run`. A check that could not run because of an earlier failure is BLOCKED, not FAIL.
2. **Never invent log lines.** Every text in a Log field is copied from the source code or from a real log. If the code logs nothing on success, write `none on success`. A made-up line makes a working feature look broken.
3. **Quote debug labels and on-screen text exactly**, copied from the source or localization file.
4. **The checks follow the code.** When docs and code disagree, the check follows the code and the disagreement goes in the "Plan vs build" table.
5. **IDs never change.** The user will say "TS-07 failed" weeks later.
6. **The log is evidence, not the verdict.** The user saw the screen; you did not. If a log contradicts their report, keep their verdict and add a note.
7. **No personal paths in the file.** Write `%USERPROFILE%\...` or `C:\Users\player\...` style paths. PLAYTEST.md may be shared or published.

## Game and app facts first

Before writing any check, learn how this project is run: where its logs are, how to open debug tools, how to tell the mod or build loaded. Run the helper, then read the matching reference:

```
python <skill dir>/scripts/playtest.py scaffold <project folder> --format md
```

It reports the project kind and loader, manifests (package copies folded into one), screens and windows (XAML), debug commands and buttons, config keys (with the on-screen option name when the code names a localization key), user-visible strings (code, XAML, localization files, one language), log calls (a joined variable shows as `{…}`), load-line candidates, files and registry values the app touches, build scripts, features listed in docs, recent commits, and known log locations. Each has file and line. It skips dot folders (such as `.claude/worktrees`, which hold duplicate checkouts), tests, tools and other-language files. A NOTE line says when a list was cut; grep the project for the rest. Treat it as a head start, not the whole picture.

Loader detection covers BepInEx, MelonLoader, SMAPI, RimWorld, Forge, Fabric, SKSE, and mods whose entry class implements a loader interface (`IMod`, `IUserMod`, `IModApi`, `KSPAddon`) with or without an XML manifest. Desktop .NET apps are read from the `.csproj` (WPF, WinForms) and report no loader log; their proof is the screen, the app's data file, and Event Viewer.

References in `references/`: `unity-bepinex-melonloader.md`, `unity-interface-loader.md`, `dotnet-desktop.md`, `unreal.md`, `godot.md`, `minecraft-loaders.md`, `bethesda-skse.md`, `source-engine.md`, `stardew-smapi.md`, `rimworld.md`, and `manual-qa-technique.md` (how to design the checks; read it for any project). If the log location or load confirmation is still unknown after the reference and the project docs, ask the user. A script built on a wrong log path wastes a session.

## Write mode

### 1. Gather

Read in this order: README and design docs and the manifest; the entry point (hooks, debug buttons, options, patches); then grep for the rest (log calls, config, localization). For each check, read only the code path that decides its expected result. Skip build output, art, mockups and simulations. Skim existing unit test names to see what is already proven; maths and odds belong there, not in play.

### 2. Choose and order the checks

Order so an early failure stops the session early:

1. **Install and load**: active, right version, no load errors, new game and existing save.
2. **Main path**: the core feature end to end by the fastest route.
3. **Branches and outcomes**: every choice, ending, option value.
4. **Extras**: upgrades, settings, secondary features.
5. **Over time**: next-day effects, cooldowns. Say how long each needs.
6. **Persistence**: save, quit, reload.
7. **Compatibility**: with other mods, other platforms, older saves.
8. **Performance spot check**: frame rate or response time, memory trend.
9. **Regressions**: one check per past bug fix or known trap.
10. **Removal**: disable or uninstall, then load what it touched.

Pick a **Quick pass** of 6 to 10 checks covering the riskiest parts (custom UI, patched game code, anything that can lock progress or corrupt a save) for a one-session tester. Write an honest time estimate. Anything play cannot show goes under "Not covered here" with the reason.

### 3. Write each check

Use the block from the template (`assets/PLAYTEST-mod.md`, `PLAYTEST-game.md` or `PLAYTEST-app.md`, by project kind):

```markdown
### LM-02 · Debug button places a lantern
- [ ] **Result:** not run
- **Setup:** Load the save in a quiet area. Debug menu entry "Lantern: spawn lantern at feet".
- **Do:**
  1. Open the debug menu.
  2. Press "Lantern: spawn lantern at feet".
- **Expect:** A toast reads "Lantern placed. Oil lasts 10 minutes." and a lit lantern stands at the player's feet.
- **Confirm:** Screen.
- **Log:** expect `Spawned lantern at player position`
```

- **Setup**: starting state and the fastest route there; how to force chance outcomes.
- **Do**: physical actions with keys and buttons named as the game shows them.
- **Expect**: something a person can see: exact text in quotes, numbers, and what must not happen. "Works correctly" is not an expectation.
- **Confirm**: where to look (screen, menu, next-morning log, counter).
- **Log**: backticked literal text. `expect` lines should appear; lines after `bad:` mean failure. `{...}` stands for variable parts. A `bad:` line must name this mod or app (its prefix, ID or keys); generic game lines appear for other reasons and report failures that never happened. Every span needs some fixed text.
  - A line the **game or loader** prints (load line, "key not found" warnings) is not in the project source. Copy it from a real log and add `(game)` or `(loader)` right after the span: `` expect `Initialized: Lantern v1.2.0` (loader) ``. Validate skips the source check for these; pass `--log <real log>` to check them against that log. With no real log yet, say so in the Setup and tag it anyway; the first run confirms it.
  - Code often builds a log line from pieces (`"[Tag] " + what + " failed: "`). Write the variable part as `{…}`, as scaffold shows it. Validate only warns when text is found as joined pieces.
  - Apps with no log: leave out `Log:` and use Confirm (screen, the data file's contents, Event Viewer).

### 4. Save, validate, report

Write `PLAYTEST.md` in the project root. Fill the status line, quick pass, "Before you start" (backup path, install check, debug access, every debug button with its exact label), "Plan vs build", the checks, "Not covered here", an empty Bugs section and an empty Run history. Then:

```
python <skill dir>/scripts/playtest.py validate PLAYTEST.md --source <project folder>
```

`--source` confirms every Log span is text found in the project files. Fix every error; read the warnings. If a PLAYTEST.md already exists, read it first, keep every check (reworded into this format) and every recorded result, and ask before overwriting a result you cannot map.

Refreshing after changes: keep IDs and results, add checks for new features, mark removed ones `RETIRED`, and flag passes whose code changed: `PASS (run 1, v1.0.0; code changed since, retest): <evidence>`.

Tell the user briefly: how many checks in which sections, the quick-pass IDs, plan-vs-build disagreements, and anything you found no way to observe.

## Record mode

### 1. Read the logs first

Many games replace their log on next launch, so evidence is lost once the user retests. If a log is available, read it before anything else (the optional `game-log-analyst` skill can snapshot a locked log and parse it into events). Check the log's last-written time against when the user says they played; an older copy such as `Player-prev.log` or `latest.log.gz` may hold the session. Search for the load line and for each `expect` and `bad:` text from the script.

### 2. Map the report to checks

Match each statement to an ID by number or description. Take ranges at their word ("1 to 7 fine" passes 1 to 7) unless a check in the range could not have run. A statement matching no check is still a finding: record it as a bug with **Test:** found outside the script, and add a check. Too vague to judge: ask. A shared log line (a guard that many checks run through) is attached only to the check that matches both the user's report and the first frame of the stack trace.

### 3. Update results

| Status | Line |
|---|---|
| Pass | `- [x] **Result:** PASS (run 2): <what was seen>` |
| Fail | `- [ ] **Result:** FAIL (run 2): <what they saw> -> BUG-3` |
| Blocked | `- [ ] **Result:** BLOCKED (run 2): <why, e.g. needs LM-04>` |
| Skipped | `- [ ] **Result:** SKIPPED (run 2): <reason>` |

Evidence is the user's own description ("toast showed the right text") or a log line. If the user says only "passed" with nothing else, ask what they saw, or record it as `PASS (run 2): reported passed by tester, no detail` and say so in your reply. The run number is one more than the last Run history row.

### 4. Turn failures into bugs

For every FAIL and every finding outside the script, add a bug using the format in the template. **Title**: the symptom, not a guessed cause. **Severity**: Blocker (crash, lost or broken save, cannot continue), Major (feature does not work), Minor (works but looks or reads wrong). **Seen**: the user's words. **Evidence**: log lines with file and line (about 10 at most), or "nothing in the log". **Likely cause**: `file:line` and one line why, labelled a guess. A bug that fails again gets the new run added, not a duplicate. A bug whose test now passes becomes `Fixed (verified run N)`.

### 5. Finish

Recount the status line, add a Run history row (run, date, version, tests run, counts), then run:

```
python <skill dir>/scripts/playtest.py validate PLAYTEST.md
python <skill dir>/scripts/playtest.py status PLAYTEST.md
```

Reply briefly with counts, bugs (ID, severity, one line each) and the next checks worth running. Offer to start on the bugs; do not start unprompted, since the user may want to keep testing.

## Script reference

`scripts/playtest.py` is standard-library Python 3.8+.

| Command | Does |
|---|---|
| `scaffold <folder> [--format json\|md] [--out FILE]` | Gathers project facts with file and line. Reads, never writes into the project. |
| `validate <PLAYTEST.md> [--source DIR] [--log FILE] [--strict] [--json]` | Checks structure, unique IDs, result lines, evidence on every PASS, FAIL linked to a bug, bug fields, status-line counts, quick-pass IDs (the leading list only), Log spans (source, joined pieces, `(game)` tags). Warns when there is no load, persistence or removal check. Exit 1 on errors. |
| `status <PLAYTEST.md> [--json]` | Counts pass, fail, blocked, skipped, not run; lists failed, blocked, stale, open bugs and what is left of the quick pass. |

## Optional pairings

- **game-log-analyst**: for the load check and record mode, to copy a locked log safely and parse errors with timestamps. Not required; reading the log by hand works.
- **project-handoff**: after a run, its STATUS.md can cite PLAYTEST.md as the evidence that "built" features are verified.
