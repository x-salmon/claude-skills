"""Tests for scripts/discover.py and evals/fixtures/freeze.py.

Every test builds throwaway repos/folders under pytest's tmp_path, with git
isolated from the user's global config. Run: python -m pytest tests -q
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
sys.path.insert(0, str(SKILL / "evals" / "fixtures"))

import discover  # noqa: E402
import freeze  # noqa: E402
import scan_files as sf  # noqa: E402

T0 = 1_760_000_000  # fixed commit time so fresh/stale comparisons are exact
HOUR = 3600


@pytest.fixture(autouse=True)
def isolated_git(tmp_path_factory, monkeypatch):
    cfg = tmp_path_factory.mktemp("gitcfg") / "config"
    cfg.write_text("[init]\n\tdefaultBranch = main\n", encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(cfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for k in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{k}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{k}_EMAIL", "test@example.invalid")


def run(cwd: Path, *args: str, when: int = T0) -> str:
    env = {**os.environ, "GIT_AUTHOR_DATE": f"@{when} +0000", "GIT_COMMITTER_DATE": f"@{when} +0000"}
    res = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, env=env)
    assert res.returncode == 0, res.stderr
    return res.stdout


def write(path: Path, text: str = "x\n", mtime: float | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


def commit(repo: Path, rel: str, text: str, msg: str, when: int = T0) -> None:
    write(repo / rel, text)
    run(repo, "add", rel)
    run(repo, "commit", "-q", "-m", msg, when=when)


def make_repo(path: Path) -> Path:
    path.mkdir(parents=True)
    run(path, "init", "-q")
    commit(path, "README.md", "hello\n", "init")
    return path


def cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(SKILL / "scripts" / "discover.py"), *args],
                          capture_output=True, text=True, encoding="utf-8")


# ---------------------------------------------------------------- git mode

def test_squash_merged_branch_reports_no_unique_patches(tmp_path):
    repo = make_repo(tmp_path / "r")
    run(repo, "checkout", "-q", "-b", "feat")
    commit(repo, "a.txt", "a\n", "feat: a")
    run(repo, "checkout", "-q", "main")
    run(repo, "merge", "-q", "--squash", "feat")
    run(repo, "commit", "-q", "-m", "squash feat")

    feat = next(b for b in discover.branches(repo, "main") if b["name"] == "feat")

    assert feat["merged_into_default"] is False
    assert feat["unique_patches"] == 0


def test_unmerged_branch_counts_its_unique_commits(tmp_path):
    repo = make_repo(tmp_path / "r")
    run(repo, "checkout", "-q", "-b", "wip")
    commit(repo, "w.txt", "w\n", "wip")
    run(repo, "checkout", "-q", "main")

    wip = next(b for b in discover.branches(repo, "main") if b["name"] == "wip")

    assert (wip["ahead"], wip["unique_patches"]) == (1, 1)


def test_artifacts_are_flagged_fresh_or_stale_against_head_commit(tmp_path):
    repo = make_repo(tmp_path / "r")
    write(repo / "test-results" / "junit-old.xml", "<x/>", mtime=T0 - HOUR)
    write(repo / "test-results" / "junit-new.xml", "<x/>", mtime=T0 + HOUR)

    arts = {a["path"]: a["after_ref"] for a in discover.collect_git(repo, 5, 5)["tests"]["artifacts"]}

    assert arts["test-results/junit-old.xml"] is False
    assert arts["test-results/junit-new.xml"] is True


def test_detached_head_is_reported(tmp_path):
    repo = make_repo(tmp_path / "r")
    run(repo, "checkout", "-q", "--detach")

    assert discover.head_info(repo)["detached"] is True


def test_checkout_behind_origin_lists_the_missing_commits(tmp_path):
    bare = tmp_path / "origin.git"
    run(tmp_path, "init", "-q", "--bare", str(bare))
    a = make_repo(tmp_path / "a")
    run(a, "remote", "add", "origin", str(bare))
    run(a, "push", "-q", "-u", "origin", "main")
    run(tmp_path, "clone", "-q", str(bare), str(tmp_path / "b"))
    commit(tmp_path / "b", "plan.md", "phase 5\n", "docs: phase 5 plan", when=T0 + HOUR)
    run(tmp_path / "b", "push", "-q", "origin", "main")
    run(a, "fetch", "-q")
    run(a, "remote", "set-head", "origin", "main")

    report = discover.collect_git(a, 5, 5)

    assert report["head_vs_default"] == {"ahead": 0, "behind": 1}
    assert any("phase 5 plan" in c for c in report["missing_from_head"])
    assert report["last_fetch"] is not None


def test_scan_does_not_write_to_the_repo(tmp_path):
    repo = make_repo(tmp_path / "r")
    # A file whose mtime no longer matches the index makes plain `git status`
    # rewrite .git/index. The scanner must not.
    os.utime(repo / "README.md", (T0 + 5 * HOUR, T0 + 5 * HOUR))
    index = repo / ".git" / "index"
    before = (index.read_bytes(), index.stat().st_mtime, run(repo, "for-each-ref"))

    discover.collect_git(repo, 5, 5)

    assert (index.read_bytes(), index.stat().st_mtime, run(repo, "for-each-ref")) == before


def test_todo_scan_skips_status_md(tmp_path):
    repo = make_repo(tmp_path / "r")
    commit(repo, "src/a.py", "x = 1  # TODO handle errors\n", "a")
    commit(repo, "STATUS.md", "- TODO: decide release channel\n", "status")

    todos = discover.git_todos(repo, 10)

    assert todos["total"] == 1
    assert todos["items"][0].startswith("src/a.py")


def test_console_test_runner_and_build_script_are_found(tmp_path):
    repo = make_repo(tmp_path / "r")
    commit(repo, "tests/App.Tests/App.Tests.csproj",
           "<Project><PropertyGroup><OutputType>Exe</OutputType></PropertyGroup></Project>", "tests")
    commit(repo, "build.ps1", "dotnet build tests\\App.Tests\n& $tests  # run the tests first\n", "build")

    cmds = discover.collect_git(repo, 5, 5)["tests"]["commands"]

    assert any("console test runner" in c for c in cmds)
    assert any(c.startswith("(build script runs tests) build.ps1") for c in cmds)


# ---------------------------------------------------------------- folder mode

def make_mod_folder(root: Path) -> Path:
    write(root / "src" / "Mod.cs", "class Mod {} // TODO hook the shutter\n", mtime=T0)
    write(root / "src" / "Mod.csproj", "<Project/>", mtime=T0 - HOUR)
    write(root / "tests" / "Tests.csproj", "<Project><ItemGroup>xunit</ItemGroup></Project>", mtime=T0 - HOUR)
    write(root / "tests" / "CoreTests.cs", "class CoreTests {}", mtime=T0 - HOUR)
    write(root / "tests" / "bin" / "Debug" / "Tests.dll", "bin", mtime=T0 + 60)
    write(root / "package" / "Mod.dll", "bin", mtime=T0 + 120)
    write(root / "build" / "Mod.dll", "bin", mtime=T0 - 2 * HOUR)
    write(root / "DESIGN.md", "# design\n", mtime=T0)
    return root


def test_folder_mode_uses_newest_source_file_as_reference(tmp_path):
    folder = make_mod_folder(tmp_path / "Mod")

    r = discover.collect_folder(folder, 10)

    assert r["newest_source"]["path"] == "src/Mod.cs"
    assert {b["dir"]: b["after_ref"] for b in r["build_outputs"]} == {"build": False, "package": True}
    assert r["tests"]["test_builds"][0]["after_ref"] is True
    assert "dotnet test tests/Tests.csproj" in r["tests"]["commands"]
    assert r["todos"]["total"] == 1
    assert r["child_projects"] == []  # src/ and tests/ belong to this one project
    assert [d["path"] for d in r["docs"]] == ["DESIGN.md"]


def test_missing_test_project_is_flagged(tmp_path):
    folder = make_mod_folder(tmp_path / "Mod")
    (folder / "tests" / "Tests.csproj").unlink()
    write(folder / "tests" / "obj" / "project.assets.json",
          json.dumps({"project": {"restore": {"projectPath": "C:\\old\\place\\tests\\Tests.csproj"}}}))

    assert sf.missing_test_projects(folder) == ["tests/Tests.csproj"]


def test_cli_routes_plain_folder_and_empty_git_repo_to_folder_mode(tmp_path):
    folder = make_mod_folder(tmp_path / "Mod")
    empty = tmp_path / "empty"
    empty.mkdir()
    run(empty, "init", "-q")
    write(empty / "main.py", "print(1)\n")

    plain, no_commits = cli(str(folder)), cli(str(empty))

    assert plain.returncode == 0 and "## NOT a git repository" in plain.stdout
    assert no_commits.returncode == 0 and "## Git repository with NO commits yet" in no_commits.stdout


def test_cli_rejects_bad_paths(tmp_path):
    assert cli(str(tmp_path / "nope")).returncode == 2
    assert cli(str(tmp_path), str(tmp_path)).returncode == 2


# ---------------------------------------------------------------- sweep

def test_sweep_lists_git_and_folder_projects_and_skips_other_dirs(tmp_path):
    make_repo(tmp_path / "app")
    make_mod_folder(tmp_path / "Mod")
    write(tmp_path / "photos" / "cat.png", "png")

    rows = {r["name"]: r for r in discover.sweep([tmp_path])}

    assert set(rows) == {"app", "Mod"}
    assert rows["app"]["kind"] == "git" and rows["app"]["where"].startswith("main @ ")
    assert rows["Mod"]["kind"] == "folder (no git)"
    assert rows["Mod"]["build"] == "build/ OLDER, package/ newer"


# ---------------------------------------------------------------- fixtures

def test_freeze_round_trip_preserves_what_the_scanner_reports(tmp_path):
    src = make_repo(tmp_path / "src")
    run(src, "tag", "v1")
    run(src, "branch", "old-feature")
    write(src / ".gitignore", "dist/\n")
    run(src, "add", ".gitignore")
    run(src, "commit", "-q", "-m", "ignore dist", when=T0 + HOUR)
    write(src / "dist" / "app.exe", "bin", mtime=T0 + 2 * HOUR)
    write(src / "notes.txt", "uncommitted\n")

    freeze.capture(src, tmp_path / "data")
    freeze.restore(tmp_path / "data", tmp_path / "copy")
    a, b = discover.collect_git(src, 5, 5), discover.collect_git(tmp_path / "copy", 5, 5)

    assert a["head"]["sha"] == b["head"]["sha"]
    assert [x["name"] for x in a["branches"]] == [x["name"] for x in b["branches"]]
    assert a["tags"] == b["tags"]
    assert a["build_outputs"] == b["build_outputs"]
    assert a["working_tree"]["entries"] == b["working_tree"]["entries"]
