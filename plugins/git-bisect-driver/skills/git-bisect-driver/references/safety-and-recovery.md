# Safety and recovery

## Guarantees

- **Preconditions are checked first and nothing is touched when they fail**: not a
  repo, unknown revision, good == bad, good not an ancestor of bad, a bisect already
  in progress, a dirty tracked tree without `--stash`. These exit 2 with no changes.
- **The repo is restored in a `finally` block** after any later outcome: success,
  ambiguity, refused end-point, git error, Ctrl-C. It runs `git bisect reset`, then
  checks out the original branch (or the original detached commit), and pops the
  autostash. `restored.ok` in the report confirms HEAD and branch match the start.
- **The test script is copied outside the repo** so checkouts cannot alter it.
- **After each test run the probe runs `git reset --hard`**, which discards changes the
  test made to tracked files. This is safe only because the tree was clean (or
  stashed) at the start.
- **A failed probe (internal error) exits 255**, which makes `git bisect run` abort
  rather than treat it as good, bad or skip.

## What is not touched or cleaned

- Untracked and ignored files are never deleted. A test that writes untracked build
  output into the repo leaves it behind; write to a temp or ignored directory.
- Commits, branches, tags and the reflog are not modified. The only refs created are
  git's own `refs/bisect/*`, removed by `bisect reset`, and the autostash entry if
  you pass `--stash`.

## --stash

`--stash` runs `git stash push` for **tracked** changes (untracked files do not block a
checkout and stay where they are) and `git stash pop` at the end. If the pop conflicts or
fails, the report says so (`restored.ok` is false, with a note) and the stash stays in
`git stash list`; resolve with `git stash pop` by hand. Only use it with the user's
consent.

## Manual recovery

If the process was killed hard (SIGKILL, power loss, closed terminal) the `finally`
block cannot run. Recover:

```bash
git bisect reset            # leaves bisect mode, returns to the branch bisect started from
git status                  # confirm which commit/branch you are on
git checkout <original-branch>
git stash list              # a "git-bisect-driver autostash" entry means: git stash pop
```

If you are detached with unknown origin, `git reflog` shows the `checkout: moving from
<branch> to <sha>` entries; the first one names the original branch.

Orphaned temp directories named `bisect-driver-*` in the system temp folder are safe to
delete.

## Things the tool will not do

- It will not bisect with a bisect already running; run `git bisect reset` yourself
  first if that session is stale.
- It will not skip the end-point checks. If the test is slow, make it faster rather
  than disabling validation.
- It does not push, commit or rewrite history.

## Concurrency

Do not use the repository while a bisect runs (editors saving files, other git
commands, builds): the working tree is being moved through history. For a long
bisect, run it in a separate clone or `git worktree add` directory and pass `--repo`
pointing there.
