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
  when the reason mentions a missing extension, native, required plugin or dependency it is reported as a missing
  dependency. A plugin in a subfolder is printed as `folder
ame.smx`; the folder is dropped.
- `[SM] Unable to load extension "x.ext": ...`: the extension failed to load (reported as a mod failure).
- `[SM] Exception reported: ...` followed by `[SM] Blaming: x.smx` and `[SM] Call stack trace:` with `[N]` frames:
  one exception, the stack lines stay with it and the plugin SourceMod names is the blamed mod.
- `[SM] Error (line N, column N): ...` and `[SM] Fatal error ...`: error.
- `SourceMod error session started` / `Error log file session closed.`: session start / shutdown (SourceMod's
  `errors_*.log`, whose lines also carry the `L MM/DD/YYYY - HH:MM:SS:` stamp).
- `[ERROR] addons/<name>/lua/...:12: message` plus the numbered frames that follow: Lua error. Pass `--mod <name>`
  to blame the addon from the path (the folder under `addons/`).
- `Error`/`Warning` leading lines: error/warning. Known harmless: `Unknown command:`.

## Limits

Source games print a lot of console text (map loading, sounds). Only recognized shapes become events. Plugin
wording is matched loosely; SourceMod versions differ.

## Recognition and verification

A file with `L MM/DD/YYYY - ` stamps is Source. A captured `srcds_run` console (no stamps) is recognised from its
`srcds_run`, `Server restart in N seconds` or `[S_API FAIL]` lines; `Segmentation fault` there is a crash.
Verified against real SourceMod error-log excerpts (TF2, L4D2, CS:GO) and srcds output posted in public issues.
Not verified: a client `console.log` from a modern game, Garry's Mod Lua errors (`[ERROR] addons/...`), and
plugin-prefixed lines such as `[rtd.smx] text`, which are ordinary log messages and are not turned into events.
