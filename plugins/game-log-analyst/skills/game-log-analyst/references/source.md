# Source engine (`--profile source`)

Covers client `console.log` (written when the game launches with `-condebug`) and dedicated-server `L*.log`
files, including SourceMod plugin failures and Garry's Mod style Lua addon errors.

## Where the logs are

`<steam library>/steamapps/common/<Game Folder>/<mod folder>/console.log` for the client and
`<mod folder>/logs/L<date>.log` for a server. Pass `--steam-name "<Game Folder>"` or `--game-dir`.

## What it matches

- Server lines are stamped `L 11/30/2026 - 12:00:00: message` (month first, local time). Client `console.log`
  usually has **no times**; those events have no timestamp.
- `Log file started`: session start; `Log file closed`: shutdown.
- `Segmentation fault`, `Sys_Error`, `CUtlRBTree overflow`, `Engine Error:`: crash.
- `[SM] Plugin "x.smx" failed to load: ...` and `[SM] Unable to load plugin "x.smx": ...`: mod failed to load;
  when the reason mentions a missing extension, native or dependency it is reported as a missing dependency.
- `[SM] Exception reported`: exception.
- `[ERROR] addons/<name>/lua/...:12: message` plus the numbered frames that follow: Lua error. Pass `--mod <name>`
  to blame the addon from the path (the folder under `addons/`).
- `Error`/`Warning` leading lines: error/warning. Known harmless: `Unknown command:`.

## Limits

Source games print a lot of console text (map loading, sounds). Only recognized shapes become events. Plugin
wording is matched loosely; SourceMod versions differ.
