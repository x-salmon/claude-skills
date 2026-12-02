# playtest-checklist

A Claude Code skill that turns "built, needs testing" into a manual test plan
a person can run, then records the results honestly. It works for game mods,
game builds and ordinary apps, on any engine.

- **Write**: reads the project (README and design docs, source, config, debug
  commands, recent commits, mod manifest) and writes `PLAYTEST.md`: check IDs,
  checkboxes, exact debug labels, expected results and real log lines.
- **Works on**: BepInEx, MelonLoader, SMAPI, Forge/Fabric, SKSE, mods that
  implement a loader interface, Godot, Unreal, Unity, and .NET desktop apps
  (WPF, WinForms).
- **Record**: takes your report or a pasted log, marks pass, fail or blocked,
  and files failures as bugs with repro steps.

## The rules it keeps

| Rule | Why |
|---|---|
| A check is never marked passed without evidence | A tick means a person saw it work |
| Log lines are never invented | They come from the source or a real log; `validate --source` checks this |
| Debug labels are quoted exactly | The tester can find the button on the first try |
| Every plan has a load check, persistence check and removal check | These are where mods and builds most often break |

## Install

As a plugin from the marketplace, or copy `skills/playtest-checklist` to
`~/.claude/skills/playtest-checklist`. Python 3.8+ is needed for the helper
script; nothing else.

## The helper script

```
python scripts/playtest.py scaffold <project folder> --format md
python scripts/playtest.py validate PLAYTEST.md --source <project folder> [--log <real log>]
python scripts/playtest.py status PLAYTEST.md
```

- `scaffold` gathers facts with file and line: manifest, debug commands, config
  keys, user-visible strings, log calls, features in docs, recent commits.
- `validate` checks structure, unique IDs, evidence on every PASS, FAIL linked to
  a bug, bug fields, status counts, and (with `--source`) that Log text exists.
- `status` summarises pass, fail, blocked and not run.

## Contents

- `SKILL.md`: the instructions Claude follows
- `assets/`: templates for a mod, a game build and an app
- `references/`: log locations, debug access and load confirmation for Unity
  with BepInEx or MelonLoader, Unreal, Godot, Minecraft loaders, Skyrim and
  SKSE, Source, Stardew SMAPI and RimWorld, plus manual-QA technique
- `scripts/`: the standard-library helper
- `tests/`: pytest suite on invented example projects (`python -m pytest tests -q`)

## Works well with

- **game-log-analyst** (optional): copies a locked log safely and parses it, for
  the load check and for record mode.
- **project-handoff** (optional): STATUS.md can point at PLAYTEST.md as the
  evidence that built features are verified.

## Limits

The script reads text sources with pattern matching. It will miss strings built
at runtime or kept in binary assets, so Claude still reads the code. Engine
notes name typical file locations and flags; confirm them against the version
you are testing.
