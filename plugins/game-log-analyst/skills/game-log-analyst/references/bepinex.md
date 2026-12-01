# BepInEx (`--profile bepinex`)

The Unity (Mono) mod loader. Log: `<game folder>/BepInEx/LogOutput.log`, the same path on Windows, Linux and
under Proton. Pass `--steam-name "<Game Folder>"` or `--game-dir`. Enable the console log or `LogOutput.log` in
`BepInEx/config/BepInEx.cfg` if it is missing.

## What it matches

Line shape: `[Level  :Tag] message`, for example `[Warning:Cool Plugin] low health`. Lines have **no times**; the
first line carries the build and a date, which becomes the window start.

- `[Message:   BepInEx] BepInEx 5.4.22.0 - Game (date)`: session start. BepInEx 6 writes the same banner under the
  `Preloader` tag, and the date may be month-first (`5/22/2025 8:53:40 AM`), day-first or year-first
  (`2023/1/21 2:02:06`); a day-first date is only read when it cannot be month-first, so it is ambiguous for days 1-12.
- `Loading [Name 1.0.0]` from BepInEx: mod loaded.
- `... [Name 1.0] ... missing dependencies: ...`: missing dependency.
- `Error loading [Name]`, `Could not load [Name]`, `Failed to load [Name]`: mod failed to load.
- `Plugin [Name] targets a wrong version of BepInEx`: version mismatch.
- `[Error  :Name]` and `[Warning:Name]` from a plugin's own tag: error/warning attributed to that plugin by its
  tag. The tags `BepInEx`, `Unity Log`, `Preloader`, `HarmonyX`, `MonoMod` and similar are the loader or the game,
  never a mod. BepInEx 6 adds `Il2CppInterop`, `Unhollower`, `BepInExPluginProvider`, `BepInEx.GUI`,
  `AssemblyPatcher`, `HookGenPatcher`, `FixPluginTypesSerialization` and `Detour`; these are loader tags too.
- Exceptions under the `Unity Log` tag (the game's own `Debug.Log`) are attributed through the stack trace that
  follows, which is how the plugin that threw is found: `Namespace.Class.Method () (at ...)` frames are matched
  to loaded plugin names.

## Limits

The wording above follows BepInEx 5; BepInEx 6 and plugins' own messages differ, so these patterns are loose.
A plugin that never prints `Loading [...]` is unknown to attribution unless you pass `--mod`. Crashes of the game
process are not written to this log (see the `unity` profile and Player.log).

## Fatal lines and recognition

`[Fatal  :   BepInEx] Unable to execute IL2CPP chainloader` (and `[Fatal  : Preloader] ...`, `[Fatal  :Unhollower] ...`)
is reported as a **crash** event: BepInEx itself gave up. The game process may have kept running without mods, so the
event note says so. A log that opens on a `Fatal` or `Error` line from `BepInEx`, `Preloader`, `Unhollower` or
`Il2CppInterop` (no banner) is still recognised as BepInEx.

Verified against real logs pasted in BepInEx issues (5.4 Mono, 6.0 be.4xx to be.735 IL2CPP): the banner, `Loading [..]`,
`Could not load [..] because it has missing dependencies`, `Error loading [..]: ...`, `Fatal` lines. A process crash
(`Fatal error. System.AccessViolationException`) appears in the console, not in `LogOutput.log`; users paste it below
the log, and it is not a log line.
