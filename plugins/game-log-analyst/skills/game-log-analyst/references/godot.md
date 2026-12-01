# Godot (`--profile godot`)

## Where the logs are

File logging must be enabled (Project Settings, Debug, File Logging). Logs go to `user://logs/godot.log`; older
runs are `godot<date>T<time>.log`.

| OS | Folder |
|---|---|
| Windows | `%APPDATA%\Godot\app_userdata\<Project>\logs` (or `%APPDATA%\<Project>\logs` with a custom user dir) |
| Linux | `~/.local/share/godot/app_userdata/<Project>/logs` (or `~/.local/share/<Project>/logs`) |
| macOS | `~/Library/Application Support/Godot/app_userdata/<Project>/logs` |

Pass `--game <Project>`.

## What it matches

Lines carry no times. `ERROR:`/`USER ERROR:`/`SHADER ERROR:`: error. `SCRIPT ERROR:`: exception (a runtime
script failure). `WARNING:`/`USER WARNING:`/`SCRIPT WARNING:`: warning. The indented `at: function (file:line)`
line that follows is attached as the trace. `Godot Engine v4.2.1...`: session start with the engine version.
`handle_crash: Program crashed with signal N`: crash.

Known harmless: `ERROR`/`WARNING` lines about resources, RIDs or ObjectDB instances still in use or leaked at
exit. They are printed while the game closes.

Mods: Godot has no standard mod loader. Pass `--mod <name>` and errors whose `res://mods/<name>/...` or
`user://mods/<name>/...` paths appear in the message or trace are attributed to it.
