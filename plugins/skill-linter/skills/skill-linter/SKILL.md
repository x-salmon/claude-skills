---
name: skill-linter
description: Lint Claude Code skills, plugins and plugin marketplaces before publishing, with a stdlib-only Python CLI. Checks SKILL.md frontmatter (parses, lowercase-hyphen name matching the folder, description length), vague descriptions with no "Use when" trigger cues, SKILL.md over 500 lines, broken relative links and paths, orphan files in scripts/ and references/, plugin.json and marketplace.json consistency (names, source paths, reserved names), and an approximate skill-listing budget cost (SLASH_COMMAND_TOOL_CHAR_BUDGET). Text or --json output, error/warn/info severities, non-zero exit on errors or with --strict on warnings. Use when the user is about to publish or share a skill, plugin or marketplace, or says "lint my skill", "validate this plugin", "why isn't my skill triggering", "is my SKILL.md too long" or "check my marketplace.json". Not a replacement for `claude plugin validate`.
---

# Skill linter

Static checks for skills, plugins and marketplaces. It reads files only and never edits them. Python 3.8+, standard library only.

```
python scripts/skill_lint.py <path> [--json] [--strict] [--ignore RULE] [--min-severity warn]
```

Paths are relative to this skill's folder. Use `python3` where `python` is missing.

## Steps

1. **Pick the target.** `<path>` can be a skill folder (has `SKILL.md`), a plugin folder, a marketplace repo root (has `.claude-plugin/marketplace.json`), or a folder of skills. The kind is detected; `--kind` overrides it.
2. **Run it** and read the output. Each finding has a rule id (`NM004`), a severity, the file and line, and a hint. `references/rules.md` explains every rule and why it exists.
3. **Fix errors first**, then warnings. Errors mean Claude Code will not load the skill correctly or an install will fail. Warnings mean it loads but triggers badly, wastes context or ships dead weight. Info is advice.
4. **Re-run until clean**, then run with `--strict` if the project gates CI on warnings.
5. **Report** what was found and what was fixed. Say which numbers are approximate (see below).

## Exit codes

`0` clean (or warnings without `--strict`), `1` any error (or any warning with `--strict`), `2` bad invocation (missing path, unrecognised folder). `--ignore` removes a rule from both the output and the exit code; `--min-severity` only hides output.

## What it checks

- **Frontmatter (FM)**: starts on line 1, closed, YAML parses (unquoted `: ` in a value is the usual breakage), unknown fields, bad booleans and enums.
- **Name (NM)**: lowercase-hyphen, at most 64 characters, equals the folder, no reserved or refused characters.
- **Description (DS)**: present, not too long (1,024 spec / 1,536 listing cap), not too short, has trigger cues, not vague, no angle brackets.
- **Body (BD)**: SKILL.md over 500 lines, empty body.
- **Links and paths (LK)**: broken `[x](path)` links, mentioned `scripts/...` and `references/...` paths that do not exist.
- **Orphans (OR)**: files in `scripts/`, `references/`, `assets/` and similar that no file mentions (imports count).
- **Plugin (PL) and marketplace (MK)**: manifests parse, names valid and equal, `source` paths exist, unknown keys, unlisted plugins.
- **Budget (BG)**: approximate characters the skill adds to the skill listing.
- **Privacy (PV)**: with `--privacy`, runs privacy-check if it sits next to this plugin or in `~/.claude/skills`.

## Approximate numbers

The skills docs confirm the 500-line guideline, the 1,536-character listing cap per entry and the 1%-of-context-window default budget. The 64-character name limit and 1,024-character description limit come from the Agent Skills spec and were not restated on the Claude Code page. The per-entry listing overhead and characters-per-token ratio are estimates. Always call the budget figures "about" or "approximately", and point to `/doctor` in Claude Code for the real number. `references/listing-budget.md` has the detail.

## Rules of engagement

- Do not "fix" a finding by weakening the skill. A good trigger description is the point; do not pad it to satisfy a regex.
- Findings in other people's plugins are reports, not edits, unless the user asks you to change them.
- Heuristic rules (DS004 to DS007, LK002, OR001) can be wrong. Judge each one, then fix it or say why it is accepted.

## References

- `references/rules.md`: every rule id, severity, what triggers it and why it exists.
- `references/writing-descriptions.md`: how to write a description that triggers well, with before and after examples.
- `references/listing-budget.md`: how the skill listing budget works, the estimate used here, and how to tune it.
- `references/format-reference.md`: the skill, plugin and marketplace formats as the docs describe them, with what is confirmed versus approximate.
- `references/ci-usage.md`: wiring the linter into GitHub Actions and pre-commit.
