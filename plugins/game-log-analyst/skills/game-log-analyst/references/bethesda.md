# Bethesda Papyrus (`--profile bethesda`)

Skyrim, Fallout 4, Starfield and related games write Papyrus script logs only when logging is enabled in the
game's ini (`bEnableLogging=1`, `bEnableTrace=1`, `bLoadDebugInformation=1` under `[Papyrus]`).

## Where the logs are

`Documents\My Games\<Game>\Logs\Script\Papyrus.0.log` (`.1`, `.2` are older). Under Proton the folder is in the
prefix's Documents. Pass `--game "<Game folder name>"`, for example the name under `My Games`.

## What it matches

Line shape: `[11/30/2026 - 12:00:00AM] error: message` (month first, 12-hour clock, local time). Starfield logs
have been seen with a bare 24-hour time instead, `[11:41:24] error: message`; those are read as time of day
(anchored on the file's last write, so use `--anchor` for a copied file).

- `Papyrus log opened`: session start.
- `error:` lines: error; `warning:` lines: warning. The `stack:` block and the indented stack lines below are
  attached as the trace.
- `Cannot open store for class "X", missing file?` (no level word): a warning, script name in `detail.scripts`.
- A mod's own `Debug.Trace` line, `[ModTag,!ERROR!,T=12.5]: text`: error (or warning for `WARN`) blamed on `ModTag`,
  only when the severity word sits inside the tag's own brackets. Other `[Tag]: text` lines are not events.
- Script names in the message or stack (`Name.psc`, `script Name`) are listed in `detail.scripts`.
- Known harmless: `Property X on script Y attached to Z cannot be initialized because the script no longer
  contains that property`. A saved game holds a property that a removed or updated mod script no longer has.

## Limits

Papyrus does not list mods, so errors are blamed on a mod only through `--mod NAME` (matched when the name appears
in the message, for example a script called `CoolMod_Quest`). Papyrus logs are often flooded with repeated
warnings; triage groups them and treats repeats as noise. Starfield and Skyrim SE use the same shape.

## Crash verdict

The first lines of a Papyrus log say it is "a script log only and does not contain information on any other part of
the game, including crashes". Triage therefore never reports a possible crash from an error near the end of this log
and says the file cannot rule a crash in or out; look at the script extender's log or a crash dump instead.

## Recognition

A file is recognised by `Papyrus log opened`, by three or more stamped lines in its first 20 (a pasted excerpt with
no header, and a renamed file), or by a file name containing `papyrus`. Verified against real Fallout 4 and Skyrim
Papyrus excerpts and a Starfield excerpt posted in public issues.
