# Minecraft: Forge, Fabric, NeoForge

## Logs
- `logs/latest.log` in the game or instance folder. Forge and NeoForge also write `logs/debug.log`. Older logs are kept as dated `.log.gz` files.
- Crashes: `crash-reports/crash-<timestamp>-client.txt`; the "Suspected Mod" line is a hint, not proof.
- Launchers may use their own instance folder; find it in the launcher before reading logs.

## Manifests
- Fabric: `fabric.mod.json` (id, version, `depends`).
- Forge: `META-INF/mods.toml`. NeoForge: `META-INF/neoforge.mods.toml`.

## Load check
- The main menu mod list (Forge, NeoForge) or a mod-list mod (Fabric) shows the mod and version. The log lists loaded mods near the start.
- Game version and loader version must match what the mod was built for. Say both in "Before you start".
- Missing dependency errors appear on the loading screen or in the log before the world loads.

## Debug access
- Creative mode, cheats enabled in the world, `/give`, `/gamemode`, `/time set`, `/weather`, `/tp`, `/reload` for data packs, `/datapack list`, `/gamerule`.
- Use a flat or fixed-seed test world so setup is repeatable.

## Persistence and removal
- Test: save and quit to title, reopen the world. Chunks hold mod blocks and entities.
- Removal: remove the jar and open the world. Forge and NeoForge warn about missing registry entries; back up the world first.

## Traps
- Singleplayer (integrated server) hides client/server split bugs: test a dedicated server and a second client for networking.
- Mod interactions: test with the library mods this one depends on, then with a larger pack.
