#!/usr/bin/env python3
"""Read-only discovery of a project's state for project-handoff.

Three modes:
- git repo: HEAD, upstream, branches, worktrees, stashes, uncommitted changes,
  recent log, plus the file checks below.
- plain folder (no git): recent file changes by modification time, with the
  newest source file as the reference point for fresh/stale evidence.
- --sweep DIR...: one summary row per project (git or not) under each DIR.

File checks in every mode: TODO markers, test files/commands/CI, compiled test
binaries, recorded test-result artifacts, build outputs and status/plan docs.

Nothing writes to the project: every git call uses --no-optional-locks so even
`git status` skips its index refresh, and nothing fetches from the network.

Usage: python discover.py [PATH] [--json] [--log N] [--max-todos N]
       python discover.py --sweep DIR [DIR ...] [--json]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import report_md
import scan_files as sf

GIT_TIMEOUT_S = 30
DEFAULT_LOG_COUNT = 15
DEFAULT_MAX_TODOS = 30
MAX_TAGS = 8
BACKUP_TAG_PREFIX = "backup/"
MAX_MISSING_COMMITS = 12
# glob magic so "**/" also matches the top level (plain ":!**/STATUS.md" misses ./STATUS.md).
TODO_EXCLUDES = [f":(exclude,glob){p}" for p in (
    "**/*.min.js", "**/*.map", "**/package-lock.json", "**/*.lock", "**/vendor/**",
    "**/node_modules/**", "**/dist/**", "**/build/**", "**/*.svg", "**/STATUS.md")]
STATUS_DOC_NAMES = ("STATUS.md", "PLAYTEST.md", "HANDOFF.md")


def now() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M")


def git(root: Path, *args: str) -> str | None:
    """Run a read-only git command; return stdout, or None on failure."""
    cmd = ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.quotepath=off", "-C", str(root), *args]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=GIT_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return res.stdout if res.returncode == 0 else None


def lines(text: str | None) -> list[str]:
    return [ln for ln in (text or "").splitlines() if ln.strip()]


def git_toplevel(path: Path) -> Path | None:
    top = git(path, "rev-parse", "--show-toplevel")
    return Path(top.strip()) if top else None


# ---------------------------------------------------------------- git state

def head_info(root: Path) -> dict:
    sha = (git(root, "rev-parse", "HEAD") or "").strip()
    branch = (git(root, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
    info = {"has_commits": bool(sha), "branch": branch or None,
            "sha": sha[:9] or None, "detached": branch == "HEAD"}
    if not sha:
        return info
    meta = (git(root, "log", "-1", "--format=%ct%x09%cd%x09%s",
                "--date=format:%Y-%m-%d %H:%M") or "").strip().split("\t")
    if len(meta) == 3:
        info.update(commit_ts=int(meta[0]), commit_date=meta[1], subject=meta[2])
    info["upstream"] = (git(root, "rev-parse", "--abbrev-ref", "@{upstream}") or "").strip() or None
    track = (git(root, "for-each-ref", "--format=%(upstream:track)", f"refs/heads/{branch}") or "").strip()
    info["upstream_track"] = track or None
    return info


def default_branch(root: Path) -> str | None:
    ref = (git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD") or "").strip()
    if ref:
        return ref
    for cand in ("main", "master", "origin/main", "origin/master"):
        if git(root, "rev-parse", "--verify", "--quiet", cand) is not None:
            return cand
    return None


def ahead_behind(root: Path, base: str, ref: str) -> tuple[int, int] | None:
    parts = (git(root, "rev-list", "--left-right", "--count", f"{base}...{ref}") or "").split()
    return (int(parts[1]), int(parts[0])) if len(parts) == 2 else None


def unique_patches(root: Path, base: str, ref: str) -> int | None:
    """Commits on ref whose patch is not already in base (catches squash/rebase)."""
    out = git(root, "cherry", base, ref)
    return None if out is None else sum(1 for ln in lines(out) if ln.startswith("+"))


def branches(root: Path, base: str | None) -> list[dict]:
    fmt = "%(refname:short)%09%(committerdate:short)%09%(upstream:short)%09%(upstream:track)%09%(subject)"
    merged = set(lines(git(root, "branch", "--format=%(refname:short)", "--merged", base))) if base else set()
    result = []
    for ln in lines(git(root, "for-each-ref", "--sort=-committerdate", f"--format={fmt}", "refs/heads")):
        name, date, upstream, track, subject = (ln.split("\t") + [""] * 5)[:5]
        entry = {"name": name, "date": date, "upstream": upstream or None, "track": track or None,
                 "subject": subject[:90], "merged_into_default": name in merged}
        ab = ahead_behind(root, base, name) if base and name != base.split("/")[-1] else None
        if ab:
            entry["ahead"], entry["behind"] = ab
            if ab[0] and not entry["merged_into_default"]:
                entry["unique_patches"] = unique_patches(root, base, name)
        result.append(entry)
    return result


def remote_only_branches(root: Path) -> list[str]:
    local = set(lines(git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads")))
    remote = lines(git(root, "for-each-ref", "--format=%(refname:short)", "refs/remotes"))
    return [r for r in remote if not r.endswith("/HEAD") and "/" in r and r.split("/", 1)[1] not in local]


def worktrees(root: Path) -> list[dict]:
    items, cur = [], {}
    for ln in (git(root, "worktree", "list", "--porcelain") or "").splitlines():
        if not ln.strip():
            if cur:
                items.append(cur)
            cur = {}
            continue
        key, _, val = ln.partition(" ")
        cur[key] = val or True
    if cur:
        items.append(cur)
    return [{"path": w.get("worktree"), "branch": str(w.get("branch", "")).replace("refs/heads/", "") or None,
             "prunable": bool(w.get("prunable")), "locked": bool(w.get("locked"))} for w in items]


def working_tree(root: Path) -> dict:
    status = lines(git(root, "status", "--porcelain=v1", "--untracked-files=normal"))
    # Plumbing on purpose: porcelain `git diff` refreshes and rewrites .git/index
    # even with --no-optional-locks; diff-index never writes it.
    stat = lines(git(root, "diff-index", "--shortstat", "HEAD"))
    return {"total": len(status),
            "staged": sum(1 for s in status if s[0] not in " ?"),
            "unstaged": sum(1 for s in status if len(s) > 1 and s[1] not in " ?"),
            "untracked": sum(1 for s in status if s.startswith("??")),
            "shortstat": stat[0].strip() if stat else None,
            "entries": status[:report_md.MAX_STATUS_LINES],
            "truncated": len(status) > report_md.MAX_STATUS_LINES,
            "stashes": lines(git(root, "stash", "list", "--format=%gd %cd %gs", "--date=short"))}


def status_doc_history(root: Path) -> dict | None:
    out = (git(root, "log", "-1", "--format=%h%x09%ad", "--date=short", "--", "STATUS.md") or "").strip()
    if not out:
        return None
    sha, date = out.split("\t")
    since = (git(root, "rev-list", "--count", f"{sha}..HEAD") or "").strip()
    return {"last_commit": sha, "date": date, "commits_since": int(since or 0)}


def git_files(root: Path) -> list[str]:
    return lines(git(root, "ls-files")) + lines(git(root, "ls-files", "--others", "--exclude-standard"))


def git_todos(root: Path, max_items: int) -> dict:
    args = ["grep", "-n", "-I", "-w", "--untracked"]
    for word in sf.TODO_WORDS:
        args += ["-e", word]
    hits = [h[:180] for h in lines(git(root, *args, "--", ".", *TODO_EXCLUDES))]
    return sf.summarize_todos(hits, max_items)


def git_docs(root: Path, files: list[str]) -> list[dict]:
    return [{"path": f, "modified": m,
             "last_commit": (git(root, "log", "-1", "--format=%h %ad", "--date=short", "--", f) or "").strip() or "untracked"}
            for f, m in sf.doc_files(root, files)]


def recent_tags(root: Path) -> list[str]:
    """Newest tags, with backup/* tags folded into one count so milestones stay visible."""
    all_tags = lines(git(root, "for-each-ref", "--sort=-creatordate",
                         "--format=%(refname:short) %(creatordate:short)", "refs/tags"))
    backups = [t for t in all_tags if t.lower().startswith(BACKUP_TAG_PREFIX)]
    shown = [t for t in all_tags if not t.lower().startswith(BACKUP_TAG_PREFIX)][:MAX_TAGS]
    if backups:
        shown.append(f"({len(backups)} {BACKUP_TAG_PREFIX}* tags not listed)")
    return shown


def last_fetch(root: Path) -> str | None:
    git_dir = (git(root, "rev-parse", "--git-dir") or "").strip()
    if not git_dir:
        return None
    fh = (Path(git_dir) if Path(git_dir).is_absolute() else root / git_dir) / "FETCH_HEAD"
    return sf.iso(fh.stat().st_mtime) if fh.exists() else None


# ---------------------------------------------------------------- collectors

def collect_git(root: Path, log_count: int, max_todos: int) -> dict:
    head = head_info(root)
    base = default_branch(root) if head["has_commits"] else None
    files = git_files(root)
    ref_ts = head.get("commit_ts")
    report = {
        "mode": "git", "repo": str(root), "generated": now(), "head": head, "default_branch": base,
        "remotes": lines(git(root, "remote", "-v"))[::2], "last_fetch": last_fetch(root),
        "working_tree": working_tree(root),
        "log": lines(git(root, "log", f"-n{log_count}", "--date=short", "--format=%h %ad %s")) if head["has_commits"] else [],
        "branches": branches(root, base) if head["has_commits"] else [],
        "remote_only_branches": remote_only_branches(root), "worktrees": worktrees(root),
        "status_md": status_doc_history(root), "todos": git_todos(root, max_todos),
        "tests": sf.tests_summary(root, files, ref_ts), "docs": git_docs(root, files),
        "build_outputs": sf.build_outputs(root, ref_ts), "tags": recent_tags(root),
    }
    if base and head["has_commits"]:
        ab = ahead_behind(root, base, "HEAD")
        report["head_vs_default"] = {"ahead": ab[0], "behind": ab[1]} if ab else None
        report["missing_from_head"] = lines(git(root, "log", f"-n{MAX_MISSING_COMMITS}", "--date=short",
                                                "--format=%h %ad %s", f"HEAD..{base}")) if ab and ab[1] else []
    return report


def collect_folder(root: Path, max_todos: int) -> dict:
    walked = sf.walk_files(root)
    files = [rel for rel, _m in walked]
    ns = sf.newest_source(walked)
    ref_ts = ns[1] if ns else None
    return {
        "mode": "folder", "repo": str(root), "generated": now(),
        "files_scanned": len(walked), "walk_truncated": len(walked) >= sf.MAX_WALK_FILES,
        "newest_source": {"path": ns[0], "modified": sf.iso(ns[1])} if ns else None,
        # Subfolders like src/ and tests/ of one project are not separate projects.
        "child_projects": [] if sf.looks_like_project(root) else [p.name for p in sf.child_projects(root)],
        "recent_files": sf.recent_files(walked),
        "todos": sf.walk_todos(root, walked, max_todos),
        "tests": sf.tests_summary(root, files, ref_ts),
        "docs": [{"path": f, "modified": m} for f, m in sf.doc_files(root, files)],
        "build_outputs": sf.build_outputs(root, ref_ts),
    }


def _results_cell(arts: list[dict]) -> str:
    fresh = [a for a in arts if a["after_ref"]]
    if fresh:
        return f"fresh: {', '.join(a['path'] for a in fresh[:2])}"
    return f"stale only ({len(arts)})" if arts else "none"


def _status_docs_cell(root: Path) -> str:
    found = [f"{n} {sf.iso((root / n).stat().st_mtime)[:10]}" for n in STATUS_DOC_NAMES if (root / n).exists()]
    return ", ".join(found) or "none"


def has_commits(root: Path) -> bool:
    return git(root, "rev-parse", "--verify", "--quiet", "HEAD") is not None


def sweep_row(path: Path) -> dict:
    top = git_toplevel(path)
    row = {"name": path.name, "path": str(path), "status_docs": _status_docs_cell(path)}
    if top is not None and top.resolve() == path.resolve() and has_commits(path):
        head = head_info(path)
        base = default_branch(path) if head["has_commits"] else None
        ab = ahead_behind(path, base, "HEAD") if base else None
        ref_ts = head.get("commit_ts")
        files = git_files(path)
        builds = sf.build_outputs(path, ref_ts)
        row.update(kind="git", where=f"{head['branch']} @ {head['sha']}" if head["has_commits"] else "no commits",
                   last_change=head.get("commit_date", "-"), behind=str(ab[1]) if ab else "-",
                   uncommitted=str(len(lines(git(path, "status", "--porcelain=v1")))))
    else:
        walked = sf.walk_files(path)
        files = [rel for rel, _m in walked]
        ns = sf.newest_source(walked)
        ref_ts = ns[1] if ns else None
        builds = sf.build_outputs(path, ref_ts)
        no_commits = top is not None and top.resolve() == path.resolve()
        row.update(kind="git, no commits" if no_commits else "folder (no git)", where="-", last_change=sf.iso(ns[1]) if ns else "-",
                   behind="-", uncommitted="-")
    row["test_files"] = sum(1 for f in files if sf.TEST_FILE_RE.search(f))
    row["results"] = _results_cell(sf.artifacts(path, ref_ts))
    row["build"] = ", ".join(f"{b['dir']}/ {'newer' if b['after_ref'] else 'OLDER'}" for b in builds) or "none"
    return row


def sweep(paths: list[Path]) -> list[dict]:
    projects: list[Path] = []
    for p in paths:
        projects += [p] if sf.looks_like_project(p) else sf.child_projects(p)
    return [sweep_row(p) for p in projects]


# ---------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="*", default=["."], help="project path (or folders to sweep)")
    ap.add_argument("--sweep", action="store_true", help="one summary row per project under each path")
    ap.add_argument("--json", action="store_true", help="emit JSON instead of Markdown")
    ap.add_argument("--log", type=int, default=DEFAULT_LOG_COUNT, help="recent commits to list")
    ap.add_argument("--max-todos", type=int, default=DEFAULT_MAX_TODOS)
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    paths = [Path(p).resolve() for p in args.paths]
    bad = [p for p in paths if not p.is_dir()]
    if bad:
        print(f"error: {bad[0]} is not a directory", file=sys.stderr)
        return 2
    if args.sweep:
        rows = sweep(paths)
        print(json.dumps(rows, indent=2) if args.json else report_md.sweep_markdown(rows, now()))
        return 0
    if len(paths) > 1:
        print("error: pass one project path, or use --sweep for several", file=sys.stderr)
        return 2
    top = git_toplevel(paths[0])
    if top is not None and has_commits(top):
        report = collect_git(top, args.log, args.max_todos)
        print(json.dumps(report, indent=2) if args.json else report_md.git_markdown(report))
    else:
        # No git, or git with no commits yet: file dates are the only timeline.
        report = collect_folder(top or paths[0], args.max_todos)
        report["git_no_commits"] = top is not None
        print(json.dumps(report, indent=2) if args.json else report_md.folder_markdown(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
