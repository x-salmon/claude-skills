# Reading changelogs for breaking changes

`depup.py notes PKG FROM TO` collects the release notes for every version after FROM up to and including TO, then pulls out the lines that mention a breaking change. It is a pointer into the notes, not a summary of them.

## Where the notes come from

1. `--changelog-file FILE`, if given.
2. `node_modules/<pkg>/CHANGELOG*` (npm only; no network).
3. Registry metadata gives the repository URL: npm `registry.npmjs.org/<pkg>/<version>` (`repository`), PyPI `pypi.org/pypi/<pkg>/json` (`project_urls`, `home_page`), crates.io `api/v1/crates/<name>` (`crate.repository`), NuGet `v3-flatcontainer/<id>/<ver>/<id>.nuspec` (`<repository url>`, else `projectUrl`), Go module paths on `github.com/...` or `golang.org/x/...`. The registry endpoints are **uncertain** beyond what the skill's tests mock: they were not re-checked against the registries' docs.
4. GitHub releases (`api.github.com/repos/<o>/<r>/releases?per_page=100`) whose tag parses to a version in `(FROM, TO]`. Tags like `v1.2.3`, `1.2.3`, `pkg@1.2.3`, `pkg/v1.2.3` are all understood. In a monorepo, if some tags contain the package's name, only those are used.
5. If there are no matching releases: `CHANGELOG.md`, `CHANGES.md`, `HISTORY.md`, `RELEASES.md` or `NEWS.md` from the default branch, cut into per-version sections by their headings, keeping versions in range.

Only github.com repositories are followed. Others get a link and a message. 100 releases per page is the only page read, so a package with a very long release history between FROM and TO may be incomplete; the result lists which tags it used (`sources`).

## What gets flagged

A line is flagged if it matches (case-insensitive): `breaking` / `breaking change(s)`, `deprecat*`, `remove`, `removed`, `removes`, `removal`, `rename`, `renamed`, `renames`, `drop(s|ped) support`. Bullets are stripped, lines are cut at 300 characters, duplicates are removed.

What it misses, so read the notes yourself for majors:

- Breaking changes described without those words ("`foo()` now requires a callback", "default changed from X to Y", "minimum Node is now 20" is caught only if it says "drop support").
- Headings like "Migration guide" or "Upgrading" that link to a separate page.
- Security-motivated behaviour changes written as fixes.
- Notes that live in a docs site, a blog post or only in commit messages.

It also over-reports: "removed unused dependency" and "fixed a bug where items were removed" match. A flagged line is a reason to read that section, not proof of a break.

## A method for a major

1. Run `notes`, read the flagged lines, then open the release page link and read the full section for each version in range, not only the last.
2. Search your own code for each removed or renamed name before upgrading; a grep is cheaper than a failed build.
3. Check the **engine requirements** (Node, Python, Rust MSRV, Go, target framework) against what you run.
4. Check peer dependencies: does anything else you use declare a range that excludes the new major?
5. Look for codemods the project ships (`npx <pkg>-codemod`, `cargo fix --edition`, `go fix`). Run them as a separate commit, not inside a `depup` step.
6. Then `apply --only <pkg>`. If it fails, the report has the real error; the notes tell you which change caused it.

## Offline and rate limits

Notes are optional. With no network the command exits 0 with status `offline` (nothing found) or `partial` (some local source was used) and a message; `--offline` skips the network on purpose. GitHub's unauthenticated rate limit is low; set `GITHUB_TOKEN` and it is sent to `api.github.com` only, never to registries. Nothing else about the project (names of your own packages, paths) is sent: only the public package name and the two versions go in requests.
