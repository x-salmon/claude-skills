"""End-to-end tests: real git repos with a known regression."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import bd_git
import bisect_driver
from conftest import commit, git, init_repo, make_history, run_driver, write


HONEST = "import sys\nsys.exit(1 if 'BUG' in open('state.txt').read() else 0)\n"


def drive(repo, script, *extra):
    done = run_driver(repo, "--script", str(script), "--json", *extra)
    return done, json.loads(done.stdout)


def assert_clean_restore(repo, shas_head, branch="main"):
    assert git(repo, "rev-parse", "HEAD") == shas_head
    assert git(repo, "symbolic-ref", "--short", "HEAD") == branch
    assert not (repo / ".git" / "BISECT_LOG").exists()


def test_finds_known_culprit(history, check_script):
    repo, shas = history
    done, rep = drive(repo, check_script, "--good", shas[0], "--bad", "HEAD")
    assert done.returncode == 0, done.stderr
    assert rep["status"] == "found"
    assert rep["culprit"]["sha"] == shas[7]
    assert rep["culprit"]["subject"] == "step 7"
    assert {f["path"] for f in rep["culprit"]["files"]} == {"state.txt", "notes/step7.txt"}
    assert "state.txt" in rep["culprit"]["diffstat"]
    assert 1 <= rep["steps"] <= 5
    assert rep["culprit"]["author_date"].startswith("20")
    assert rep["restored"]["ok"] is True
    assert_clean_restore(repo, shas[-1])


def test_text_report_has_the_essentials(history, check_script):
    repo, shas = history
    done = run_driver(repo, "--script", str(check_script), "--good", shas[0])
    assert done.returncode == 0
    for needle in (shas[7], "step 7", "state.txt", "Steps:", "Restored: branch main"):
        assert needle in done.stdout


def test_detached_head_is_restored(history, check_script):
    repo, shas = history
    git(repo, "checkout", "-q", "--detach", shas[9])
    done, rep = drive(repo, check_script, "--good", shas[0], "--bad", shas[11])
    assert rep["culprit"]["sha"] == shas[7]
    assert git(repo, "rev-parse", "HEAD") == shas[9]
    assert rep["restored"]["branch"] is None and rep["restored"]["ok"]


def test_refuses_dirty_tree(history, check_script):
    repo, shas = history
    write(repo, "state.txt", "local edit\n")
    done, rep = drive(repo, check_script, "--good", shas[0])
    assert done.returncode == 2
    assert "uncommitted" in rep["message"]
    assert (repo / "state.txt").read_text() == "local edit\n"


def test_stash_flag_restores_local_changes(history, check_script):
    repo, shas = history
    write(repo, "state.txt", "BUG local edit\n")
    done, rep = drive(repo, check_script, "--good", shas[0], "--stash")
    assert done.returncode == 0, done.stderr
    assert rep["culprit"]["sha"] == shas[7]
    assert (repo / "state.txt").read_bytes() == b"BUG local edit\n"
    assert git(repo, "stash", "list") == ""
    assert_clean_restore(repo, shas[-1])


def test_refuses_when_good_is_not_ancestor(history, check_script):
    repo, shas = history
    git(repo, "checkout", "-q", "-b", "side", shas[3])
    write(repo, "side.txt", "x\n")
    side = commit(repo, "side work")
    git(repo, "checkout", "-q", "main")
    done, rep = drive(repo, check_script, "--good", side, "--bad", "main")
    assert done.returncode == 2 and "not an ancestor" in rep["message"]


def test_refuses_same_commit(history, check_script):
    repo, shas = history
    done, rep = drive(repo, check_script, "--good", shas[4], "--bad", shas[4])
    assert done.returncode == 2


def test_refuses_unknown_revision(history, check_script):
    repo, _ = history
    done, rep = drive(repo, check_script, "--good", "no-such-rev")
    assert done.returncode == 2 and "cannot resolve" in rep["message"]


def test_refuses_when_good_commit_fails(history, check_script):
    repo, shas = history
    done, rep = drive(repo, check_script, "--good", shas[8], "--bad", "HEAD")
    assert done.returncode == 3
    assert "good" in rep["message"] and "must pass" in rep["message"]
    assert_clean_restore(repo, shas[-1])


def test_refuses_when_bad_commit_passes(history, check_script):
    repo, shas = history
    done, rep = drive(repo, check_script, "--good", shas[0], "--bad", shas[5])
    assert done.returncode == 3 and "must fail" in rep["message"]
    assert_clean_restore(repo, shas[-1])


def test_refuses_during_existing_bisect(history, check_script):
    repo, shas = history
    git(repo, "bisect", "start", "HEAD", shas[0])
    done, rep = drive(repo, check_script, "--good", shas[0])
    assert done.returncode == 2 and "already in progress" in rep["message"]
    git(repo, "bisect", "reset")


def _script_in_repo_history(tmp_path, final_script: str):
    """check.py is committed from commit 4 on; commit 0 has no script at all."""
    repo = init_repo(tmp_path / "repo")
    shas = []
    for i in range(10):
        write(repo, "state.txt", "BUG\n" if i >= 6 else "ok\n")
        write(repo, f"notes/n{i}.txt", f"{i}\n")
        if i >= 4:
            write(repo, "tools/check.py", final_script if i == 9 else HONEST)
        shas.append(commit(repo, f"step {i}"))
    return repo, shas


def test_in_repo_script_is_copied_so_old_commits_still_have_it(tmp_path):
    repo, shas = _script_in_repo_history(tmp_path, final_script=HONEST)
    done, rep = drive(repo, repo / "tools" / "check.py", "--good", shas[0])
    assert rep["culprit"]["sha"] == shas[6], done.stderr


def test_copied_script_is_the_version_you_pointed_at(tmp_path):
    # HEAD's check.py always passes; a copy of the honest one gives the answer.
    repo, shas = _script_in_repo_history(tmp_path, final_script="raise SystemExit(0)\n")
    honest = tmp_path / "honest.py"
    honest.write_text(HONEST)
    done, rep = drive(repo, honest, "--good", shas[0])
    assert rep["culprit"]["sha"] == shas[6], done.stderr


def test_cmd_mode(history):
    repo, shas = history
    done = run_driver(repo, "--cmd", "git grep -q ok -- state.txt", "--good", shas[0], "--json")
    assert json.loads(done.stdout)["culprit"]["sha"] == shas[7], done.stderr


def test_skips_commits_that_do_not_build(tmp_path):
    skip_script = tmp_path / "check_skip.py"
    skip_script.write_text("import os, sys\n"
                           "if os.path.exists('build_broken.flag'): sys.exit(125)\n"
                           "sys.exit(1 if 'BUG' in open('state.txt').read() else 0)\n")
    repo, shas = make_history(tmp_path / "repo", count=14, bug_at=10, broken=(4, 5, 6, 7, 8))
    done, rep = drive(repo, skip_script, "--good", shas[0])
    assert rep["status"] == "found", rep
    assert rep["culprit"]["sha"] == shas[10]
    assert rep["skipped"], "the broken range sits at the midpoint, something must be skipped"
    assert set(rep["skipped"]) <= {shas[i] for i in (4, 5, 6, 7, 8)}


def test_ambiguous_when_culprit_is_hidden_by_skips(tmp_path):
    skip_script = tmp_path / "check_skip.py"
    skip_script.write_text("import os, sys\n"
                           "if os.path.exists('build_broken.flag'): sys.exit(125)\n"
                           "sys.exit(1 if 'BUG' in open('state.txt').read() else 0)\n")
    # commits 6 and 7 do not build; the bug appears at 7, so 6, 7 or 8 could be first bad
    repo, shas = make_history(tmp_path / "repo", count=10, bug_at=7, broken=(6, 7))
    done, rep = drive(repo, skip_script, "--good", shas[0])
    assert done.returncode == 1, done.stderr
    assert rep["status"] == "ambiguous"
    cand = {c["sha"] for c in rep["candidates"]}
    assert {shas[6], shas[7]} <= cand and shas[5] not in cand
    assert all(c["subject"].startswith("step") for c in rep["candidates"])
    assert_clean_restore(repo, shas[-1])


def sleeper(tmp_path):
    path = tmp_path / "slow.py"
    path.write_text("import sys, time\n"
                    "if 'BUG' in open('state.txt').read(): time.sleep(60)\n"
                    "sys.exit(0)\n")
    return path


def test_timeout_as_bad_finds_hanging_regression(tmp_path):
    repo, shas = make_history(tmp_path / "repo", count=8, bug_at=5)
    done, rep = drive(repo, sleeper(tmp_path), "--good", shas[0], "--timeout", "1.5", "--on-timeout", "bad")
    assert rep["culprit"]["sha"] == shas[5], done.stderr


def test_timeout_as_skip_refuses_because_bad_end_cannot_be_confirmed(tmp_path):
    repo, shas = make_history(tmp_path / "repo", count=8, bug_at=5)
    done, rep = drive(repo, sleeper(tmp_path), "--good", shas[0], "--timeout", "1.5")
    assert done.returncode == 3 and "skip" in rep["message"]


def noisy(tmp_path):
    path = tmp_path / "noisy.py"
    path.write_text("if 'BUG' in open('state.txt').read(): print('WARNING: result is wrong')\n")
    return path


def test_match_regex_counts_output_as_bad(tmp_path):
    repo, shas = make_history(tmp_path / "repo", count=9, bug_at=6)
    done, rep = drive(repo, noisy(tmp_path), "--good", shas[0], "--match", "WARNING")
    assert rep["culprit"]["sha"] == shas[6], done.stderr


def test_without_match_the_noisy_script_is_refused(tmp_path):
    repo, shas = make_history(tmp_path / "repo", count=9, bug_at=6)
    done, rep = drive(repo, noisy(tmp_path), "--good", shas[0])
    assert done.returncode == 3


def test_invalid_match_regex_is_refused(history, check_script):
    repo, shas = history
    done, rep = drive(repo, check_script, "--good", shas[0], "--match", "(")
    assert done.returncode == 2


def intermittent(tmp_path):
    """Fails on every second run, but only where the bug exists."""
    counter = tmp_path / "counter.txt"
    path = tmp_path / "flaky.py"
    path.write_text(f"import os, sys\nc = {str(counter)!r}\n"
                    "if 'BUG' not in open('state.txt').read(): sys.exit(0)\n"
                    "n = int(open(c).read()) if os.path.exists(c) else 0\n"
                    "n += 1\nopen(c, 'w').write(str(n))\nsys.exit(1 if n % 2 == 0 else 0)\n")
    return path


def test_repeat_finds_intermittent_regression(tmp_path):
    repo, shas = make_history(tmp_path / "repo", count=9, bug_at=6)
    done, rep = drive(repo, intermittent(tmp_path), "--good", shas[0], "--repeat", "4")
    assert rep["culprit"]["sha"] == shas[6], done.stderr


def test_single_run_misses_intermittent_regression(tmp_path):
    repo, shas = make_history(tmp_path / "repo", count=9, bug_at=6)
    done, rep = drive(repo, intermittent(tmp_path), "--good", shas[0])
    assert done.returncode == 3


def test_verify_confirms_culprit(history, check_script):
    repo, shas = history
    done, rep = drive(repo, check_script, "--good", shas[0], "--verify")
    assert done.returncode == 0 and rep["verified"] is True
    assert_clean_restore(repo, shas[-1])


def test_path_limit(tmp_path, check_script):
    repo = init_repo(tmp_path / "repo")
    shas = []
    for i in range(10):
        write(repo, "state.txt", "BUG\n" if i >= 6 else "ok\n")
        write(repo, f"docs/d{i}.txt", "doc\n")  # docs-only noise on odd commits
        shas.append(commit(repo, f"step {i}"))
    done, rep = drive(repo, check_script, "--good", shas[0], "--path", "state.txt")
    assert rep["culprit"]["sha"] == shas[6]
    assert rep["paths"] == ["state.txt"]


def merged_repo(tmp_path):
    repo = init_repo(tmp_path / "repo")
    write(repo, "state.txt", "ok\n")
    base = commit(repo, "base")
    write(repo, "main1.txt", "1\n")
    commit(repo, "main 1")
    git(repo, "checkout", "-q", "-b", "feature", base)
    for i in range(3):
        write(repo, f"feat{i}.txt", "f\n")
        if i == 1:
            write(repo, "state.txt", "BUG\n")
        commit(repo, f"feature {i}")
    feature_bug = git(repo, "rev-parse", "HEAD~1")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", "merge feature", "feature")
    merge = git(repo, "rev-parse", "HEAD")
    for i in range(2):
        write(repo, f"after{i}.txt", "a\n")
        commit(repo, f"after {i}")
    return repo, base, merge, feature_bug


def test_first_parent_reports_the_merge(tmp_path, check_script):
    repo, base, merge, _ = merged_repo(tmp_path)
    done, rep = drive(repo, check_script, "--good", base, "--first-parent")
    assert done.returncode == 0, done.stderr
    assert rep["culprit"]["sha"] == merge
    assert rep["culprit"]["is_merge"] is True and rep["first_parent"] is True
    assert "merge" in rep["culprit"]["subject"]


def test_full_history_finds_commit_inside_the_branch(tmp_path, check_script):
    repo, base, _, feature_bug = merged_repo(tmp_path)
    done, rep = drive(repo, check_script, "--good", base)
    assert rep["culprit"]["sha"] == feature_bug, done.stderr
    assert rep["culprit"]["is_merge"] is False


def test_interrupt_restores_repository(history, check_script, monkeypatch):
    repo, shas = history

    def boom(*a, **k):
        raise KeyboardInterrupt

    monkeypatch.setattr(bisect_driver, "bisect_run", boom)
    args = bisect_driver.build_parser().parse_args(
        ["--repo", str(repo), "--script", str(check_script), "--good", shas[0], "--quiet"])
    code, report = bisect_driver.run(args)
    assert code == 130 and report["status"] == "interrupted"
    assert_clean_restore(repo, shas[-1])


def test_internal_error_restores_repository(history, check_script, monkeypatch):
    repo, shas = history

    def broken(*a, **k):
        raise bd_git.Refusal(5, "simulated git failure")

    monkeypatch.setattr(bisect_driver, "bisect_run", broken)
    args = bisect_driver.build_parser().parse_args(
        ["--repo", str(repo), "--script", str(check_script), "--good", shas[0], "--quiet"])
    code, report = bisect_driver.run(args)
    assert code == 5 and report["status"] == "error"
    assert_clean_restore(repo, shas[-1])


def test_cli_requires_a_test(history):
    repo, shas = history
    done = run_driver(repo, "--good", shas[0])
    assert done.returncode == 2 and "required" in done.stderr


def test_not_a_repo(tmp_path, check_script):
    plain = tmp_path / "plain"
    plain.mkdir()
    done = run_driver(plain, "--script", str(check_script), "--good", "HEAD~1", "--json")
    assert done.returncode == 2
    assert json.loads(done.stdout)["status"] == "refused"


def test_cmd_pointing_at_repo_file_warns(history):
    repo, shas = history
    # Check the warning directly: actually running "state.txt" as a command
    # makes Windows open it in Notepad and the run hangs.
    import bisect_driver as bd
    args = bd.build_parser().parse_args(["--cmd", "state.txt", "--good", shas[0]])
    warnings: list[str] = []
    bd._test_command(args, repo, warnings, str(repo))
    assert any("state.txt" in w for w in warnings)
