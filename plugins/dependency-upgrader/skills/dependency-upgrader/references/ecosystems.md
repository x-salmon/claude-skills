# Per-ecosystem commands and output formats

Checked on 2026-12-02. "Verified" means one of: confirmed in the official documentation page, or reproduced by running the real tool while writing this skill (npm 10, pip, .NET SDK 9, uv 0.13, poetry 1.8, pnpm 10). "Uncertain" means written from memory or from a doc page that does not cover the point; re-check before relying on it. The parsers are written to ignore unknown fields and to fail soft (a warning, an empty list), so uncertain does not mean unsafe.

## npm / pnpm / yarn

Detection: lockfile (`pnpm-lock.yaml`, `yarn.lock`, `package-lock.json`/`npm-shrinkwrap.json`), else the `packageManager` field, else npm. `bun` lockfiles produce a note and are not supported.

| What | Command | Status |
|---|---|---|
| Outdated (npm) | `npm outdated --json` | Shape verified by running it: `{ "pkg": { "current", "wanted", "latest", "dependent", "location" } }`. `current` is absent when the package is not installed; the skill then falls back to the version in the declared range. The doc page lists `--json`, `--all`, `--long`, `--workspace` but does not document the JSON keys |
| Exit code | `npm outdated` exits **1** when something is outdated | Verified by running it. The skill reads stdout whatever the exit code |
| Outdated (pnpm) | `pnpm outdated --format json` | **Uncertain.** Assumed same keys as npm (`current`, `wanted`, `latest`); parsed with the npm parser |
| Outdated (yarn classic) | `yarn outdated --json` | **Uncertain.** NDJSON; a `{"type":"table","data":{"head":[...],"body":[[...]]}}` row is parsed by header name (`package`, `current`, `wanted`, `latest`) |
| Outdated (yarn berry) | none built in | Known gap. The skill warns and falls back to `npm outdated --json`, which only works if `node_modules` exists (node-modules linker) |
| Upgrade | `npm install [--save-dev] [--save-exact] name@ver ...` | `--save-dev` and `--save-exact` verified in `npm install --help`. One command per (dev, exact) class so section and pin style are kept. Exact pins in package.json stay exact |
| Upgrade (pnpm) | `pnpm add [--save-dev] [--save-exact] name@ver` | Flags verified in `pnpm add --help` |
| Upgrade (yarn) | `yarn add [--dev] [--exact] name@ver` | **Uncertain** for yarn berry (`--exact` is `-E`/`--exact` in both, `--dev` is `-D`/`--dev`) |
| Audit | `npm audit --json` | Exit code behaviour verified in docs (non-zero when vulnerabilities at or above `audit-level` exist). JSON shape **uncertain**: parsed as `{"vulnerabilities": {name: {severity, fixAvailable: bool \| {name, version, isSemVerMajor}}}}` (npm 7+) or `{"advisories": {id: {module_name, severity}}}` (npm 6, pnpm) |
| Files committed | `package.json` and whichever lockfile exists | |

Notes: only direct dependencies are listed (`--all` is not used). Packages only in `peerDependencies` are ignored. `npm install name@ver` can fail with `ERESOLVE` on peer conflicts; that step is rolled back and reported, never forced with `--force` or `--legacy-peer-deps`.

## pip, uv, poetry

Detection: `requirements*.txt` (and `requirements/*.txt`) and/or `pyproject.toml` with `[project]` dependencies, optional-dependencies, `[dependency-groups]` or `[tool.poetry]`. Manager: poetry if `poetry.lock` or `[tool.poetry]`, uv if `uv.lock` or `[tool.uv]`, else pip. Python is the project's `.venv`/`venv` interpreter if there is one, else `python`.

| What | Command | Status |
|---|---|---|
| Outdated | `python -m pip list --outdated --format=json` | Shape verified by running it: `[{"name","version","latest_version","latest_filetype"}]`. Docs confirm `--format json`, `--not-required`, `--pre`, and that `freeze` cannot be combined with `--outdated` |
| Filtering | output is the whole environment | The skill keeps only packages declared by the project (names normalised per PEP 503: case-insensitive, runs of `-_.` equal) and follows `-r` includes |
| Upgrade (pip) | edit the version in the requirements file / `pyproject.toml`, then `python -m pip install name==ver` | Behaviour is the skill's own. Rewrites `==`, `===`, `~=`, `>=`; refuses specifiers with an upper bound or with no operator it understands; an unpinned line is left alone (the step then changes no file and is reported as a no-op) |
| Upgrade (uv) | `uv add [--dev] "name>=ver"` | `--dev` verified in `uv add --help`. That `uv add` rewrites an existing constraint and re-locks is from the uv docs/memory: **uncertain** |
| Upgrade (poetry) | `poetry add [--group dev] "name@^ver"` | `--group` verified in `poetry add --help` (1.8.2); `-D/--dev` is deprecated there. `@^` syntax: **uncertain** |
| Audit | `pip-audit -f json` | **Uncertain.** Parsed as `{"dependencies": [{"name","version","vulns":[{"id","fix_versions":[...]}]}]}` or the older bare list. pip-audit reports no severity; findings are ranked `high` |
| Files committed | `requirements*.txt`, `pyproject.toml`, `uv.lock`, `poetry.lock` | |

