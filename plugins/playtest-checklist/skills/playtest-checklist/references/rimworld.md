# RimWorld

## Logs
- `Player.log` in the game's LocalLow data folder (Windows: `C:\Users\player\AppData\LocalLow\<Studio>\RimWorld by Ludeon Studios\Player.log`). Turn on Development mode in options to open the in-game log window with a stack trace per error.
- Red errors at load usually mean XML def problems; read them before play.

## Manifest
- `About/About.xml` holds `name`, `packageId`, `supportedVersions` and dependencies. Scaffold reads it. Loaded mod order is stored in `ModsConfig.xml`.

## Load check
- The Mods screen lists the mod and its load order. A new game and an existing save both need a check, since saves record their mod list and warn on a mismatch.
- Defs patched by XML or Harmony: after loading a map, check the affected thing exists and works.

## Debug access
- Development mode shows a debug actions menu: spawn things, set time, trigger incidents, finish work. Quote the menu label exactly.
- Use a small, fixed-seed colony for repeatable tests.

## Persistence and removal
- Test save, quit, reload. Many bugs are state not written to the save.
- Removal: loading a save after removing a mod that added defs produces errors; test on a backup copy.

## Traps
- Time-driven behaviour (days, seasons, raids): state how many days each check needs and how to skip time.
- Compatibility with other popular mods that patch the same defs; test alone, then with them.
