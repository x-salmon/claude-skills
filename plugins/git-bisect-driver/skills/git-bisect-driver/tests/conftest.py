"""Shared fixtures: invented throwaway repos with a known regression."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))

DRIVER = SKILL / "scripts" / "bisect_driver.py"

# State file content, and the test script that judges it. "BUG" is the regression.
CHECK_PY = """\
import sys
state = open("state.txt").read()
sys.exit(1 if "BUG" in state else 0)
"""


@pytest.fixture(autouse=True)
def git_identity(monkeypatch):
    for key, val in {"GIT_AUTHOR_NAME": "Test Author", "GIT_AUTHOR_EMAIL": "author@example.invalid",
                     "GIT_COMMITTER_NAME": "Test Author", "GIT_COMMITTER_EMAIL": "author@example.invalid",
                     "GIT_CONFIG_NOSYSTEM": "1"}.items():
        monkeypatch.setenv(key, val)


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-c", "core.fsmonitor=false", "-c", "core.autocrlf=false",
                           "-c", "commit.gpgsign=false", "-C", str(repo), *args],
                          capture_output=True, text=True, check=True)
    return done.stdout.strip()


def write(repo: Path, name: str, text: str) -> None:
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())


def commit(repo: Path, message: str) -> str:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def init_repo(path: Path) -> Path:
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    return path


def make_history(path: Path, count: int = 12, bug_at: int = 7, broken: tuple = (),
                 fixed_at: int | None = None) -> tuple[Path, list[str]]:
    """Linear history. state.txt is 'ok' until commit `bug_at`, then 'BUG'.

    Commits listed in `broken` also contain build_broken.flag (for skip tests).
    Returns (repo, shas) where shas[i] is commit i.
    """
    repo = init_repo(path)
    shas = []
    for i in range(count):
        buggy = i >= bug_at and (fixed_at is None or i < fixed_at)
        write(repo, "state.txt", "BUG\n" if buggy else "ok\n")
        write(repo, f"notes/step{i}.txt", f"step {i}\n")
        flag = repo / "build_broken.flag"
        if i in broken:
            write(repo, "build_broken.flag", "x\n")
        elif flag.exists():
            flag.unlink()
        shas.append(commit(repo, f"step {i}"))
    return repo, shas


@pytest.fixture
def check_script(tmp_path) -> Path:
    path = tmp_path / "tools" / "check.py"
    path.parent.mkdir()
    path.write_text(CHECK_PY)
    return path


@pytest.fixture
def history(tmp_path):
    return make_history(tmp_path / "repo")


def run_driver(repo: Path, *extra: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(DRIVER), "--repo", str(repo), "--quiet", *extra]
    return subprocess.run(cmd, capture_output=True, text=True, cwd=cwd or repo, timeout=300)
