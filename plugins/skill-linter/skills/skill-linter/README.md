# skill-linter

A Claude Code skill that lints other Claude Code skills, plugins and plugin
marketplaces before you publish them. It is a read-only Python CLI (standard
library only, Python 3.8+) with text or JSON output.

It catches the things that fail quietly: frontmatter YAML that does not parse
(the skill then loads with no description), a `name` that does not match its
folder, a description that never says when to use the skill, links to files
that were renamed, scripts nothing mentions, a marketplace entry whose
`source` folder does not exist, and how much of Claude Code's skill listing
budget your skill uses.

It complements `claude plugin validate`, which is the authoritative check for
manifests. This linter adds quality and consistency checks that command does
not make, and it works on a plain skill folder too.

## Install

As a plugin from the marketplace, or copy `skills/skill-linter` to
`~/.claude/skills/skill-linter`. No dependencies. Then ask Claude to "lint
this skill", or run the script yourself.

## Usage

```
python scripts/skill_lint.py PATH [options]
```

`PATH` can be:

| Target | Detected by | What is checked |
|---|---|---|
| A skill folder (or its `SKILL.md`) | contains `SKILL.md` | that skill |
| A plugin folder | has `.claude-plugin/plugin.json` or `skills/` | manifest, layout, every skill in `skills/` |
| A marketplace repo | has `.claude-plugin/marketplace.json` | marketplace file, every listed plugin and its skills, unlisted plugins |
| A folder of skills | children contain `SKILL.md` | each skill |

Options:

| Option | Effect |
|---|---|
| `--json` | machine-readable output |
| `--strict` | exit 1 on warnings too |
| `--ignore RULE` | skip a rule id; repeatable; also removes it from the exit code |
| `--min-severity {info,warn,error}` | hide lower findings (does not change the exit code) |
| `--kind {auto,skill,plugin,marketplace,skills-dir}` | override detection |
| `--max-lines N` | SKILL.md length limit (default 500) |
| `--context-window TOKENS` | for the budget estimate (default 200000) |
| `--budget CHARS` | listing budget in characters; beats the env var |
| `--privacy` / `--privacy-script PATH` | also run privacy-check |

Example output:

```
skill-linter: /work/market (marketplace, 2 skills)

plugins/alpha/skills/alpha/SKILL.md
  WARN  DS005:3  no trigger cue: the description never says when to use the skill
        hint: add 'Use when ...' with phrases a user would actually say
  ERROR NM004:2  name 'alfa' does not match its folder 'alpha'

Listing budget (approximate): 612 chars used of 8000 (7.7%), source: approx. 1% of a 200000-token window

Summary: 1 error, 1 warn, 0 info
```

## Exit codes

| Code | Meaning |
|---|---|
| 0 | no errors (and no warnings with `--strict`) |
| 1 | at least one error, or a warning with `--strict` |
| 2 | bad invocation: missing path or an unrecognised folder |

## Checks, with examples

Full rule list with the reasoning: `references/rules.md`.

**Frontmatter (FM)**. Must start on line 1, be closed, and parse.

```yaml
---
name: demo
description: Use when: the user asks      # FM003 error: unquoted ': ' breaks YAML
---
```

Quote it or use a `>` block. Unknown keys (`descripton:`) are FM004 warnings
because Claude Code ignores them silently.

**Name (NM)**. Lowercase letters, digits, single hyphens, at most 64
characters, equal to the folder name. `Widget_Audit` is NM002; `widget-audit`
in a folder called `widgets` is NM004.

**Description (DS)**. Present (DS001 error). Warns when it is under 50
characters (DS004), has no trigger cue such as "Use when" or a quoted user
phrase (DS005), is vague ("helps with various stuff", DS006), is over 1,024
characters (DS002) or over the 1,536-character listing cap (DS003), or
contains `<` `>` (DS009).

```
Weak:   description: Tool for widgets
Better: description: Convert widget manifests into sprocket reports. Use when the user asks to "audit a widget manifest". Not for gadget files.
```

**Size (BD)**. SKILL.md over 500 lines is BD001; move detail into
`references/` and link it.

**Links and paths (LK)**. `[guide](references/guide.md)` that does not exist
is an error (LK001). A mentioned path like `scripts/run.py` that does not
exist is a warning (LK002), since it may be a file the skill creates.

**Orphans (OR)**. A file in `scripts/` or `references/` that no other file
mentions is OR001. Python imports count as mentions; `tests/` does not.

**Plugin and marketplace (PL, MK)**. `plugin.json` must parse, have a valid
name, and list only existing `./` paths. In `marketplace.json`, each entry's
`source` must exist (MK004; `claude plugin validate` misses a missing folder
and the install fails later), and the entry name must equal the plugin's
manifest name (MK005).

**Budget (BG)**. Name plus description characters count toward the skill
listing budget. By default the budget is about 1% of the context window; set
`SLASH_COMMAND_TOOL_CHAR_BUDGET` to a character count to change it in Claude
Code, and the linter reads the same variable. All figures are approximate;
`/doctor` in Claude Code reports the real one. See `references/listing-budget.md`.

**Privacy (PV)**. With `--privacy`, runs privacy-check when found next to
this plugin. High findings become errors.

## CI usage

```yaml
- uses: actions/setup-python@v5
  with: {python-version: "3.12"}
- run: python plugins/skill-linter/skills/skill-linter/scripts/skill_lint.py . --strict --min-severity warn
```

More patterns (JSON output, pre-commit, accepting known warnings) are in
`references/ci-usage.md`.

## Limits

- Static only. It cannot tell whether a skill's instructions are good or
  whether a description triggers on the right requests; use the skill-creator
  eval loop or `claude plugin eval` for that.
- The YAML reader covers the subset skills use. It can miss exotic YAML
  errors; `claude plugin validate` is the authority.
- Heuristics (trigger cues, vague words, orphan detection by name) can give
  false positives. Judge each, then fix or `--ignore`.
- The 64-character name and 1,024-character description limits come from the
  Agent Skills spec and were not restated on the Claude Code pages; the
  budget constants are estimates. See `references/format-reference.md`.
- Hooks, MCP and LSP configs, agent files and command files are not checked.

## Tests

```
python -m pytest tests -q -p no:cacheprovider
```

All fixtures are invented and built in a temp folder.
