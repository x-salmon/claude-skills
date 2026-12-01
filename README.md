# x-salmon's Claude Code skills

A Claude Code plugin marketplace. Each skill is its own plugin, so install only what you want.

```
/plugin marketplace add x-salmon/claude-skills
/plugin install openscad-part-designer@x-salmon-skills
/plugin install project-handoff@x-salmon-skills
```

| Plugin | What it does |
|---|---|
| `openscad-part-designer` | Turns a plain-English description into a parametric OpenSCAD part, renders previews, checks walls, overhangs and fit, and exports STLs. Needs OpenSCAD and a small Python venv (see its README). |
| `project-handoff` | Reads a repo or folder and writes STATUS.md (what's built, what's actually verified, the next step) plus a resume prompt. Read-only scanner. |
| `rf-engineering` | RF and radio engineering calculator: link budgets, path loss, terrain diffraction, radar/drone detection range, cascades, matching, filters, Touchstone sweeps. Also at [rf-engineering-skill](https://github.com/x-salmon/rf-engineering-skill). |
| `game-log-analyst` | Finds and safely copies game logs (even while the game has them open) for Unity, Unreal, Godot, Source, Minecraft, BepInEx, MelonLoader, SMAPI and Bethesda, then triages errors, crashes and which mod is to blame. |
| `playtest-checklist` | Writes a PLAYTEST.md manual test plan for any mod, game build or app (load, features, save/reload, removal) and records results, never marking a pass without evidence. |
| `privacy-check` | Scans a skill, plugin or repo for emails, home paths, secrets, real-looking logs, binaries and your own private terms before you publish it. |

See also [rf-engineering-skill](https://github.com/x-salmon/rf-engineering-skill), an RF engineering calculator skill.

MIT licensed.
