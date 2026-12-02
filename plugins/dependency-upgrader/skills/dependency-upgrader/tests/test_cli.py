import json
import subprocess
import sys

import pytest

import depup
import du_notes
from conftest import SKILL, bad, fake_npm, git_out, ok, pkg_json, write


def run(capsys, *argv):
    code = depup.main([str(a) for a in argv])
    cap = capsys.readouterr()
    return code, cap.out, cap.err


def test_detect_text_and_json(npm_project, capsys):
    code, out, _ = run(capsys, "detect", npm_project)
    assert code == 0 and "npm (npm)" in out and "test:  npm test" in out
    code, out, _ = run(capsys, "detect", npm_project, "--json")
    assert json.loads(out)[0]["ecosystem"] == "npm"


def test_detect_empty_folder(tmp_path, capsys):
    code, out, _ = run(capsys, "detect", tmp_path)
    assert code == 0 and "No supported project" in out


def test_plan_prints_and_saves(npm_project, fake, capsys, tmp_path):
    fake_npm(fake)
    out_file = tmp_path / "plan.json"
    code, out, _ = run(capsys, "plan", npm_project, "--out", out_file)
    assert code == 0 and "mini-log 2.0.0 -> 2.0.3" in out and "lockstep group" in out
    assert json.loads(out_file.read_text(encoding="utf-8"))["version"] == 1


def test_plan_flags_reach_the_planner(npm_project, fake, capsys):
    fake_npm(fake)
    _, out, _ = run(capsys, "plan", npm_project, "--max-level", "patch", "--exclude", "acme-*", "--json")
    plan = json.loads(out)
    assert [s["items"][0]["name"] for s in plan["steps"]] == ["mini-log"]
    assert any(i["reason"] == "excluded by --exclude" for i in plan["skipped"])


def test_plan_with_audit_file(npm_project, fake, capsys):
    fake_npm(fake)
    audit = SKILL / "tests" / "fixtures" / "npm_audit_v7.json"
    _, out, _ = run(capsys, "plan", npm_project, "--audit-file", audit)
    assert "SECURITY high" in out and out.index("acme-ui") < out.index("mini-log")
    _, out, _ = run(capsys, "plan", npm_project, "--audit-file", audit, "--no-security-first")
    assert out.index("mini-log") < out.index("acme-ui")


def test_plan_errors_exit_2(tmp_path, capsys):
    code, _, err = run(capsys, "plan", tmp_path)
    assert code == 2 and err.startswith("error:")
    code, _, err = run(capsys, "plan", tmp_path, "--audit-file", tmp_path / "nope.json")
    assert code == 2


def test_apply_end_to_end_then_report(npm_project, fake, capsys):
    fake_npm(fake, test=lambda c, cwd: bad("1 failing: widget-kit") if pkg_json(cwd)["dependencies"]["widget-kit"] == "^0.4.0" else ok())
    code, out, _ = run(capsys, "apply", npm_project, "--only", "mini-log,widget-kit,tinytest", "--branch", "deps/test")
    assert code == 1                                         # one step failed -> non-zero for CI
    assert "2 upgraded, 1 failed" in out
    assert git_out(npm_project, "branch", "--show-current").strip() == "deps/test"
    code, report, _ = run(capsys, "report", npm_project)
    assert code == 0 and "## Upgraded" in report and "## Failed (rolled back)" in report
    assert "widget-kit" in report and "1 failing" in report
    out_file = npm_project / ".git" / "report.md"
    code, out, _ = run(capsys, "report", npm_project, "--out", out_file)
    assert out_file.exists()
    code, js, _ = run(capsys, "report", npm_project, "--format", "json")
    data = json.loads(js)
    assert data["summary"]["upgraded"] == 2 and data["summary"]["failed"] == 1


def test_apply_all_green_exit_0(npm_project, fake, capsys):
    fake_npm(fake)
    code, out, _ = run(capsys, "apply", npm_project, "--only", "mini-log")
    assert code == 0 and "1 upgraded, 0 failed" in out


def test_apply_dry_run_cli(npm_project, fake, capsys):
    fake_npm(fake)
    code, out, _ = run(capsys, "apply", npm_project, "--dry-run", "--max-level", "minor")
    assert code == 0 and "[dry-run]" in out and "npm install" in out
    assert git_out(npm_project, "branch", "--show-current").strip() == "main"


def test_apply_with_saved_plan(npm_project, fake, capsys, tmp_path):
    fake_npm(fake)
    plan = tmp_path / "plan.json"
    run(capsys, "plan", npm_project, "--only", "mini-log", "--out", plan)
    code, out, _ = run(capsys, "apply", npm_project, "--plan", plan)
    assert code == 0 and "1 upgraded" in out
    code, _, err = run(capsys, "apply", npm_project, "--plan", plan, "--only", "x")
    assert code == 2 and "filters apply when the plan is made" in err
    code, _, err = run(capsys, "apply", npm_project, "--plan", tmp_path / "missing.json")
    assert code == 2


