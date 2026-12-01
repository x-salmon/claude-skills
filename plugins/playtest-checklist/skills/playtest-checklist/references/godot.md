# Godot

## Logs
- Editor: the Output and Debugger panels.
- Exported build: `user://logs/godot.log`, on Windows under `%APPDATA%\Godot\app_userdata\<project name>\logs`. Make sure file logging is enabled in Project Settings (`debug/file_logging/enable_file_logging`).
- Run a build from a terminal to see `print()` output live. `--verbose` adds engine detail.

## Debug access
- Input actions named `debug_...` in `project.godot` are typical debug keys; scaffold lists them.
- `OS.is_debug_build()` and `OS.has_feature("debug")` gate cheats: a release export may lack them. Say which export each check uses.

## Load check
- Test an exported build as well as the editor run. Missing resources, wrong `res://` paths and case-sensitive file names fail only in exports (especially on Linux).
- `push_error` and `push_warning` lines appear in the log with a stack trace; copy their text from the source for Log fields.

## Persistence
- Saves live under `user://`. The check should name the folder and say how to clear it for a clean start.
- Test: save, quit, relaunch, load. Also test loading a save from the previous build.

## Traps
- Autoloads and scene changes: test the first scene after a change, and returning to the menu then starting again (leftover state).
- Window focus, resize and pause: `get_tree().paused` bugs show up only in play.
