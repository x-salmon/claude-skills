# Thunderstore

Confirmed against the official package-creation page (wiki.thunderstore.io, "Creating a package", checked 2026-12). The skill's `ts-*` checks implement exactly these.

## Zip root (case-sensitive)

- `manifest.json`, `icon.png`, `README.md` must be at the zip root, not inside a folder. Zip the files, not the folder (the most common rejection).
- `CHANGELOG.md` optional. Other mod files allowed. Soft size limit 10 GB.

## manifest.json

| Field | Rule |
|---|---|
| `name` | letters, digits, underscore only; max 128; shown with underscores as spaces |
| `version_number` | `Major.Minor.Patch`; each part a full number. No prerelease/build suffix |
| `website_url` | must be present; `""` allowed |
| `description` | max 250 characters |
| `dependencies` | list of `Team-Package-1.2.3` strings; copy from the package page's dependency string |

## icon.png

Exactly 256x256 PNG. Transparency allowed. Animated PNG valid but some pages show only frame one.

## README.md

UTF-8 Markdown, rendered on the package page.

## Layout for BepInEx packs

Folders such as `plugins/`, `patchers/`, `monomod/`, `core/`, `config/` map into the BepInEx tree. Do not add a top-level `BepInEx/` folder (the skill warns). DLLs loose at the zip root: handling is mod-manager specific, so the skill warns and places built DLLs under `plugins/`.

## Uncertain

- Whether every manager treats root-level DLLs as plugins: unverified, so avoid it.
- Per-community extras (some communities, e.g. different games' sites, add their own folder conventions): check the community's page.
- Dependency string versions must exist on the site; the skill cannot verify that offline.
