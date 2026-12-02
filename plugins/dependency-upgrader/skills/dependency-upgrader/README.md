# dependency-upgrader

A Claude Code skill that upgrades a project's dependencies **one at a time**, proves each step with the project's own tests and build, and leaves a branch of small commits plus an honest report of what failed and why.

| Command | Does |
|---|---|
| `detect` | Finds npm/pnpm/yarn, pip (requirements, pyproject, uv, poetry), cargo, Go and NuGet projects and their test/build commands |
| `plan` | Lists outdated packages with each ecosystem's own command, classifies patch/minor/major, orders safest-first, groups lockstep packages, puts vulnerable ones first when audit data exists |
| `notes` | Fetches release notes / changelogs and pulls out lines mentioning BREAKING, deprecated, removed, renamed (optional, needs network) |
| `apply` | Per step: upgrade, test, build, commit `chore(deps): ...`; on failure roll back that step and continue |
| `report` | Markdown or JSON summary: upgraded, failed (with output), skipped (with reason), links to the notes |

## Quick start

```
python scripts/depup.py detect ./sample-shop
python scripts/depup.py plan   ./sample-shop --max-level minor
python scripts/depup.py notes  widget-kit 0.3.1 0.4.0 --project ./sample-shop
python scripts/depup.py apply  ./sample-shop --max-level minor --dry-run
python scripts/depup.py apply  ./sample-shop --max-level minor
python scripts/depup.py report ./sample-shop --out upgrade-report.md
```

(`sample-shop` is an invented project.) Requires Python 3.11+ and git; no Python packages. The package managers you want to upgrade with (npm, pip, cargo + cargo-outdated, go, dotnet) must be on `PATH`; ones that are missing are skipped with a warning.

## Install

As a plugin from the marketplace, or copy `skills/dependency-upgrader` to `~/.claude/skills/dependency-upgrader`. Tests (pytest) run from the skill folder and need neither network nor any package manager:

```
python -m pytest tests -q -p no:cacheprovider
```

## Flags

### Shared by `plan` and `apply` (filters, applied when the plan is made)

| Flag | Meaning |
|---|---|
| `--ecosystem E` | Limit to `npm`, `pip`, `cargo`, `go` or `dotnet` (repeatable). Default: everything detected |
| `--only PKGS` | Only these packages. Comma separated, `fnmatch` globs, case-insensitive (`--only "react*,@types/*"`). Repeatable |
| `--exclude PKGS` | Skip these. Same syntax. Wins over `--only` |
| `--max-level patch\|minor\|major` | Highest bump to allow (default `major`). If the newest version is too big but an in-range newer one exists (npm `wanted`, cargo `compat`), the step upgrades to that instead |
| `--include-prerelease` | Allow targets like `2.0.0-rc.1`. Default: skipped with a reason |
| `--literal-semver` | Count a 0.y.z minor bump as minor. Default: treated as major (see the pre-1.0 reference) |
| `--include-indirect` | Go: also list indirect modules |
| `--group A,B,C` | Extra lockstep group: these must move together. Repeatable |
| `--audit-file FILE` | `npm audit --json`, `pip-audit -f json` or `cargo audit --json` output. Vulnerable packages sort first, worst severity first |
| `--audit` | Run the audit tool now (`npm audit --json`, `pip-audit -f json`, `cargo audit --json`) instead of reading a file |
| `--no-security-first` | Keep audit data (the plan still marks vulnerable packages) but do not reorder |
| `--python PATH` | Python used for pip (default: `.venv`/`venv` of the project, else `python`) |

`plan` also takes `--out FILE` (save the plan JSON for `apply --plan`) and `--json`.

### `apply`

| Flag | Meaning |
|---|---|
| `--plan FILE` | Use a saved plan. Filters cannot be combined with it (they were applied when the plan was made) |
| `--dry-run` | Print every command that would run. Changes nothing, creates no branch, works on a dirty tree or outside git |
| `--branch NAME` | Branch to create. Default `deps/upgrade-YYYYMMDD`, with `-2`, `-3` if it exists. An explicit name that exists is an error |
| `--test-cmd CMD` / `--build-cmd CMD` | Override for every step. Split like a shell would, no shell is used: `--test-cmd "make check"` |
| `--no-tests` | Allow upgrading an ecosystem with no test command. Discouraged |
| `--no-build` | Skip the build phase |
| `--skip-baseline` | Do not run tests/build before the first step (see Safety) |
| `--stop-on-failure` | Stop at the first failed step instead of continuing |
| `--allow-untracked` | Ignore untracked files in the clean-worktree check (modified tracked files still block) |
| `--reinstall-on-rollback` | After a rollback, reinstall from the restored lockfile (`npm ci`, `uv sync`, ...) so installed packages match the files again |
| `--timeout SECONDS` | Per command, default 900 |
| `--state-dir DIR` | Where `results.json` and logs go. Default: `.git/dependency-upgrader/` |
| `--json` | Print the results as JSON |

Exit codes: `0` ok, `1` a step failed or the baseline was red, `2` usage or precondition problem (dirty tree, not a git repo, bad plan, no test command).

### `notes PKG FROM TO`

| Flag | Meaning |
|---|---|
| `--ecosystem E` | Needed when the folder has more than one ecosystem and the package cannot be found in the manifests |
| `--project DIR` | Project folder (default `.`), used to find `node_modules/<pkg>/CHANGELOG*` |
| `--offline` | No network. Uses local files only and says so |
| `--changelog-file FILE` | Read this CHANGELOG instead of (or as well as) fetching |
| `--json` | Machine-readable output |

