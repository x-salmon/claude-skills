# SMAPI, Stardew Valley (`--profile smapi`)

## Where the logs are

| OS | Folder |
|---|---|
| Windows | `%APPDATA%\StardewValley\ErrorLogs\SMAPI-latest.txt` |
| Linux / macOS | `~/.config/StardewValley/ErrorLogs/SMAPI-latest.txt` |

`SMAPI-crash.txt` is kept from the last crash. SMAPI's own web log parser (smapi.io/log) is a good companion
when sharing a log.

## What it matches

Line shape: `[12:00:00 ERROR Cool Mod] message` (time of day anchored on the header's `Log started at` date, else the last write; levels TRACE, DEBUG, INFO,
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

SMAPI stamps local time of day only, but the header line `[21:43:27 TRACE SMAPI] Log started at
2024-04-22T01:43:27 UTC` gives that line's real UTC moment. The profile's `header_anchor` hook uses it (anchor kind
`header`), so a copied or restored file gets the right dates whatever its last-write time. The line's time of day is
local and the date is UTC, so the difference is the log's zone: a run on another PC's zone shows a skew and a
warning that blames the zone, not the file time. An explicit `--anchor` still wins; a log without that line (an
older SMAPI, a trimmed file) falls back to the file's last write. Verified against a real SMAPI 3.2 (Android) log and skipped-mods blocks from SMAPI
issues; newer SMAPI 4.x wording is covered only by the loose patterns above.
