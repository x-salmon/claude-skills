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
  something installed (`requires mods which aren't installed (A: url; B: url)` lists the dependencies) or needs a
  mod "which couldn't be loaded"; a version mismatch when it mentions version, update, `no longer compatible` or
  compatibility; otherwise a failed load.
- The other "Found N mods with warnings" sections (heading, a dashes line, prose, then `- Mod` bullets): one warning per
  listed mod, attributed to it. When the prose says the player enabled "paranoid warnings" (`Accesses filesystem
  directly`) SMAPI itself calls the usage possibly innocent, so those are marked harmless.
- `The game crashed last time you played` and `make sure to share your SMAPI log`: a notice about the previous run,
  marked harmless; it is not a crash of this log.
- `ERROR`/`WARN` lines tagged with a mod's name: error/warning attributed to that mod.
- Exceptions with `at Namespace.Class.Method()` frames are attributed to the mod whose name matches the namespace.
- `The game crashed ...`: crash.

## Limits

The skipped-mods wording varies by SMAPI version; the patterns are loose. SMAPI does not print a shutdown line, so
a log that ends on an error is reported as a possible crash, not a certain one.

## Clock

SMAPI stamps local time of day only. The header line `Log started at 2020-02-24T01:53:18 UTC` is not used, so a
copied or restored file gets wrong dates (the log's end is pinned to the file's last write) and the run shows a clock
skew warning; pass `--anchor`. Verified against a real SMAPI 3.2 (Android) log and skipped-mods blocks from SMAPI
issues; newer SMAPI 4.x wording is covered only by the loose patterns above.