def test_apply_custom_test_cmd_is_split_like_a_shell(npm_project, fake, capsys):
    fake_npm(fake)
    fake.on(["make", "check"], result=ok())
    run(capsys, "apply", npm_project, "--only", "mini-log", "--test-cmd", "make check", "--no-build")
    assert fake.ran("make", "check", ) and not fake.ran("npm", "run", "build")


def test_apply_refuses_dirty_tree(npm_project, fake, capsys):
    fake_npm(fake)
    write(npm_project / "scratch.txt", "x")
    code, _, err = run(capsys, "apply", npm_project, "--only", "mini-log")
    assert code == 2 and "not clean" in err


def test_apply_baseline_red_exit_1(npm_project, fake, capsys):
    fake_npm(fake, test=lambda c, cwd: bad("red"))
    code, out, err = run(capsys, "apply", npm_project, "--only", "mini-log")
    assert code == 1 and "Baseline" in (out + err)


def test_report_without_results(npm_project, capsys):
    code, _, err = run(capsys, "report", npm_project)
    assert code == 2 and "Run `apply` first" in err


def test_report_with_notes_offline(npm_project, fake, capsys):
    fake_npm(fake)
    run(capsys, "apply", npm_project, "--only", "mini-log")
    code, md, _ = run(capsys, "report", npm_project, "--notes", "--offline")
    assert code == 0 and "offline" in md


def test_notes_command_offline_and_changelog_file(tmp_path, capsys):
    write(tmp_path / "package.json", {"dependencies": {"widgets": "^2.0.0"}})
    cl = write(tmp_path / "CL.md", "## 3.0.0\n- BREAKING: gone\n## 2.0.0\n- old\n")
    code, out, _ = run(capsys, "notes", "widgets", "2.0.0", "3.0.0", "--project", tmp_path, "--offline",
                       "--changelog-file", cl)
    assert code == 0 and "BREAKING: gone" in out and "https://www.npmjs.com/package/widgets/v/3.0.0" in out
    code, out, _ = run(capsys, "notes", "widgets", "2.0.0", "3.0.0", "--project", tmp_path, "--offline", "--json")
    assert code == 0 and json.loads(out)["status"] == "offline"


def test_notes_command_network_failure_is_not_an_error(tmp_path, capsys, monkeypatch):
    write(tmp_path / "package.json", {})

    def down(url, **kw):
        raise du_notes.NetworkError("unreachable", offline=True)
    monkeypatch.setattr(du_notes, "http_get", down)
    code, out, _ = run(capsys, "notes", "widgets", "1.0.0", "2.0.0", "--project", tmp_path)
    assert code == 0 and "offline" in out


def test_notes_needs_ecosystem_when_ambiguous(tmp_path, capsys):
    write(tmp_path / "package.json", {})
    write(tmp_path / "go.mod", "module example.invalid/x\n")
    code, _, err = run(capsys, "notes", "foo", "1.0.0", "2.0.0", "--project", tmp_path, "--offline")
    assert code == 2 and "--ecosystem" in err
    code, _, _ = run(capsys, "notes", "foo", "1.0.0", "2.0.0", "--project", tmp_path, "--offline", "--ecosystem", "go")
    assert code == 0


def test_script_runs_as_a_subprocess_without_any_tools(tmp_path):
    write(tmp_path / "go.mod", "module example.invalid/x\n")
    r = subprocess.run([sys.executable, "-I", str(SKILL / "scripts" / "depup.py"), "detect", str(tmp_path)],
                       capture_output=True, text=True)
    assert r.returncode == 0 and "go (go)" in r.stdout
    r = subprocess.run([sys.executable, "-I", str(SKILL / "scripts" / "depup.py"), "--help"],
                       capture_output=True, text=True)
    assert r.returncode == 0 and "apply" in r.stdout


def test_real_run_command_handles_missing_and_timeout(tmp_path):
    import du_common as common
    r = common.run_command(["definitely-not-a-real-command-xyz"], tmp_path)
    assert r.missing and not r.ok and r.rc == 127
    r = common.run_command([sys.executable, "-c", "print('hi')"], tmp_path)
    assert r.ok and r.out.strip() == "hi"
    r = common.run_command([sys.executable, "-c", "import sys; sys.exit(3)"], tmp_path)
    assert r.rc == 3 and not r.ok
    r = common.run_command([sys.executable, "-c", "import time; time.sleep(5)"], tmp_path, timeout=1)
    assert r.timed_out and not r.ok
