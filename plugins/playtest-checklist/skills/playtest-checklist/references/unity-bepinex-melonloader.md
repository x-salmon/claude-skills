# Unity, BepInEx and MelonLoader

Confirm paths and flags against the version under test; loaders change.

## Logs

| What | Typical location |
|---|---|
| Unity player log (Windows) | `C:\Users\player\AppData\LocalLow\<Company>\<Game>\Player.log`; previous run in `Player-prev.log` |
| Unity player log (Linux) | `~/.config/unity3d/<Company>/<Game>/Player.log` |
| Unity player log (macOS) | `~/Library/Logs/<Company>/<Game>/Player.log` |
| BepInEx | `BepInEx/LogOutput.log` in the game folder. Console window is optional; enable it in `BepInEx/config/BepInEx.cfg` |
| MelonLoader | `MelonLoader/Latest.log` in the game folder; older logs in `MelonLoader/Logs` |

The player log is replaced on the next launch. Copy it before relaunching to retest.

## Load check

- BepInEx prints the plugin list near the top of the log. Search for the plugin's name and version. The exact line is whatever the plugin's own `Logger.LogInfo` writes, so copy it from the source; do not write one from memory.
- MelonLoader prints each loaded mod with name, version and author. Check the same details against `MelonInfo` in the source.
- A mod that is missing from the list never loaded. Look for dependency errors and for a wrong loader build (Mono versus IL2CPP builds of the game need different loader builds).
- Version mismatch: after rebuilding, confirm the installed DLL's date; a stale DLL is the most common false failure.

## Config and persistence

- BepInEx writes `BepInEx/config/<plugin GUID>.cfg` on first run. Values you changed for testing must be restored afterwards; note defaults in "Before you start".
- MelonLoader keeps preferences in `UserData/MelonPreferences.cfg`.
- Test persistence with save, quit to desktop, relaunch, load. Static fields and scene objects do not survive; only what the mod writes into the save or its own file does.

## Debug access

Many games hide a console or debug menu behind a launch option, a config switch or a key. Find it in the game's docs or the mod's source (`AddDebugFunction`-style calls, console command registrations). Quote labels exactly.

## Traps worth a check

- Harmony patches: a patch target that no longer exists logs an error at load or fails silently. Check the log at load and test the patched behaviour in play.
- Hooks tied to scenes or days fire at specific times; the check must say when.
- Removal: delete the plugin and load a save it touched. Missing types in saves often cause errors or lost data.
