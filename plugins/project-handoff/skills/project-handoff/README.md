# project-handoff

A Claude Code skill that records where a project actually stands, so status
survives between sessions. It reads the repo and writes two things:

- **STATUS.md**: what's built, what's *verified* vs only *claimed*, open
  decisions, repo hygiene, and the exact next step.
- **A handoff prompt**: a self-contained, paste-ready prompt for a fresh Claude
  session. It goes at the end of STATUS.md and is also shown in chat.

It exists because many projects stall at "built, needs testing", and the next
session can't tell which tests were actually run.

It works on git repos, on plain folders with no git (using file dates as the
timeline), and across many projects at once (a sweep: one table of what's built
but unverified, with no files written).

## The one rule

Nothing is called tested without evidence. Every item gets one level:

| Level | Meaning |
|---|---|
| Verified (this session) | Run now at the current HEAD; command, SHA, date and counts recorded |
| Verified (recorded) | A test artifact or CI result tied to a commit (marked stale if older than HEAD) |
| Claimed | A commit message, doc or note says it works, with no artifact |
| Unverified | Built, no evidence either way, including things only a person can check (in-game, visual, hardware) |

When the skill refreshes an existing STATUS.md, it re-judges old "verified" lines
against the same scale. It keeps your `## Notes` section exactly as written.

## Install

It's already installed if this folder is at `~/.claude/skills/project-handoff`.
Claude Code picks up skills from that directory automatically. To install it
somewhere else, copy the whole folder.

Requirements: `git` and Python 3.8+ on PATH. The script uses only the standard
library.

## Use

Ask Claude naturally, from inside the repo or by naming its path:

- "where did I leave my-app? write a handoff"
- "refresh STATUS.md before I stop for the day"
- "what's actually verified in my-app?"
- "read-only: write the status to ~/notes/ instead of the repo"
- "where's my game mod folder at?" (a folder with no git)
- "which of my projects in ~/Documents are built but not tested?" (sweep)

The skill doesn't commit STATUS.md unless you ask. It runs tests only when that's
safe and quick, and never when you've asked for read-only.

## Helper script

`scripts/discover.py` is a read-only scanner. Every git call uses
`--no-optional-locks`, so even `git status` doesn't touch the index. It uses
`git diff-index` rather than `git diff`, which rewrites the index even with that
flag. It never fetches. `scan_files.py` holds the filesystem checks and
`report_md.py` the Markdown output.

```bash
python scripts/discover.py <repo-or-folder>        # Markdown report
python scripts/discover.py <repo> --json           # machine-readable
python scripts/discover.py <repo> --log 30 --max-todos 50
python scripts/discover.py --sweep ~/Documents ~/Documents/GitHub   # one row per project
```

For a folder with no git (or a repo with no commits yet) it reports recent file
changes by date and uses the newest source file as the reference point for
fresh or stale builds and test results. `--sweep` takes parent folders and
summarises every project under them: branch, last change, behind count,
uncommitted files, test files, recorded results, build output and status docs.

For a git repo it reports:

- HEAD, upstream, ahead/behind vs the default branch, and the last fetch time
- commits on the default branch that the checkout doesn't have, which flags
  plan docs on disk as possibly stale
- recent tags (backup/* tags are counted, not listed)
- build outputs (`dist/`, `release/`, `out/`, `build/`, `publish/`) with the
  newest file's date and whether it's newer than HEAD (indirect evidence only)
- every local branch: merged, unmerged, or "content already on default" (via
  `git cherry`, which catches squash merges)
- remote-only branches, worktrees (including prunable ones) and stashes
- uncommitted paths and diff stat, recent commits, and STATUS.md history
- TODO/FIXME/HACK/XXX markers in tracked and untracked files
- tests: test files, runnable commands (npm scripts, pytest, dotnet test or
  console runners, cargo, go, make, build scripts that run tests), CI configs,
  and on-disk result artifacts (pytest cache, `.trx`, junit, coverage,
  `qa/`, ...) with a fresh-or-stale flag against the HEAD commit time
- compiled test binaries (`tests/**/bin`), which show the tests built, not that
  they ran, and test projects that a build references but that are missing
- status, plan, design and playtest docs, with their last commit

## Tests

```bash
python -m pytest tests -q
```

`tests/test_discover.py` builds throwaway repos and folders (isolated from your
git config) and checks: squash-merged and unmerged branches, fresh vs stale
results, detached HEAD, a checkout behind origin, that a scan leaves
`.git/index` and refs untouched, TODO exclusions, test-runner detection, folder
mode, missing test projects, the CLI, sweep, and the fixture round trip.

## Fixture tool

`evals/fixtures/freeze.py capture <project> <data-dir>` snapshots a project
read-only (every ref as a git bundle pinned to its SHA, plus HEAD, upstream,
worktrees, uncommitted files and file dates), and `freeze.py restore` rebuilds
it. Use it to build your own evals against frozen copies of real repos.

## Files

```
project-handoff/
├── SKILL.md            # instructions Claude follows
├── README.md
├── scripts/
│   ├── discover.py     # read-only scanner: git, no-git folder, --sweep
│   ├── scan_files.py   # filesystem checks (tests, builds, results, TODOs)
│   └── report_md.py    # Markdown output
├── tests/              # pytest suite for the scanner and fixtures
└── evals/fixtures/     # freeze.py snapshot tool
```
