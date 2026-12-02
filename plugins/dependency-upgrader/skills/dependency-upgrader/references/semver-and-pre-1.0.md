# Semver, classification and the pre-1.0 rule

## How a bump is classified

`depup` compares the current and target versions numerically, component by component, and calls the bump by the first component that differs:

| First differing component | Level |
|---|---|
| 1st (major) | `major` |
| 2nd (minor) | `minor` |
| 3rd or 4th | `patch` |
| none, but a prerelease tag is dropped (`1.0.0-rc.1` to `1.0.0`) | `patch` |
| target older or equal | `downgrade` / `same`, skipped |
| either side not a version (`latest`, a git URL) | `unknown`, skipped |

Accepted shapes: `1.2.3`, `v1.2.3`, `1.2` (missing parts are zero), `1.2.3.4` (NuGet), `1.2.3-rc.1+build5` (build metadata ignored), PEP 440 `1.2.3rc1` / `1.0.post1`, Go `v1.2.3`, `v0.0.0-2021...-abcdef` pseudo-versions (treated as prereleases of 0.0.0).

Ordering: a prerelease sorts below its release (`1.0.0-rc.2 < 1.0.0`), prerelease identifiers compare naturally (`rc.2 < rc.10`), and a post-release sorts above (`1.0.post1 > 1.0`). Targets that are prereleases are skipped unless `--include-prerelease`.

## The pre-1.0 rule

Semver item 4: anything may change at any time while the major version is 0. In practice ecosystems agree on a convention:

| Current | Bump | Treated as |
|---|---|---|
| `0.y.z`, y > 0 | `0.y.z` to `0.y.(z+1)` | patch |
| `0.y.z`, y > 0 | `0.y.z` to `0.(y+1).0` | **major** (breaking changes expected) |
| `0.0.z` | any change | **major** (every release may break) |
| `0.y.z` | to `1.0.0` | major |

This matches Cargo's compatibility rules (`^0.3.1` allows `0.3.x` only; `^0.0.3` allows nothing else) and npm's caret behaviour. Both `level` (literal) and `effective` (after the rule) are in the plan JSON; ordering, `--max-level` and the plan text use `effective`. The text shows `minor (treated as major)`. `--literal-semver` switches the rule off.

Why it matters: `--max-level minor` should never silently take `widget-kit 0.3.1 -> 0.4.0`, because that is where the breaking change lives. With the rule on, it needs `--max-level major`.

## Ordering

Steps sort by: (security severity first, only if audit data is present and not disabled), then effective level (patch, minor, major), then dev-only steps before runtime ones, then ecosystem and name. A lockstep group takes the highest level of its members and the worst severity.

Rationale: the cheapest failures come first, so most of the work lands as green commits before a risky major can disturb the picture; each commit is independent, so a later failure never invalidates an earlier one. Vulnerable packages go first because a fix is worth more than tidiness, even when it is a major bump.

## Where "latest" is not the right target

Both npm (`wanted`) and cargo-outdated (`compat`) report the newest version still inside the declared range. When `latest` is above `--max-level` but that in-range version is allowed, the step targets the in-range one and says so in `notes`. Other ecosystems do not report an alternative, so those packages are skipped. `pip` and `go` could in principle offer an in-range pick but `pip list` and `go list -u` only report the latest.

## Caveats

- Semver is a promise, not a guarantee: patch releases break builds sometimes, majors sometimes break nothing. The test run is the real classifier; the label only orders the work.
- Calendar versions (`2024.11.1`) look like majors every year. Use `--only`/`--exclude` or `--max-level major` consciously for such packages.
- Packages that publish breaking changes in minors (many Python data libraries, some Go modules) are not detected; read the notes.
