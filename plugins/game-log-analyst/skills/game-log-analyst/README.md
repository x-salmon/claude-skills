# game-log-analyst

A Claude Code skill for any game's logs, modded or not. It finds the logs, copies them safely while the game is
still running, parses them into dated events, blames errors on the mod that caused them, and tells you which
problems are the likely cause of a crash and which are just noise.

Python 3.8+, standard library only.

## What it does

- **locate**: known log folders per engine on Windows, Linux and macOS, including Steam libraries on any drive,
  Proton prefixes, and Unity's `AppData/LocalLow/<Company>/<Game>`.
- **snapshot**: copies logs the game still has open, without a half-written last line, and records the real
  last-write time so time-of-day stamps can be turned into real times.
- **parse**: events as JSON and CSV (errors, warnings, exceptions with stack traces, crashes, mods loaded, mod
  load failures, missing dependencies, version mismatches).
- **triage**: dedupes repeated problems, finds the first occurrence, detects crashes, and sorts problems into
  likely cause, unclear and probably harmless, each with the reason.
- **timeline**: per log and session, plus a chronological highlights table.

## Profiles

Unity (`Player.log`), Unreal (`Saved/Logs`), Minecraft Java (`latest.log`, crash reports, Fabric and Forge),
Source engine (console and SourceMod), Godot, BepInEx, MelonLoader, SMAPI (Stardew Valley), Bethesda Papyrus
(Skyrim, Fallout 4, Starfield), and a generic fallback that detects timestamp formats and ERROR/WARN/Exception
lines for anything else. See `references/` for each. To add a game, see `references/adding-a-profile.md`.

## Quick start

```
python -I scripts/gla.py locate --profile bepinex --steam-name "Cool Game"
python -I scripts/gla.py triage --file "C:\Users\player\Games\Cool Game\BepInEx\LogOutput.log" --out out
python -I scripts/gla.py timeline --file latest.log --out out
python -I scripts/gla.py parse --log-dir "C:\Users\player\AppData\Roaming\.minecraft\logs" --out out
```

`--profile` defaults to `auto`, which recognizes each file by content and name. Add `--mod NAME` when the log
does not list its mods, `--tz` for stamps from another zone, and `--anchor FILE:LINE=TIME` when a file's
last-write time cannot be trusted.

## Install

As a Claude Code plugin from the marketplace, or copy `skills/game-log-analyst/` into `~/.claude/skills/`.

## Limits

- Triage verdicts are heuristics. A log cannot prove who wrote a line or why a game stopped, and mod blame is
  evidence (a loader tag, a stack frame, a file path), not proof.
- Loader wording (BepInEx, MelonLoader, SMAPI, SourceMod) varies by version; the patterns follow the wording of
  common versions and are loose on purpose. Check `references/` for what is matched.
- Logs without times (Unity, Godot, BepInEx) only give a window, not per-line times.
- Output folders hold full raw copies of the logs. Strip the `message` column and paths before sharing.

## Tests

```
python -m pytest tests -q
```

All fixture logs are invented; none come from real play sessions.

## License

MIT
