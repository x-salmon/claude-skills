# SMAPI (Stardew Valley) mods

The official manifest wiki page could not be fetched while writing this skill (access blocked), so the field list is from memory plus the SMAPI mod-package docs, which confirm only that `Version` may be the token `%ProjectVersion%` (the build fills it from the csproj `<Version>`; the skill treats it as a placeholder). Re-check against the Stardew Valley wiki "Modding:Modder Guide/APIs/Manifest" before relying on edge cases.

## manifest.json fields

| Field | Skill check |
|---|---|
| `Name`, `Author`, `Version`, `Description`, `UniqueID` | required (error) |
| `EntryDll` | required for code mods, file existence checked (warning); content packs use `ContentPackFor` instead |
| `MinimumApiVersion` | recommended (warning), semver |
| `UpdateKeys` | recommended; entries like `Nexus:1234`, `GitHub:user/repo`, `ModDrop:123`, `Chucklefish:123`, `CurseForge:123` |
| `Dependencies` | each needs `UniqueID` |
| `UniqueID` | `Author.ModName`, letters/digits/`_`/`.`/`-` only |

SMAPI parses manifests leniently (comments, trailing commas). The skill reads them the same way and notes it, because Thunderstore-style tools would not.

## Zip layout

A single top-level mod folder with `manifest.json` directly inside. The skill names the folder from `Name` with spaces turned into underscores. Players extract into `Mods/`, so loose files at the zip root create a mess.

## Uncertain

Exact `UniqueID` character rules, whether `MinimumApiVersion` is mandatory in newer SMAPI, and current `UpdateKeys` site list.
