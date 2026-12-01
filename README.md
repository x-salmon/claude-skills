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

See also [rf-engineering-skill](https://github.com/x-salmon/rf-engineering-skill), an RF engineering calculator skill.

MIT licensed.
