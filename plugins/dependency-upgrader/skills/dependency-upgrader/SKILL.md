---
name: dependency-upgrader
description: Safely upgrade a project's dependencies one at a time. Detects npm/pnpm/yarn, pip/uv/poetry, cargo, Go and NuGet projects and their test and build commands, lists outdated packages, classifies patch/minor/major, orders safest first (vulnerable first when audit data exists), groups packages that move together, and pulls BREAKING and deprecated lines from changelogs. Then, on a new branch, upgrades each step, runs tests and build, commits on success and rolls back failures, ending with a report. Use whenever the user wants to update, upgrade or bump dependencies, asks what is outdated, whether upgrading X is safe or what breaks in a major version, or wants a dependabot-style update done locally without breaking the build.
---

# Dependency upgrader

Upgrading everything at once and then debugging a red build is the slow way. This skill upgrades one package (or one lockstep group) at a time, proves each step with the project's own tests and build, commits the ones that pass, and rolls back the ones that do not, so the result is a branch of small, revertable commits plus a list of what needs a human.

Helper: `python <skill dir>/scripts/depup.py <command> [project folder]`. Python 3.11+, standard library only. Package managers are called only when present; a missing one becomes a warning, not a crash.

## Workflow

1. **Detect.** `depup.py detect <project>` shows each ecosystem, its package manager, and the test and build commands it found. If a test command is missing, ask the user for one (`--test-cmd`) before applying. Never apply without tests unless the user explicitly accepts `--no-tests`.
2. **Plan.** `depup.py plan <project>` runs the ecosystem's outdated command and prints steps safest-first (patch, minor, major; dev dependencies before runtime ones; 0.y.z minor bumps are treated as major). Useful flags: `--max-level patch|minor|major`, `--only`, `--exclude`, `--group a,b`, `--include-prerelease`, `--audit-file FILE` or `--audit` for security-first ordering, `--out plan.json`. Show the user the plan and the **skipped** list with reasons.
3. **Notes (optional, needs network).** For any major, any 0.x minor, or anything the user is nervous about: `depup.py notes <pkg> <from> <to>`. It lists lines mentioning BREAKING, deprecated, removed, renamed. Offline it says so and carries on; never block on it. Read the full notes for majors, the flagged lines are a pointer, not a summary.
4. **Apply.** Always `depup.py apply <project> --dry-run` first and show the commands. Then run without `--dry-run`. It needs a clean worktree, makes a branch (`deps/upgrade-YYYYMMDD`), runs the tests and build once as a baseline (a red baseline stops everything, nothing is changed), then per step: upgrade, test, build, commit `chore(deps): bump ...`. A failed step is rolled back (manifest and lockfile only), its output saved, and the run continues. Exit code 1 means a step or the baseline failed.
5. **Report.** `depup.py report <project>` (add `--notes` for breaking-change lines, `--out report.md` to save). Hand the user the markdown: upgraded, failed with the reason and log, skipped with the reason.

## Rules

- Do not touch files outside the manifests and lockfiles of the ecosystem being upgraded. The tool enforces this; do not work around it with manual edits mid-run.
- Never pass `--skip-baseline` to hide a failing test suite. If the baseline is red, tell the user; fixing the tests is a separate job.
- Do not push, merge or open a PR unless asked. The branch stays local.
- Do not claim an upgrade is safe because tests passed: say what the tests cover. For majors, tell the user what the notes flagged and what was not checked (runtime behaviour, peer ranges, deprecations that only warn).
- Majors that fail are normal. Report them with the notes link and the failing output, and suggest handling each as its own task.
- Package names and versions are validated before use and commands never run through a shell. Do not weaken that by pasting plan edits into a shell.
- `report` and the result logs live under `.git/dependency-upgrader/`, inside git's own folder, so they never dirty the worktree.

## Ecosystem notes

Read `references/ecosystems.md` before advising on a specific package manager. Short version:

| Ecosystem | Outdated command | Upgrade command | Files committed |
|---|---|---|---|
| npm / pnpm / yarn | `npm outdated --json` (pnpm: `--format json`; yarn classic: `--json`) | `npm install [--save-dev] pkg@ver` (`pnpm add`, `yarn add`) | package.json, lockfile |
| pip | `python -m pip list --outdated --format=json` | edit pin in requirements/pyproject, then `pip install pkg==ver`; uv: `uv add`, poetry: `poetry add` | requirements*.txt, pyproject.toml, uv.lock, poetry.lock |
| cargo | `cargo outdated --format json --root-deps-only` (needs cargo-outdated) | `cargo add pkg@ver` | Cargo.toml, Cargo.lock |
| go | `go list -m -u -json all` | `go get mod@ver` then `go mod tidy` | go.mod, go.sum |
| dotnet | `dotnet list package --outdated --format json` | `dotnet add [proj] package id --version ver` | *.csproj, Directory.Packages.props, packages.lock.json |

## References

- `references/ecosystems.md` - per-ecosystem commands, output shapes, which are verified and which are uncertain.
- `references/semver-and-pre-1.0.md` - how bumps are classified and why 0.y minors are treated as major.
- `references/lockstep-groups.md` - the built-in groups, how grouping and filtering interact, custom groups.
- `references/reading-changelogs.md` - what the keyword extraction finds and misses, how to read notes for a major.
- `references/rollback-and-recovery.md` - exactly what a rollback restores, what it cannot, and how to recover by hand.

## Limits

It upgrades direct dependencies only (no transitive overrides, no `npm audit fix`). It does not resolve peer-dependency conflicts for you: such a step fails and is reported. Monorepos are handled at the folder you point it at; workspaces are not walked. The tests prove the project still passes its own checks, not that behaviour is unchanged.
