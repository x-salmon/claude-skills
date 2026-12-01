#!/usr/bin/env python3
"""Freeze a real project into eval fixture data, and rebuild copies from it.

  python freeze.py capture <project> <data-dir>   # read-only on <project>
  python freeze.py restore <data-dir> <dest>      # builds a copy at <dest>

Evals then run against the copy, so they keep working after the real repo
moves on, and the real repo can't be touched by an eval run.

Git repos: all refs (tags, branches, remote-tracking) go into a git bundle,
pinned to their SHAs at capture time. HEAD, upstream config, FETCH_HEAD (the
"last fetch" time), non-Shellby worktree records (so prunable worktrees stay
prunable), uncommitted files, and gitignored build/test output are kept too,
and file modification times are restored, because the skill compares them.
Shellby's own refs/branches/worktrees are app plumbing and are left out.

Plain folders: copied with modification times.

Large ignored files are skipped (see MAX_FILE_BYTES / MAX_DIR_BYTES); the
manifest lists what was left out.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_DIR_BYTES = 200 * 1024 * 1024
SKIP_NAMES = {"node_modules", ".venv", "venv", "__pycache__", ".vs", ".claude", ".git"}
SHELLBY_REF_PREFIXES = ("refs/shellby/", "refs/heads/shellby/")
SHELLBY_PATH_MARK = "/shellby/worktrees/"
WORKTREE_FILES = ("HEAD", "gitdir", "commondir", "locked")


def git(cwd: Path, *args: str, check: bool = True) -> str:
    res = subprocess.run(["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.quotepath=off", "-C", str(cwd), *args],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {res.stderr.strip()}")
    return res.stdout


def lines(text: str) -> list[str]:
    return [ln for ln in text.splitlines() if ln.strip()]


def is_shellby(text: str) -> bool:
    return SHELLBY_PATH_MARK in text.replace("\\", "/").lower()


# ---------------------------------------------------------------- copying

def copy_tree(src: Path, dst: Path, key_root: Path, manifest: dict, budget: int = MAX_DIR_BYTES) -> None:
    """Copy src to dst with mtimes, newest files first, within the size caps.

    Manifest keys (omitted files, dir mtimes) are relative to key_root, the
    project root as it will be laid out on restore."""
    files, dirs = [], []
    for dirpath, dirnames, filenames in os.walk(src):
        dirnames[:] = [d for d in dirnames if d not in SKIP_NAMES]
        dirs.append(Path(dirpath))
        for name in filenames:
            p = Path(dirpath) / name
            st = p.stat()
            files.append((p, st.st_size, st.st_mtime))
    used = 0
    for p, size, _mtime in sorted(files, key=lambda f: -f[2]):
        target = dst / p.relative_to(src)
        rel = target.relative_to(key_root).as_posix()
        if size > MAX_FILE_BYTES or used + size > budget:
            manifest["omitted"].append(rel)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
        used += size
    for d in dirs:
        target = dst / d.relative_to(src)
        target.mkdir(parents=True, exist_ok=True)
        manifest["dir_mtimes"][target.relative_to(key_root).as_posix()] = d.stat().st_mtime


def apply_dir_mtimes(root: Path, dir_mtimes: dict) -> None:
    for rel in sorted(dir_mtimes, key=lambda r: -r.count("/")):
        p = root / rel
        if p.is_dir():
            os.utime(p, (dir_mtimes[rel], dir_mtimes[rel]))


# ---------------------------------------------------------------- capture

def capture_git(src: Path, data: Path, manifest: dict) -> None:
    refs = [ln.split(" ", 1) for ln in lines(git(src, "for-each-ref", "--format=%(objectname) %(refname)"))]
    refs = [(sha, name) for sha, name in refs
            if not name.startswith(SHELLBY_REF_PREFIXES) and name != "refs/remotes/origin/HEAD"]
    git(src, "bundle", "create", str(data / "repo.bundle"), *[name for _sha, name in refs])
    manifest["refs"] = {name: sha for sha, name in refs}
    manifest["head"] = git(src, "symbolic-ref", "-q", "HEAD", check=False).strip() or git(src, "rev-parse", "HEAD").strip()
    manifest["origin_head"] = git(src, "symbolic-ref", "-q", "refs/remotes/origin/HEAD", check=False).strip()
    manifest["config"] = [ln.split(" ", 1) for ln in lines(
        git(src, "config", "--local", "--get-regexp", r"^(remote|branch)\.", check=False))]

    git_dir = Path(git(src, "rev-parse", "--absolute-git-dir").strip())
    fetch_head = git_dir / "FETCH_HEAD"
    if fetch_head.exists():
        manifest["fetch_head"] = {"text": fetch_head.read_text(encoding="utf-8", errors="replace"),
                                  "mtime": fetch_head.stat().st_mtime}
    manifest["worktrees"] = {}
    for wt in sorted((git_dir / "worktrees").glob("*")) if (git_dir / "worktrees").is_dir() else []:
        files = {f: (wt / f).read_text(encoding="utf-8") for f in WORKTREE_FILES if (wt / f).exists()}
        if not is_shellby(files.get("gitdir", "")):
            manifest["worktrees"][wt.name] = files

    manifest["mtimes"] = {}
    for rel in lines(git(src, "ls-files")):
        p = src / rel
        if p.exists():
            manifest["mtimes"][rel] = p.stat().st_mtime
    extra = data / "extra"
    manifest["deleted"] = []
    for entry in git(src, "status", "--porcelain=v1", "-z", "--ignored", "--untracked-files=normal").split("\0"):
        if len(entry) < 4:
            continue
        code, rel = entry[:2], entry[3:].rstrip("/")
        if entry[2] != " " or not set(code) <= set(" MADRCU?!"):
            continue  # second path of a rename record
        top = rel.split("/")[-1]
        if top in SKIP_NAMES or rel.endswith("/obj") or rel == "obj":
            continue
        p = src / rel
        if "D" in code:
            manifest["deleted"].append(rel)
        elif p.is_dir():
            copy_tree(p, extra / rel, extra, manifest)
        elif p.is_file():
            (extra / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, extra / rel)


def capture(src: Path, data: Path) -> None:
    if data.exists() and any(data.iterdir()):
        raise SystemExit(f"error: {data} is not empty")
    data.mkdir(parents=True, exist_ok=True)
    is_git = git(src, "rev-parse", "--show-toplevel", check=False).strip() != ""
    manifest = {"source": str(src), "kind": "git" if is_git else "folder", "omitted": [], "dir_mtimes": {}}
    if is_git:
        capture_git(src, data, manifest)
    else:
        copy_tree(src, data / "tree", data / "tree", manifest)
    (data / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(f"captured {src} -> {data} ({manifest['kind']}; {len(manifest['omitted'])} large files omitted)")


# ---------------------------------------------------------------- restore

def restore_git(data: Path, dest: Path, m: dict) -> None:
    git(dest.parent, "init", "-q", str(dest))
    git(dest, "fetch", "-q", "--update-head-ok", str(data / "repo.bundle"), "refs/*:refs/*")
    for name, sha in m["refs"].items():
        git(dest, "update-ref", name, sha)
    if m["head"].startswith("refs/"):
        git(dest, "symbolic-ref", "HEAD", m["head"])
    else:
        git(dest, "update-ref", "--no-deref", "HEAD", m["head"])
    if m.get("origin_head"):
        git(dest, "symbolic-ref", "refs/remotes/origin/HEAD", m["origin_head"])
    for key, val in m["config"]:
        git(dest, "config", "--add", key, val)
    git(dest, "reset", "-q", "--hard")
    for rel, mtime in m["mtimes"].items():
        p = dest / rel
        if p.exists():
            os.utime(p, (mtime, mtime))
    extra = data / "extra"
    if extra.is_dir():
        shutil.copytree(extra, dest, dirs_exist_ok=True)
    for rel in m["deleted"]:
        (dest / rel).unlink(missing_ok=True)
    apply_dir_mtimes(dest, m["dir_mtimes"])
    git(dest, "update-index", "-q", "--refresh", check=False)
    git_dir = dest / ".git"
    if m.get("fetch_head"):
        fh = git_dir / "FETCH_HEAD"
        fh.write_text(m["fetch_head"]["text"], encoding="utf-8")
        os.utime(fh, (m["fetch_head"]["mtime"], m["fetch_head"]["mtime"]))
    for name, files in m["worktrees"].items():
        wt = git_dir / "worktrees" / name
        wt.mkdir(parents=True, exist_ok=True)
        for fname, text in files.items():
            (wt / fname).write_text(text, encoding="utf-8")


def restore(data: Path, dest: Path) -> None:
    m = json.loads((data / "manifest.json").read_text(encoding="utf-8"))
    if dest.exists() and any(dest.iterdir()):
        raise SystemExit(f"error: {dest} is not empty")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if m["kind"] == "git":
        restore_git(data, dest, m)
    else:
        shutil.copytree(data / "tree", dest, dirs_exist_ok=True)
        apply_dir_mtimes(dest, m["dir_mtimes"])
    print(f"restored {data.name} -> {dest}")


def main() -> int:
    if len(sys.argv) != 4 or sys.argv[1] not in ("capture", "restore"):
        print(__doc__, file=sys.stderr)
        return 2
    a, b = Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve()
    (capture if sys.argv[1] == "capture" else restore)(a, b)
    return 0


if __name__ == "__main__":
    sys.exit(main())