Sources, in order: a local file you pass, the changelog shipped in `node_modules`, GitHub releases for the versions in `(FROM, TO]` (repo URL from the registry: npm, PyPI, crates.io, NuGet; Go module paths on github.com or golang.org/x), then `CHANGELOG.md`/`CHANGES.md`/`HISTORY.md` from the default branch. `GITHUB_TOKEN` is used for api.github.com only, if set, to avoid rate limits. If the network is down the result is `offline` or `partial`, exit code 0.

### `report`

`--results FILE` (default `.git/dependency-upgrader/results.json`), `--format md|json`, `--out FILE`, `--notes` (fetch breaking-change lines for each upgraded or failed package), `--offline`.

## Worked example

An invented project `sample-shop` with npm dependencies. `npm test` and `npm run build` exist.

```
$ python scripts/depup.py plan ./sample-shop --audit-file audit.json --max-level major
Project: sample-shop   ecosystems: npm (npm)
Audit data loaded: vulnerable packages sorted first

  1. [npm] acme-ui 1.2.0 -> 2.0.1   (major, SECURITY high)
  2. [npm] mini-log 2.0.0 -> 2.0.3   (patch, SECURITY low)
  3. [npm] tinytest 3.0.0 -> 3.1.0   (minor, dev)
  4. [npm] widget-kit 0.3.1 -> 0.4.0   (minor (treated as major))
  5. [npm] @types/react 18.2.0 -> 19.0.1, react 18.2.0 -> 19.0.0, react-dom 18.2.0 -> 19.0.0   (major, lockstep group)
```

`acme-ui` has an advisory, so it goes first although it is a major. `widget-kit` is 0.x, so its minor bump is treated as major and sits near the end. React, react-dom and the types move as one step.

```
$ python scripts/depup.py apply ./sample-shop --audit-file audit.json --dry-run
[dry-run] step 1: acme-ui 1.2.0 -> 2.0.1
    npm install acme-ui@2.0.1
    test: npm test
    build: npm run build
...

$ python scripts/depup.py apply ./sample-shop --audit-file audit.json
Branch deps/upgrade-20260101 at 1f2e3d4
  step 1: failed (test: npm test exited 1)
  step 2: upgraded 5a6b7c8
  step 3: upgraded 9d0e1f2
  step 4: upgraded 3a4b5c6
  step 5: upgraded 7d8e9f0

4 upgraded, 1 failed (rolled back), 0 no-ops, 0 planned (dry run).  Run `report` for details.
```

Step 1 failed, its edits to `package.json` and the lockfile were restored, and the rest went on. The report names the failing command, shows the last lines of output, points at the full log and links the release page. Next: `depup.py notes acme-ui 1.2.0 2.0.1 --project ./sample-shop`, read what changed, and handle `acme-ui` as its own task (or exclude it with `--exclude acme-ui` and re-run).

## Safety

What the tool guarantees, and how:

- **Clean worktree.** Any modified tracked file blocks `apply` (untracked files too, unless `--allow-untracked`). Nothing of yours can be lost to a rollback.
- **New branch.** Work happens on `deps/upgrade-...`; your current branch is never committed to. Nothing is pushed.
- **Baseline first.** Tests and build run once before any change. A red baseline would make every step look like a failure, so the run stops with nothing changed.
- **Only manifests and lockfiles.** Rollback and commit are limited to the step's ecosystem files (`package.json` and lockfiles, `requirements*.txt`/`pyproject.toml`/`uv.lock`/`poetry.lock`, `Cargo.toml`/`Cargo.lock`, `go.mod`/`go.sum`, `*.csproj`/`Directory.Packages.props`/`packages.lock.json`). Files a test or build creates or edits are reported in the step's `unrelated_changes` and left exactly as they are, never committed, never reverted.
- **Per-step rollback.** `git restore --source=HEAD --staged --worktree` on the changed manifest and lockfile; lockfiles the step created are deleted. If anything remains modified the step says `ROLLBACK INCOMPLETE` and lists it.
- **No shell.** Commands are argument lists. Package names and versions from plan files are checked against a strict character set; a name starting with `-` or containing spaces is refused.
- **Read-only until `apply`.** `detect`, `plan`, `notes`, `report` change no project files.

What it cannot guarantee: installed packages (`node_modules`, a virtualenv, the cargo target dir) are not rolled back unless you pass `--reinstall-on-rollback`; passing tests do not prove nothing changed; upgrades that need code changes fail and are reported rather than fixed. See `references/rollback-and-recovery.md`.

## Honest limits

- Output shapes of each package manager are recorded in `references/ecosystems.md` with what was verified (docs or a real run) and what is from memory. cargo-outdated JSON, `npm audit`/`pip-audit`/`cargo audit` JSON, `pnpm outdated`, `yarn outdated` and yarn berry are the uncertain ones.
- `cargo` needs the third-party `cargo-outdated`; without it cargo is skipped with a warning.
- pip/uv/poetry versions come from `pip list` in the active environment, filtered to what the project declares. Keep that environment in sync with the lockfile.
- Pip specifier rewriting handles `==`, `~=`, `>=` and `===`; a range with an upper bound (`>=1,<2`) makes the step fail with a clear message because widening it is a judgement call.
- Only direct dependencies are upgraded. Go module major versions (`/v2` paths) are not offered by `go list -m -u`, so they never appear.
