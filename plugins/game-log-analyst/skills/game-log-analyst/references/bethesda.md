# Bethesda Papyrus (`--profile bethesda`)

Skyrim, Fallout 4, Starfield and related games write Papyrus script logs only when logging is enabled in the
game's ini (`bEnableLogging=1`, `bEnableTrace=1`, `bLoadDebugInformation=1` under `[Papyrus]`).

## Where the logs are

`Documents\My Games\<Game>\Logs\Script\Papyrus.0.log` (`.1`, `.2` are older). Under Proton the folder is in the
prefix's Documents. Pass `--game "<Game folder name>"`, for example the name under `My Games`.

## What it matches

Line shape: `[11/30/2026 - 12:00:00AM] error: message` (month first, 12-hour clock, local time).

- `Papyrus log opened`: session start.
- `error:` lines: error; `warning:` lines: warning. The `stack:` block and the indented stack lines below are
  attached as the trace.
- Script names in the message or stack (`Name.psc`, `script Name`) are listed in `detail.scripts`.
- Known harmless: `Property X on script Y attached to Z cannot be initialized because the script no longer
  contains that property`. A saved game holds a property that a removed or updated mod script no longer has.

## Limits

Papyrus does not list mods, so errors are blamed on a mod only through `--mod NAME` (matched when the name appears
in the message, for example a script called `CoolMod_Quest`). Papyrus logs are often flooded with repeated
warnings; triage groups them and treats repeats as noise. Starfield and Skyrim SE use the same shape.
