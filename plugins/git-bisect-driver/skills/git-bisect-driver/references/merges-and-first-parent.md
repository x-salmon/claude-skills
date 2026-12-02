# Merges and --first-parent

## Why merges complicate bisect

History is a graph, not a line. Plain bisect picks commits from all branches
merged between good and bad. That works, but:

- Commits inside a feature branch may not build or pass tests on their own (a
  half-finished branch), producing skips or misleading verdicts.
- The regression may only exist after the *merge* (two branches that each work but
  conflict semantically). Plain bisect then reports the merge commit, and the bug
  is in neither side.

## --first-parent

`--first-parent` follows only the first parent of each commit, i.e. the mainline
as seen from the branch you merged into. Each step tests a state that was actually
integrated. Results:

- Fewer, more meaningful commits; branch-internal breakage is invisible.
- The culprit is usually a merge (or a squash/direct commit). The report marks
  `is_merge: true` and lists parents.
- It requires a git new enough for `git bisect start --first-parent` (2.30+).

Use it when the history has many merges, topic branches may be broken mid-way, or
the team merges only green branches.

## Drilling into the merge

When the culprit is a merge `M` with parents `P1` (mainline) and `P2` (branch tip):

1. Test `P2` itself. If the bug is present there, bisect the branch:
   `--good <merge-base of P1 and P2> --bad P2` (no `--first-parent`).
   `git merge-base P1 P2` gives the fork point.
2. If `P2` does not show the bug and `P1` does not either, the bug is an interaction
   of both sides: inspect `git diff P1 M` (what the merge brought in) and the files
   both sides touched (`git diff --name-only $(git merge-base P1 P2) P1` vs `P2`).
3. If `P1` shows the bug, the culprit is earlier and the first-parent run was wrong:
   rerun with a better test.

## Squash and rebase workflows

With squash merges or rebases the mainline is already linear; `--first-parent` makes
no difference and is harmless.

## Limiting to paths

`--path DIR` (repeatable) restricts bisect to commits touching those paths, which
shrinks the search when you know the subsystem. The end-point checks still use the
full commits. If the bug's real cause is outside the paths, the answer is wrong; use
`--verify` to confirm.

## Octopus and criss-cross merges

Octopus merges (more than two parents) are reported as merges; drill by testing each
parent. Criss-cross history can make "good is an ancestor of bad" true while a
merge-base is ambiguous; prefer a good commit that is a plain ancestor on the
mainline.
