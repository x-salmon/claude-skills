import json
import subprocess
import sys

import pt_parse

PLAYTEST = "playtest.py"


def run(skill_dir, *args):
    return subprocess.run([sys.executable, str(skill_dir / "scripts" / PLAYTEST), *args],
                          capture_output=True, text=True, encoding="utf-8")


def test_summary_counts(lantern_text):
    s = pt_parse.summarise(pt_parse.parse(lantern_text))
    assert s["counts"]["PASS"] == 2 and s["counts"]["FAIL"] == 1
    assert s["counts"]["BLOCKED"] == 1 and s["counts"]["NOT RUN"] == 2
    assert s["total"] == 6
    assert s["failed"] == ["LM-03"] and s["blocked"] == ["LM-04"]
    assert s["quick_pass_remaining"] == ["LM-03"]
    assert s["open_bugs"] == ["BUG-1"]


def test_fixed_bug_is_not_open(lantern_text):
    text = lantern_text.replace("**Status:** Open", "**Status:** Fixed (verified run 2)")
    assert pt_parse.summarise(pt_parse.parse(text))["open_bugs"] == []


def test_retired_excluded_from_total_and_stale_pass_flagged():
    text = ("## 1. Loads\n\n### AB-01 · One\n- [x] **Result:** PASS (run 1, v1.0.0; code changed since, retest): saw it load\n"
            "### AB-02 · Two\n- [ ] **Result:** RETIRED\n")
    s = pt_parse.summarise(pt_parse.parse(text))
    assert s["total"] == 1 and s["stale"] == ["AB-01"] and s["counts"]["PASS"] == 1


def test_cli_status(skill_dir, fixtures):
    res = run(skill_dir, "status", str(fixtures / "lantern_mod" / "PLAYTEST.md"))
    assert res.returncode == 0
    assert "2 passed" in res.stdout and "Failed: LM-03" in res.stdout
    data = json.loads(run(skill_dir, "status", "--json", str(fixtures / "lantern_mod" / "PLAYTEST.md")).stdout)
    assert data["counts"]["PASS"] == 2


def test_cli_validate_exit_codes(skill_dir, fixtures, tmp_path):
    good = fixtures / "lantern_mod" / "PLAYTEST.md"
    assert run(skill_dir, "validate", str(good), "--source", str(fixtures / "lantern_mod")).returncode == 0
    bad = tmp_path / "PLAYTEST.md"
    bad.write_text("## 1. Loads\n\n### AB-01 · x\n- [x] **Result:** PASS (run 1): ok\n", encoding="utf-8")
    res = run(skill_dir, "validate", str(bad))
    assert res.returncode == 1 and "no evidence" in res.stdout


def test_cli_strict_turns_warnings_into_failure(skill_dir, skill_dir_template=None):
    template = skill_dir / "assets" / "PLAYTEST-mod.md"
    assert run(skill_dir, "validate", str(template)).returncode == 0
    assert run(skill_dir, "validate", str(template), "--strict").returncode == 1


def test_cli_catches_invented_log_line_with_source(skill_dir, fixtures, tmp_path):
    text = (fixtures / "lantern_mod" / "PLAYTEST.md").read_text(encoding="utf-8")
    bad = tmp_path / "PLAYTEST.md"
    bad.write_text(text.replace("Spawned lantern at player position", "Lantern spawned OK"), encoding="utf-8")
    res = run(skill_dir, "validate", str(bad), "--source", str(fixtures / "lantern_mod"))
    assert res.returncode == 1 and "never invent log lines" in res.stdout


def test_cli_scaffold_json_and_md(skill_dir, fixtures, tmp_path):
    res = run(skill_dir, "scaffold", str(fixtures / "ember_trail"))
    assert json.loads(res.stdout)["loader"] == "godot"
    out = tmp_path / "facts.md"
    assert run(skill_dir, "scaffold", str(fixtures / "notekeeper"), "--format", "md", "--out", str(out)).returncode == 0
    assert "Notekeeper" in out.read_text(encoding="utf-8") or "notekeeper" in out.read_text(encoding="utf-8")


def test_cli_errors_for_missing_input(skill_dir, tmp_path):
    assert run(skill_dir, "status", str(tmp_path / "nope.md")).returncode == 2
    assert run(skill_dir, "scaffold", str(tmp_path / "nope")).returncode == 2
