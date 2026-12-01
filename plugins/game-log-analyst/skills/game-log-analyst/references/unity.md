# Unity (`--profile unity`)

## Where the logs are

| OS | Player.log |
|---|---|
| Windows | `%USERPROFILE%\AppData\LocalLow\<Company>\<Game>\Player.log` (and `Player-prev.log`) |
| Linux | `~/.config/unity3d/<Company>/<Game>/Player.log` |
| macOS | `~/Library/Logs/<Company>/<Game>/Player.log` |
| Proton | the Windows path inside `steamapps/compatdata/<appid>/pfx/drive_c/users/steamuser/` |

`<Company>` and `<Game>` are the studio and product names from the game's build settings; pass `--company` and
`--game`. The Unity editor writes `Editor.log` under `%LOCALAPPDATA%\Unity\Editor` (Windows),
`~/Library/Logs/Unity` (macOS) or `~/.config/unity3d/Editor` (Linux).

## What it matches

- `Initialize engine version: 2021.3.8f1 (...)`: session start, with the engine version.
- Lines starting `SomethingException:`: exception, with the stack that follows (`at ...`, `Namespace.Class:Method (...)`,
  `(Filename: ... Line: N)`) attached as the trace.
- `Crash!!!`, `Caught fatal signal`, `Unhandled Exception:`: crash.
- `ERROR:`/`Error:` lines: error. `WARNING:`/`Warning:` lines: warning.
- Known harmless: `Fallback handler could not load library ...` (Unity probes optional native libraries).

## Limits

Player.log has no per-line times. The window ends at the file's last write; the start is unknown. Mods are not
listed by Unity itself: a modded Unity game usually also has a BepInEx or MelonLoader log (use those profiles
for mod loading) and exceptions in Player.log can still be blamed on a mod by namespace if you pass
`--mod NAME`.
