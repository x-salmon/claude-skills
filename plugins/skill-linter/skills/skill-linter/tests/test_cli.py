import json
import subprocess
import sys
from pathlib import Path

import skill_lint
from conftest import skill_md, write

SCRIPT = Path(skill_lint.__file__)


def run(*args):
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, timeout=60)


def test_clean_skill_exit_zero(make_skill):
    p = run(make_skill())
    assert p.returncode == 0 and "Summary: 0 error, 0 warn" in p.stdout


def test_error_exit_one(make_skill):
    assert run(make_skill(name="Bad_Name", folder="widget-audit")).returncode == 1


def test_warning_only_exit_depends_on_strict(make_skill):
    d = make_skill(text=skill_md(desc="Tool for widgets"))
    assert run(d).returncode == 0
    assert run(d, "--strict").returncode == 1


def test_json_output_shape(make_skill):
    p = run(make_skill(text=skill_md(desc="Tool for widgets")), "--json")
    data = json.loads(p.stdout)
    assert data["kind"] == "skill" and data["summary"]["warn"] >= 1
    first = data["findings"][0]
    assert {"rule", "severity", "message", "path", "line", "hint"} <= set(first)
    assert data["budget"]["approximate"] is True


def test_ignore_rule_removes_it_and_its_exit_effect(make_skill):
    d = make_skill(name="other", folder="widget-audit")
    assert run(d).returncode == 1
    p = run(d, "--ignore", "NM004")
    assert p.returncode == 0 and "NM004" not in p.stdout


def test_min_severity_hides_but_keeps_exit(make_skill):
    d = make_skill(text=skill_md(desc="Tool for widgets"))
    p = run(d, "--min-severity", "error", "--strict")
    assert p.returncode == 1 and "DS004" not in p.stdout


def test_missing_path_exit_two(tmp_path):
    p = run(tmp_path / "nope")
    assert p.returncode == 2 and "no such path" in p.stderr


def test_unrecognised_folder_exit_two(tmp_path):
    (tmp_path / "random").mkdir()
    assert run(tmp_path).returncode == 2


def test_accepts_skill_md_file_path(make_skill):
    d = make_skill()
    assert run(d / "SKILL.md").returncode == 0


def test_folder_of_skills(tmp_path):
    for n in ("one-skill", "two-skill"):
        write(tmp_path / "skills" / n / "SKILL.md", skill_md(n))
    p = run(tmp_path / "skills")
    assert "skills-dir" in p.stdout and p.returncode == 0


def test_marketplace_run_covers_plugins(make_market):
    p = run(make_market(), "--json")
    assert json.loads(p.stdout)["kind"] == "marketplace" and p.returncode == 0


def test_budget_env_var_is_used(make_skill):
    import os
    env = dict(os.environ, SLASH_COMMAND_TOOL_CHAR_BUDGET="123456")
    p = subprocess.run([sys.executable, "-I", str(SCRIPT), str(make_skill()), "--json"],
                       capture_output=True, text=True, env=env, timeout=60)
    b = json.loads(p.stdout)["budget"]
    assert b["budget_chars"] == 123456 and b["budget_source"] == "SLASH_COMMAND_TOOL_CHAR_BUDGET"


def test_budget_flag_beats_env_and_context_window_scales(make_skill):
    d = make_skill()
    assert json.loads(run(d, "--json", "--budget", "999").stdout)["budget"]["budget_chars"] == 999
    big = json.loads(run(d, "--json", "--context-window", "1000000").stdout)["budget"]["budget_chars"]
    assert big == 40000


def test_privacy_flag_skipped_when_not_found(make_skill):
    p = run(make_skill(), "--privacy", "--json")
    ids = {f["rule"] for f in json.loads(p.stdout)["findings"]}
    assert "PV001" in ids or "PV003" in ids or "PV002" in ids


def test_privacy_findings_are_mapped(make_skill, tmp_path):
    fake = write(tmp_path / "fake_privacy.py",
                 "import json\nprint(json.dumps({'findings': [{'severity': 'high', 'rule': 'email', "
                 "'file': 'SKILL.md', 'line': 2, 'snippet': 'x', 'fix': 'remove'}]}))\n")
    p = run(make_skill(), "--privacy", "--privacy-script", fake, "--json")
    data = json.loads(p.stdout)
    assert p.returncode == 1 and any(f["rule"] == "PV003" and f["severity"] == "error" for f in data["findings"])


def test_text_output_lists_hint_and_line(make_skill):
    p = run(make_skill(text=skill_md(desc="Tool for widgets")))
    assert "hint:" in p.stdout and "SKILL.md" in p.stdout
