# Source engine

## Logs
- Launch option `-condebug` writes the console to `console.log` in the game's folder (the mod folder for older titles).
- `developer 1` (or higher) adds engine messages. `con_logfile <name>` can also log the console.

## Debug access
- Open the developer console (enable it in options or bind it). `sv_cheats 1` unlocks cheat commands.
- Common: `map <name>`, `noclip`, `god`, `give <item>`, `ent_create <class>`, `ent_fire`, `status`, `cl_showfps 1`, `net_graph 1`, `bind <key> <cmd>`.
- Servers: `rcon`, `changelevel`, `exec <cfg>`.

## Load check
- Add-ons and workshop content: check the add-on list, and that the map or entity appears in the console without "missing" or "unknown" errors.
- `Unknown command` or `Could not load` lines naming the add-on are the usual failure signs; copy exact text from a real console.

## Traps
- A singleplayer listen server hides networking bugs: test on a dedicated server with a second client.
- Map changes reset entities and re-run spawn code: test a level change and a save/load.
- Cvars set during testing persist in config files; list them in "Before you start" and restore defaults.
