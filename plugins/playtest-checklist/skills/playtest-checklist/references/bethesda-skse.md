# Bethesda games and SKSE (Skyrim, Fallout)

## Logs
- Script extender logs (SKSE or F4SE) are under `Documents/My Games/<game>/SKSE` (or F4SE). Each plugin may write its own log there.
- Papyrus logs are off by default. Turn them on in the game's INI (`[Papyrus]` with `bEnableLogging=1`, `bEnableTrace=1`, `bLoadDebugInformation=1`); logs then appear under `Logs/Script/Papyrus.0.log`. Confirm the exact keys for the game version.

## Debug access
- Console with the tilde key. Common: `coc <cell>` to travel, `player.additem <id> <n>`, `tgm` for god mode, `help "<name>"` to find IDs, `sqv <quest>` and `getstage <quest>` for quests, `player.placeatme <id>` to spawn.
- Quote form IDs and editor IDs exactly as the plugin defines them.

## Load check
- The plugin (`.esp`, `.esm`, `.esl`) must be active in the load order; check the mod manager and the in-game Mods menu.
- The script extender log lists loaded DLL plugins and any that failed.
- A version mismatch between the game executable and the extender is the first thing to check when a DLL plugin does not load.

## Persistence and removal (the big traps)
- Papyrus scripts attach to saves. Removing a scripted mod mid-playthrough can leave orphaned script instances. Test with a throwaway save, and run the removal check on a copy.
- Test a new game and an existing save; many bugs appear only on one.
- Test time passing: waits, update events and cell loads happen at specific moments. Say how many in-game hours or days a check needs.

## Compatibility
- Load order matters. Say the order used. Test with the patches or overhauls players commonly run.
