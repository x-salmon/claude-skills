# x-salmon's Claude Code skills

A Claude Code plugin marketplace. Each skill is its own plugin, so install only what you want.

```
/plugin marketplace add x-salmon/claude-skills
/plugin install <plugin-name>@x-salmon-skills
```

For example `/plugin install pixel-art-assets@x-salmon-skills`. Each plugin's own README (under `plugins/<name>/skills/<name>/`) covers setup, commands and limits. Every push runs each plugin's tests on Linux and Windows plus a privacy scan.

| Plugin | What it does |
|---|---|
| `openscad-part-designer` | Turns a plain-English description into a parametric OpenSCAD part, renders previews, checks walls, overhangs and fit, and exports STLs. Needs OpenSCAD and a small Python venv (see its README). |
| `project-handoff` | Reads a repo or folder and writes STATUS.md (what's built, what's actually verified, the next step) plus a resume prompt. Read-only scanner. |
| `rf-engineering` | RF and radio engineering calculator: link budgets, path loss, terrain diffraction, radar/drone detection range, cascades, matching, filters, Touchstone sweeps. Also at [rf-engineering-skill](https://github.com/x-salmon/rf-engineering-skill). |
| `game-log-analyst` | Finds and safely copies game logs (even while the game has them open) for Unity, Unreal, Godot, Source, Minecraft, BepInEx, MelonLoader, SMAPI and Bethesda, then triages errors, crashes and which mod is to blame. |
| `playtest-checklist` | Writes a PLAYTEST.md manual test plan for any mod, game build or app (load, features, save/reload, removal) and records results, never marking a pass without evidence. |
| `mod-release-packager` | Checks, version-bumps, changelogs and zips a finished game mod for Thunderstore, Nexus, Steam Workshop, SMAPI, Minecraft (Fabric/Forge) or BepInEx/MelonLoader, with platform release notes and a sha256. Never uploads. |
| `pixel-art-assets` | Draws pixel-art sprites from text grids, checks palette, scale, soft edges and outlines, fixes them, packs sprite sheets and makes previews. Bundles only palettes with a clear licence (PICO-8 is CC0). Needs Pillow. |
| `privacy-check` | Scans a skill, plugin or repo for emails, home paths, secrets, real-looking logs, binaries and your own private terms before you publish it. |
| `skill-linter` | Lints skills, plugins and whole marketplaces before you publish: frontmatter, how well the description will trigger, broken links, orphan files, manifests, and how much of Claude Code's skill-listing budget each skill uses. Can run privacy-check too. |
| `git-bisect-driver` | "It worked at X, it's broken now": checks both ends, runs `git bisect` automatically with skip, timeout and flaky-test handling, always puts your branch back, and reports the culprit commit and its diff. |
| `windows-shell-traps` | Checks a command or script for the 57 most common Windows shell failures (Git Bash path rewriting, PowerShell 5.1 syntax and file encodings, cmd `&` and `%`, git fsmonitor/CRLF, Python console encoding, locked files) and gives the corrected command. Most traps were reproduced live. |
| `flaky-test-hunter` | Runs your tests many times (same or shuffled order, with seeds) and sorts every test into broken, flaky or order-dependent, then finds the exact test that pollutes another. pytest built in; anything that writes JUnit XML works. |
| `dependency-upgrader` | Upgrades npm/pnpm/yarn, pip/uv/poetry, cargo, go and NuGet dependencies one at a time on a new branch, safest first, reading changelogs for breaking changes, testing and committing each step and rolling back any that fail. |
| `data-file-profiler` | Profiles CSV, JSON, JSONL, SQLite, Parquet and XLSX files without loading them into the chat: column types, nulls, outliers, keys, duplicates, odd encodings and PII hints (never the values), plus schema generation and file diffs. |

MIT licensed.
