# SMAPI, Stardew Valley (`--profile smapi`)

## Where the logs are

| OS | Folder |
|---|---|
| Windows | `%APPDATA%\StardewValley\ErrorLogs\SMAPI-latest.txt` |
| Linux / macOS | `~/.config/StardewValley/ErrorLogs/SMAPI-latest.txt` |

`SMAPI-crash.txt` is kept from the last crash. SMAPI's own web log parser (smapi.io/log) is a good companion
when sharing a log.

## What it matches

Line shape: `[12:00:00 ERROR Cool Mod] message` (time of day anchored on the last write; levels TRACE, DEBUG, INFO,
ALERT, WARN, ERROR; the bracketed name is the mod or `SMAPI`/`game`).

- `SMAPI 3.x with Stardew Valley 1.5.x on ...`: session start.
- `Loaded N mods:` then indented `Name 1.0.0 by Author | description` lines (stamped or not): mods loaded.
- The "Skipped mods" section lines `- Name 1.0 because ...`: a missing dependency when it says the mod needs
  something to be installed, a version mismatch when it mentions version, update or compatibility, otherwise a
  failed load.
- `ERROR`/`WARN` lines tagged with a mod's name: error/warning attributed to that mod.
- Exceptions with `at Namespace.Class.Method()` frames are attributed to the mod whose name matches the namespace.
- `The game crashed ...`: crash.

## Limits

The skipped-mods wording varies by SMAPI version; the patterns are loose. SMAPI does not print a shutdown line, so
a log that ends on an error is reported as a possible crash, not a certain one.
