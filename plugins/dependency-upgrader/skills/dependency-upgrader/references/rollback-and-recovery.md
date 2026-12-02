# Rollback and recovery

## What a step does, in order

1. Edit/upgrade: package manager commands (and, for plain pip, a text edit of the pin).
2. If no manifest or lockfile changed: stop, status `skipped` (nothing to commit, nothing to roll back).
3. Run the test command, then the build command.
4. Stage only the changed manifest and lockfiles of that ecosystem and commit.

Any failure in 1, 3 or 4 triggers a rollback. A failure is a non-zero exit, a timeout (`--timeout`, default 900 s), or a command that cannot be found.

## What a rollback does

For the step's ecosystem files that git reports as changed (matched by file name anywhere under the project folder):

- tracked files: `git restore --source=HEAD --staged --worktree -- <files>` (restores both index and working tree);
- untracked files of that kind (for example a lockfile the upgrade created): deleted;
- then it re-checks `git status`; if any of those files is still modified the step's reason ends with `ROLLBACK INCOMPLETE, still modified: ...`.

The output of the failing command (last 4000 characters in `results.json`, everything in `.git/dependency-upgrader/logs/step-NN-<pkg>-<phase>.log`) is kept, and the run continues with the next step unless `--stop-on-failure`.

## What a rollback does not do

| Not restored | Why | What to do |
|---|---|---|
| `node_modules`, virtualenv packages, cargo `target/`, the Go module cache, NuGet packages | They are outside git and outside the "manifests and lockfiles only" rule | `--reinstall-on-rollback` runs the ecosystem's frozen install after each rollback (`npm ci`, `pnpm install --frozen-lockfile`, `yarn install --frozen-lockfile`, `uv sync`, `poetry install`, `pip install -r <files>`, `go mod download`, `dotnet restore`; cargo needs nothing). Or run it yourself after the run |
| Files a test or build created or edited (coverage output, generated code, snapshots) | "Never touch unrelated files" | They are listed in the step's `unrelated_changes` and stay in the worktree, uncommitted. Commit, ignore or delete them; they do not block later steps |
| Commits already made | Each passing step is its own commit | Revert one with `git revert <sha>`; drop the whole run with `git switch <original> && git branch -D deps/upgrade-...` |
| Side effects of the package manager outside the project | Global caches, user-level config | none |

## Preconditions that protect you

- The tree must be clean before `apply` starts, so a rollback can only ever discard the tool's own edits.
- A red baseline aborts before the branch is created: nothing to undo.
- Everything happens on a new branch, so your original branch is untouched whatever happens.

## If the run is interrupted

Ctrl-C, a crash, power loss. The state is simple:

1. `git status` on the upgrade branch. Modified manifest or lockfile files belong to the step that was running. Discard them: `git restore --staged --worktree -- package.json package-lock.json` (list your own files).
2. Untracked lockfile that was created by the step: delete it.
3. Reinstall from the restored lockfile (`npm ci`, `uv sync`, ...).
4. `git log --oneline <base>..HEAD` shows the completed steps; `.git/dependency-upgrader/results.json` has the steps finished before the interruption (it is rewritten after every step).
5. Re-run `plan` (already-upgraded packages no longer show up as outdated) and `apply` on a clean tree.

## If a commit hook fails

A pre-commit hook that rejects the commit counts as a failure in phase `commit`; the step is rolled back and the hook output is in the log. Hooks are never bypassed (`--no-verify` is not used). Fix the hook cause or make the hook compatible with `chore(deps):` messages, then retry that package with `--only`.

## Recovering a bad result after the fact

- A step passed its tests but broke something the tests do not cover: `git revert <sha>` for that commit (each step is one commit, so the revert is small), then add a test for what broke.
- You want the branch gone: `git switch main && git branch -D deps/upgrade-YYYYMMDD`. The original manifests are on the base commit printed in the report.
- You want to retry only the failures: `depup.py plan`, then `apply --only <names>` on a clean tree.

## What `results.json` contains

`version`, `project` (folder name only), `branch`, `base_commit`, `started`/`finished` (UTC), `baseline` (command, ok, output tail), `steps[]` (`id`, `ecosystem`, `status` upgraded/failed/skipped/dry-run, `phase` upgrade/test/build/commit, `reason`, `commit`, `log`, `output_tail`, `unrelated_changes`, `packages[]`), `skipped[]` (what the plan filtered out, with reasons), `warnings[]`. Paths in it are relative; the file never records absolute paths of your machine.
