# Using skill-linter in CI

## Exit codes

| Code | Meaning |
|---|---|
| 0 | No errors (and no warnings if `--strict`) |
| 1 | At least one error, or a warning with `--strict` |
| 2 | Bad invocation: missing path, or a folder that is not a skill, plugin, marketplace or folder of skills |

`--min-severity` only hides lines. `--ignore RULE` removes a rule completely, including from the exit code. Both can be repeated or combined.

## GitHub Actions

```yaml
name: lint-skills
on: [push, pull_request]
jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Lint the marketplace
        run: python plugins/skill-linter/skills/skill-linter/scripts/skill_lint.py . --strict --min-severity warn
```

Use `--json` and a step that uploads the output if you want an artifact. For a marketplace with a few accepted warnings, start without `--strict`, then add `--ignore` entries one at a time, each with a comment saying why.

## Per plugin

```
for p in plugins/*/; do python .../skill_lint.py "$p" --strict || fail=1; done
```

Linting the repo root once is usually enough: a marketplace run lints every listed plugin and its skills. Per-plugin runs miss the marketplace checks (MK) and see no `plugins/` siblings.

## Pre-commit

```
#!/bin/sh
python plugins/skill-linter/skills/skill-linter/scripts/skill_lint.py . --min-severity error || exit 1
```

## JSON shape

```json
{
  "root": "...", "kind": "marketplace", "skills": ["name"],
  "summary": {"error": 0, "warn": 2, "info": 1},
  "budget": {"approximate": true, "budget_chars": 8000, "total_chars": 1200, "skills": []},
  "findings": [{"rule": "NM004", "severity": "error", "message": "...", "path": "...", "line": 3, "hint": "..."}]
}
```

Paths in findings are relative to the linted root and use forward slashes. `line` is 0 when a finding is about the whole file or folder.

## Together with privacy-check

`--privacy` runs privacy-check (`--no-default-denylist`, isolated interpreter) when it can find the script next to this plugin, in a parent `plugins/` folder, or in `~/.claude/skills/privacy-check`. High findings become errors. In CI it is simpler to run privacy-check as its own step, as the marketplace workflow already does.

## Testing the linter itself

From this skill's folder: `python -m pytest tests -q -p no:cacheprovider`. Fixtures are invented skills built in a temp folder; nothing is read from outside.
