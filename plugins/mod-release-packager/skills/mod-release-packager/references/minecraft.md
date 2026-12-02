# Minecraft mods (Fabric, Forge, NeoForge)

Built from memory of the loader specifications; not re-verified online in this session. Loader formats evolve with Minecraft versions.

## Fabric: `fabric.mod.json` in the jar root

`schemaVersion` 1; `id` matches `[a-z][a-z0-9-_]{1,63}`; `version` (semver preferred, `${version}` allowed when Gradle expands it); `name`, `description`, `license` recommended; `environment` is `*`, `client` or `server`; `icon` path (square, typically 128x128); `depends` should name `minecraft` and `fabricloader`.

## Forge / NeoForge: `META-INF/mods.toml` (NeoForge newer versions: `META-INF/neoforge.mods.toml`)

Top level `modLoader`, `loaderVersion`, `license`; `[[mods]]` with `modId` (`[a-z][a-z0-9_]{1,63}`), `version` (`${file.jarVersion}` is the usual placeholder), `displayName`, optional `logoFile`.

## What `package --target minecraft` does

Gradle builds the jar; the skill does not. It picks the newest jar in `build/libs` that is not `-sources`, `-dev` or `-javadoc`, verifies the metadata file exists inside, copies it with a sha256, and writes `-modrinth.md` (README plus the latest changelog entry), usable on Modrinth or CurseForge.

## Versions

`bump` updates the manifest `version`, `gradle.properties` (`mod_version`, `modVersion` or `version`) and csproj-style files, leaving `versionRange` and Minecraft version keys alone.

## Uncertain

Per-loader-version metadata names, Modrinth/CurseForge upload field limits, and whether `${...}` placeholders are used by the project's Gradle expansion.
