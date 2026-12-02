# Nexus Mods

Nexus has no manifest and no automated structure check, so the skill treats it as the "generic zip" target. Nothing here was verified against live pages (login-gated); treat as convention.

## What to upload

- One main file per version, a zip (7z/rar accepted by the site). Name it `<Mod>-<version>.zip`; the skill does this.
- Mirror the game folder so mod managers (Vortex, MO2) extract in place. For BepInEx: `BepInEx/plugins/<Mod>/<Mod>.dll`. For MelonLoader: `Mods/<Mod>.dll`. The skill wraps these automatically; use `--wrap DIR` for other games.
- Leave out Thunderstore-only files (`manifest.json`, `icon.png`); the skill does this when it detects a Thunderstore manifest.

## Description page

The mod page uses BBCode. `package --target nexus` writes `-description.bbcode` converted from README plus the latest changelog entry: headings to `[size][b]`, lists to `[list][*]`, code to `[code]`, links to `[url=]`. Tables, nested lists and images by relative path do not convert; review it.

## Other items

- Version field on the site should match the manifest/changelog version (the checks verify that).
- SMAPI mods: `UpdateKeys: ["Nexus:<id>"]` lets players see update alerts; the id exists only after the page is created, so add it in a follow-up release.
- Screenshots, categories, requirements and permissions are set on the site, not in the zip. See `release-checklist.md`.

## Uncertain

File size limits, accepted archive types and the BBCode tag set change; verify on the upload form.
