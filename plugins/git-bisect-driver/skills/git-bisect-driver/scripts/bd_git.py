"""Git helpers for git-bisect-driver. Stdlib only."""
from __future__ import annotations

import os
import re
import subprocess

GIT_BASE = ["git", "-c", "core.fsmonitor=false", "-c", "advice.detachedHead=false"]
SHA_RE = re.compile(r"^[0-9a-f]{40}$")


class Refusal(Exception):
    """A precondition or check failed; carries the process exit code."""

    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def git(repo: str, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    done = subprocess.run([*GIT_BASE, "-C", repo, *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace", check=False)
    if check and done.returncode != 0:
        detail = (done.stderr or done.stdout).strip()
        raise Refusal(5, f"git {' '.join(args[:2])} failed: {detail}")
    return done


def toplevel(path: str) -> str:
    done = subprocess.run([*GIT_BASE, "-C", path, "rev-parse", "--show-toplevel"],
                          capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise Refusal(2, f"not a git repository: {path}")
    return done.stdout.strip()


def resolve(repo: str, rev: str) -> str:
    done = git(repo, "rev-parse", "--verify", "--quiet", f"{rev}^{{commit}}", check=False)
    sha = done.stdout.strip()
    if done.returncode != 0 or not SHA_RE.match(sha):
        raise Refusal(2, f"cannot resolve '{rev}' to a commit")
    return sha


def is_ancestor(repo: str, older: str, newer: str) -> bool:
    return git(repo, "merge-base", "--is-ancestor", older, newer, check=False).returncode == 0


def bisect_in_progress(repo: str) -> bool:
    path = git(repo, "rev-parse", "--path-format=absolute", "--git-path", "BISECT_LOG").stdout.strip()
    return os.path.exists(path)


def is_dirty(repo: str) -> bool:
    """Tracked changes only; untracked files do not block a checkout."""
    return bool(git(repo, "status", "--porcelain", "--untracked-files=no").stdout.strip())


def current_head(repo: str) -> dict:
    sha = git(repo, "rev-parse", "HEAD").stdout.strip()
    ref = git(repo, "symbolic-ref", "-q", "--short", "HEAD", check=False)
    branch = ref.stdout.strip() if ref.returncode == 0 else None
    return {"sha": sha, "branch": branch}


def stash_changes(repo: str) -> bool:
    """Stash tracked changes. Returns True if a stash entry was created."""
    before = git(repo, "rev-parse", "-q", "--verify", "refs/stash", check=False).stdout.strip()
    git(repo, "stash", "push", "-q", "-m", "git-bisect-driver autostash")
    after = git(repo, "rev-parse", "-q", "--verify", "refs/stash", check=False).stdout.strip()
    return bool(after) and after != before


def checkout_detached(repo: str, sha: str) -> None:
    git(repo, "checkout", "-q", "-f", "--detach", sha)


def restore(repo: str, original: dict, stashed: bool) -> dict:
    """End any bisect, return to the original branch/HEAD, pop our stash."""
    notes: list[str] = []
    git(repo, "bisect", "reset", check=False)
    target = original["branch"] or original["sha"]
    args = ["checkout", "-q", "-f", target] if original["branch"] else \
        ["checkout", "-q", "-f", "--detach", target]
    if git(repo, *args, check=False).returncode != 0:
        notes.append(f"could not check out {target}")
    head = current_head(repo)
    ok = head["sha"] == original["sha"] and head["branch"] == original["branch"]
    if stashed:
        if git(repo, "stash", "pop", "-q", check=False).returncode == 0:
            notes.append("autostash restored")
        else:
            ok = False
            notes.append("autostash could not be re-applied; it is still in `git stash list`")
    return {"branch": head["branch"], "head": head["sha"], "ok": ok, "notes": notes}


def commit_info(repo: str, sha: str) -> dict:
    fmt = git(repo, "show", "-s", "--format=%H%x00%aI%x00%s", sha).stdout.strip().split("\x00")
    parents = git(repo, "rev-list", "--parents", "-n", "1", sha).stdout.split()[1:]
    if parents:
        names = git(repo, "diff", "--name-status", "-M", parents[0], sha).stdout
        stat = git(repo, "diff", "--stat", parents[0], sha).stdout
    else:
        names = git(repo, "diff-tree", "--root", "-r", "--name-status", "--no-commit-id", sha).stdout
        stat = git(repo, "diff-tree", "--root", "-r", "--stat", "--no-commit-id", sha).stdout
    files = []
    for line in names.splitlines():
        parts = line.split("\t")
        files.append({"status": parts[0], "path": " -> ".join(parts[1:])})
    return {"sha": fmt[0], "short": fmt[0][:10], "author_date": fmt[1], "subject": fmt[2],
            "parents": parents, "is_merge": len(parents) > 1, "files": files,
            "diffstat": stat.rstrip()}


def subject(repo: str, sha: str) -> str:
    return git(repo, "show", "-s", "--format=%s", sha, check=False).stdout.strip()
