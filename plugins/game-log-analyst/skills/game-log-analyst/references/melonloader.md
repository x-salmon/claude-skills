# MelonLoader (`--profile melonloader`)

The Unity (Mono and IL2CPP) mod loader. Log: `<game folder>/MelonLoader/Latest.log`; older runs live under
`MelonLoader/Logs/` (or `<game folder>/Logs`) as date-named files. Pass `--steam-name` or `--game-dir`.

## What it matches

Line shape: `[12:00:00.123] [ERROR] [Cool Mod] message`: a time of day (anchored on the file's last write; its banner has no date), an
optional level, an optional mod tag.

- `MelonLoader v0.6.1 ...`: session start.
- A `Mods (N):` block followed by `Name v1.0.0` and `by Author` lines: mods loaded.
- `Failed to load mod 'Name': ...` (and `plugin`/`melon`): mod failed to load; reported as a missing dependency
  when the message mentions a missing dependency or reference.
- Incompatible / requires-version messages: version mismatch.
- `[ERROR] [Name]` and `[WARNING] [Name]`: attributed to that mod by its tag. The tags `MelonLoader`,
  `Il2CppAssemblyGenerator`, `Harmony`, `Il2CppInterop` and similar are the loader, never a mod.
- Exceptions from the loader tag with a stack trace are attributed through frames (`at Namespace.Class.Method`)
  to the mods in the `Mods (N):` block.

## Limits

MelonLoader's exact wording changes between versions; the failure and block patterns are loose and may miss a
phrasing. Check `events.json` for lines the profile did not classify and pass `--mod` for mods it did not list.
