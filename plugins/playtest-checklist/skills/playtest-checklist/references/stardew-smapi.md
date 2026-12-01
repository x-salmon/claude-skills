# Stardew Valley with SMAPI

## Logs
- Windows: `%APPDATA%\StardewValley\ErrorLogs\SMAPI-latest.txt` (after a crash, also `SMAPI-crash.txt`). Linux and macOS use `~/.config/StardewValley/ErrorLogs`.
- The log can be pasted into the SMAPI log parser website, which groups errors by mod.

## Manifest
- `manifest.json` with `Name`, `UniqueID`, `Version`, `MinimumApiVersion` and `Dependencies`. Scaffold reads it. The `UniqueID` is what appears in log lines and config files.

## Load check
- SMAPI prints a list of loaded mods with versions at startup. Check the mod and version there, and look for "skipped" or "failed to load" lines naming the mod.
- Content packs need their parent framework mod installed.

## Debug access
- The SMAPI console accepts mod commands registered with `ConsoleCommands.Add`. Game debug commands run through the `debug` command (for example `debug warp Farm 64 15`). Verify names in the version under test.
- Use a throwaway save with known money, season and day.

## Persistence and removal
- Test save and reload, and a day change (sleep) for anything that updates per day.
- Removal: load a save after removing the mod. Mods that add items or NPCs can leave errors; use a backup save.
- Multiplayer: test as host and as farmhand when the mod changes shared state.

## Traps
- Seasons and festivals change behaviour: say which date each check uses.
- Other mods that edit the same assets: test alone first.