Caveat: for uv and poetry projects, `pip list` describes the active environment, not the lockfile. Run `uv sync` / `poetry install` first so they agree. `pip` is not told to use a constraints file.

## cargo

Needs the third-party tool `cargo-outdated` (`cargo install --locked cargo-outdated` or `cargo binstall cargo-outdated`). Without it the ecosystem is skipped with a warning.

| What | Command | Status |
|---|---|---|
| Outdated | `cargo outdated --format json --root-deps-only` (+ `--workspace` when Cargo.toml has `[workspace]`) | Flags `--format json`, `--root-deps-only`, `--exit-code` verified in the project README. The JSON shape is **not documented there** |
| JSON shape | `{"crate_name": ..., "dependencies": [{"name","project","compat","latest","kind","platform"}]}` | **Uncertain**, from memory. `project` is the current version, `compat` the newest semver-compatible, `latest` the newest. `---` means none, `Removed` means gone. A workspace may print several objects; the parser reads them all and de-duplicates by name. `compat` becomes the in-range alternative target for `--max-level` |
| Upgrade | `cargo add [--dev] name@ver` | **Uncertain.** Relies on `cargo add` updating an existing entry in place (built into cargo since 1.62). Platform-specific tables (`[target.'cfg(...)'.dependencies]`) are not handled |
| Lockfile | updated by the test/build run | `Cargo.lock` is committed if changed. If the project builds with `--locked`, pass `--test-cmd` accordingly |
| Audit | `cargo audit --json` | **Uncertain.** Parsed as `{"vulnerabilities": {"list": [{"advisory": {...}, "package": {"name"}, "versions": {"patched": [...]}}]}}` |

## Go modules

| What | Command | Status |
|---|---|---|
| Outdated | `go list -m -u -json all` | Verified in the Go modules reference. Output is a **stream** of JSON objects (not an array). `Update` is set when a newer version exists; fields `Path`, `Version`, `Update{Path,Version}`, `Main`, `Indirect`, `Replace`, `Deprecated`, `Retracted` confirmed |
| Skipped | the main module, modules with `Replace`, `Indirect` modules (unless `--include-indirect`) | Skill policy |
| Upgrade | `go get path@version` then `go mod tidy` | `go get module@version` confirmed in the reference; `tidy` behaviour only summarised there |
| Limit | `go list -m -u` only reports newer versions in the same major path | A `/v2` major needs new import paths in code; it never shows up, so it is never auto-applied |
| Files committed | `go.mod`, `go.sum` | |

## dotnet / NuGet

| What | Command | Status |
|---|---|---|
| Outdated | `dotnet list package --outdated --format json` | Verified by running it (SDK 9) and in Microsoft Learn: `--format json` since SDK 7.0.200, `--outdated`, `--highest-minor`, `--highest-patch`, `--include-prerelease`, `--vulnerable` (SDK 9.0.300+) |
| JSON shape | `{"version":1,"parameters":"--outdated","sources":[...],"projects":[{"path","frameworks":[{"framework","topLevelPackages":[{"id","requestedVersion","resolvedVersion","latestVersion"}]}]}]}` | Verified by running it. The same package under several target frameworks is de-duplicated by (project, id). Only top-level packages |
| Console fallback | lines like `> Name   Requested   Resolved   Latest` | Parsed for SDKs older than 7.0.200; project paths are unknown then |
| Restore | before .NET 10 you must build or restore first, or the command fails | Docs. .NET 10 restores automatically. The skill reports the failure as a warning |
| Upgrade | `dotnet add [PROJECT] package ID --version VER` | Verified by running it. Docs note .NET 10 adds a noun-first form (`dotnet package add`); the verb-first form is used for compatibility |
| Central package management | `Directory.Packages.props` | **Uncertain** whether `dotnet add package` edits the props file for every SDK version; the file is in the committed set either way |
| Files committed | `*.csproj`, `*.fsproj`, `*.vbproj`, `Directory.Packages.props`, `Directory.Build.props`, `packages.lock.json` | |

## Test and build defaults

| Ecosystem | Test | Build |
|---|---|---|
| npm | `<pm> test` if package.json has a real `test` script (the default `no test specified` stub is ignored) | `<pm> run build` (`yarn build`) if a `build` script exists |
| pip | `python -m pytest -q` (`uv run pytest -q`, `poetry run pytest -q`) if pytest config, `tests/` or `conftest.py` exists | none |
| cargo | `cargo test` | `cargo build` |
| go | `go test ./...` | `go build ./...` |
| dotnet | `dotnet test` | `dotnet build` |

Override with `--test-cmd` / `--build-cmd`; if a project needs a lint or type-check gate, pass it as the build command (`--build-cmd "npm run typecheck"`).
