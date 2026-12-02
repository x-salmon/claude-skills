# mod-release-packager

A Claude Code skill that takes a finished game mod to a clean release: detect what it is, validate it, bump the version everywhere, draft the changelog, and build a reproducible zip plus the platform's description text.

| Command | Does |
|---|---|
| `detect` | Finds Thunderstore, BepInEx, MelonLoader, SMAPI, Fabric, Forge, NeoForge, Steam Workshop, IMod-style and generic projects |
| `check` | Manifest fields, version consistency, icon/preview size (PNG/JPEG headers, no Pillow), junk and secret files, personal paths, zip layout (`--zip`) |
| `bump` | Atomic semver bump across manifest, csproj, source constants, mods.toml, gradle, README, changelog; `--dry-run` shows a diff |
| `changelog` | Keep-a-Changelog entry from git since the last tag, or from `--entry` lines without git |
| `package` | Deterministic zip/jar/staging folder with sha256 and BBCode / Steam markup / Markdown notes |

## Quick start

```
python scripts/mrp.py detect  ./GlowLanterns
python scripts/mrp.py check   ./GlowLanterns
python scripts/mrp.py bump    ./GlowLanterns minor --dry-run
python scripts/mrp.py changelog ./GlowLanterns --version 1.3.0 --write
python scripts/mrp.py package ./GlowLanterns --target thunderstore --out dist
python scripts/mrp.py check --zip dist/GlowLanterns-1.3.0-thunderstore.zip
```

(`GlowLanterns` is an invented example mod.)

## Install

As a plugin from the marketplace, or copy `skills/mod-release-packager` to `~/.claude/skills/mod-release-packager`. Python 3.8+; no packages. Tests (pytest) run from the skill folder:

```
python -m pytest tests -q -p no:cacheprovider
```

## Honest limits

- Platform rules change. Each file in `references/` says what was confirmed against official documentation and what is from memory.
- It validates structure, not behaviour, and never uploads anything.
- Version rewriting is pattern based. It handles the common locations; a version built by string concatenation in code is not found. `bump` prints every file it touches so you can check.
- Detecting BepInEx/MelonLoader is by source text (`BepInPlugin`, `MelonInfo`); a prebuilt DLL with no source is treated as a generic mod unless a Thunderstore manifest is present.
