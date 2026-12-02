---
name: mod-release-packager
description: Turn a finished game mod into a release for any game or loader. Detects the mod type (Thunderstore, BepInEx, MelonLoader, SMAPI, Minecraft Fabric/Forge/NeoForge, Steam Workshop, Nexus, generic), validates the manifest, icon and preview sizes, version consistency, forbidden files, secrets and personal paths, bumps the version everywhere at once, drafts a Keep-a-Changelog entry from git or by hand, and builds a deterministic zip with sha256 plus platform release notes (Thunderstore README, Nexus BBCode, Steam Workshop markup). Use whenever the user wants to release, publish, upload, package, zip or ship a mod, asks "is this ready to upload", "bump the version", "write the changelog", "why does Thunderstore reject my zip", or mentions manifest.json, icon.png 256x256, mods.toml, fabric.mod.json, SMAPI UniqueID or a Workshop preview image.
---

# Mod release packager

A mod that works can still be rejected or break on install: a 255-pixel icon, a manifest nested one folder too deep, a version that says 1.2.3 in one file and 1.2.0 in another, a `.pdb` that leaks a home directory. This skill finds those before the upload and builds the zip the same way every time.

Helper: `python <skill dir>/scripts/mrp.py <command> <project folder>`. Python 3.8+, standard library only. Add `--json` to `detect` and `check` for machine-readable output.

## Workflow

1. **Detect.** `mrp.py detect <project>` lists every target it recognises, the main version, and which package type it would build. A project can be several things (a BepInEx plugin shipped on Thunderstore and Nexus). If detection is wrong, read the manifest by hand before going on.
2. **Check.** `mrp.py check <project>`. Errors block a release; warnings are judgment calls; notes are FYI. Fix errors, then re-run. `--strict` makes warnings fail too. After building, `mrp.py check --zip <file> [--target KIND]` re-validates the finished archive.
3. **Bump.** `mrp.py bump <project> patch|minor|major|X.Y.Z --dry-run` shows a diff; drop `--dry-run` to apply. Every version location is rewritten together (manifest, csproj Version/AssemblyVersion, BepInPlugin/MelonInfo/version constants, mods.toml, gradle.properties, README "Version:" lines, changelog `[Unreleased]`). Writes are all-or-nothing.
4. **Changelog.** `mrp.py changelog <project> --version 1.3.0` drafts an entry from commits since the last tag (conventional commits: `feat` Added, `fix` Fixed, `perf`/`refactor` Changed, `!` or `BREAKING CHANGE` flagged; `chore`/`docs`/`test`/`ci` skipped unless `--all`). Without git, pass `--entry "fix: ..."` (repeatable) or `--from-file notes.txt`. `--write` inserts it into `CHANGELOG.md`. Read the draft: commit messages are not release notes, so rewrite anything a player would not understand.
5. **Package.** `mrp.py package <project> --target auto|thunderstore|smapi|minecraft|workshop|nexus|all --out dist`. It runs the check first and refuses on errors (`--force` overrides, say so if you use it). Output: the zip (or jar, or Workshop staging folder), `.sha256`, and a notes file for the platform.

## Rules

- Never `--force` past a secret-file or secret-content error. Remove the secret and rotate it if it was ever committed.
- Do not invent platform rules from memory. The `references/` files record what was confirmed and what is uncertain; for anything marked uncertain, tell the user to confirm on the platform's own page before relying on it.
- Run `bump` with `--dry-run` first on a project the user has not seen it run on, and show the diff.
- A DLL is only packaged if it exists. If the check says no built DLL was found, ask the user to build a Release configuration or pass `--dll`; do not ship source as a substitute.
- Personal paths in output are bugs: a `C:\Users\<name>\` string in a README, config or DLL means a real name ships to every player.
- Packaging does not upload. Uploading needs the user's own account; hand over the zip, the sha256 and the notes file.

## What `package` produces

| Type | Layout | Notes file |
|---|---|---|
| `thunderstore` | `manifest.json`, `icon.png`, `README.md` (generated if missing), optional `CHANGELOG.md` at the zip root; built DLL under `plugins/` | `-release-notes.md` |
| `smapi` | one top folder holding `manifest.json` and the DLL/assets | none |
| `minecraft` | copies the newest non-sources jar from `build/libs`, checks `fabric.mod.json` or `META-INF/mods.toml` inside | `-modrinth.md` |
| `workshop` | staging folder (content only, preview and metadata left out), sha256 list, optional `workshop_item.vdf` with `--appid` | `-description.txt`, `-changenote.txt` (Steam markup) |
| `nexus` | BepInEx mods wrapped in `BepInEx/plugins/<Name>/`, MelonLoader in `Mods/`, otherwise the payload as is (`--wrap DIR` to nest) | `-description.bbcode` |

Zips are deterministic: sorted entries, forward slashes, fixed timestamps (1980-01-01 or `--epoch` / `SOURCE_DATE_EPOCH`), fixed permissions, so the same inputs give the same sha256. Excluded by default: `.git`, `obj`, `bin`, `dist`, IDE folders, `.user`, `Thumbs.db`, `.env`/keys, backups, logs, `.pdb` (`--include-pdb`), and source files when the payload is the project root (`--include-source`). Add more with `--exclude GLOB`.

## References

Read the one that matches the target before advising on its rules:
`references/thunderstore.md`, `nexus.md`, `steam-workshop.md`, `smapi.md`, `minecraft.md`, `bepinex-melonloader.md`, and `release-checklist.md` (human steps no script can do: clean-install test, screenshots, permissions, upload order).

## Limits

The checks cover structure and metadata, not behaviour: it cannot know the mod works. Pair it with a manual playtest before releasing. Workshop metadata files (`workshop.json`) are a convention of this skill, not a Steam format; `.vdf` files follow SteamCMD's `workshopitem`.
