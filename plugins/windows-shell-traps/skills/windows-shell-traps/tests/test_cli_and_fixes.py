"""CLI behaviour (exit codes, JSON, files, stdin) and that suggested fixes are themselves clean."""
import json
import subprocess
import sys

import pytest

from shelltraps import check

SCRIPT = "shelltraps.py"


@pytest.fixture
def run(skill_dir):
    def _run(*args, stdin=None):
        return subprocess.run([sys.executable, "-I", str(skill_dir / "scripts" / SCRIPT), *args],
                              input=stdin, capture_output=True, text=True, encoding="utf-8")
    return _run


def test_clean_command_exits_zero(run):
    r = run("--shell", "bash", "-c", "ls -la")
    assert r.returncode == 0 and "no known traps" in r.stdout


def test_findings_exit_one_and_text_has_fix(run):
    r = run("--shell", "bash", "-c", "cmd /c dir")
    assert r.returncode == 1
    assert "MSYS-01" in r.stdout and "fix:      cmd //c dir" in r.stdout and "evidence:" in r.stdout


def test_json_output_shape(run):
    r = run("--shell", "powershell5", "-c", "a && b", "--json")
    data = json.loads(r.stdout)
    assert r.returncode == 1 and data["shell"] == "powershell5" and data["count"] == len(data["findings"]) >= 1
    f = data["findings"][0]
    assert {"rule", "severity", "line", "snippet", "message", "fix", "evidence", "title"} <= set(f)


def test_json_clean_has_empty_list(run):
    data = json.loads(run("--shell", "cmd", "-c", "dir", "--json").stdout)
    assert data["findings"] == [] and data["count"] == 0


def test_missing_shell_is_usage_error(run):
    r = run("-c", "ls")
    assert r.returncode == 2 and "--shell" in r.stderr


def test_no_input_is_usage_error(run):
    assert run("--shell", "bash").returncode == 2


def test_bad_shell_rejected(run):
    assert run("--shell", "zsh", "-c", "ls").returncode == 2


def test_missing_file_is_usage_error(run, tmp_path):
    assert run(str(tmp_path / "nope.ps1")).returncode == 2


@pytest.mark.parametrize("name,body,rule", [
    ("a.ps1", "git pull && git push\n", "PS-AND-01"),
    ("a.sh", "cmd /c dir\n", "MSYS-01"),
    ("a.cmd", "for %i in (1) do echo %i\n", "CMD-PCT-01"),
    ("a.bat", "echo 50% done\n", "CMD-PCT-02"),
])
def test_shell_inferred_from_extension(run, tmp_path, name, body, rule):
    p = tmp_path / name
    p.write_bytes(body.encode())
    r = run(str(p), "--json")
    assert rule in {f["rule"] for f in json.loads(r.stdout)["findings"]}


def test_unknown_extension_needs_shell(run, tmp_path):
    p = tmp_path / "script.txt"
    p.write_text("ls")
    assert run(str(p)).returncode == 2
    assert run(str(p), "--shell", "bash").returncode == 0


def test_utf16_script_is_decoded(run, tmp_path):
    p = tmp_path / "w.ps1"
    p.write_bytes("a && b\r\n".encode("utf-16"))   # what `>` writes in PS 5.1
    assert run(str(p)).returncode == 1


def test_utf8_bom_script_is_decoded(run, tmp_path):
    p = tmp_path / "w.ps1"
    p.write_bytes(b"\xef\xbb\xbfa && b\n")
    assert run(str(p)).returncode == 1


def test_stdin_input(run):
    r = run("-", "--shell", "bash", stdin="make > NUL\n")
    assert r.returncode == 1 and "NULL-01" in r.stdout


def test_min_severity_filters(run):
    args = ("--shell", "powershell5", "-c", "Set-Content a.txt x", "--json")
    assert json.loads(run(*args).stdout)["count"] == 1
    assert json.loads(run(*args, "--min-severity", "high").stdout)["count"] == 0
    assert run(*args, "--min-severity", "high").returncode == 0


def test_strict_flag_adds_advisory_rules(run):
    assert run("--shell", "bash", "-c", "git status").returncode == 0
    assert run("--shell", "bash", "-c", "git status", "--strict").returncode == 1


def test_list_rules_and_explain(run):
    out = run("--list-rules").stdout
    assert "MSYS-01" in out and "PS-AND-01" in out and "CMD-AMP-01" in out
    ex = run("--explain", "msys-01")
    assert ex.returncode == 0 and "evidence:" in ex.stdout
    assert run("--explain", "NOPE-99").returncode == 2


def test_output_survives_cp1252_pipe(run):
    r = run("--shell", "bash", "-c", "python -c \"print('\u2713')\"", "--json")
    assert r.returncode == 1 and json.loads(r.stdout)["findings"]


# --- fixes -----------------------------------------------------------------------------
FIXABLE = [
    ("bash", "cmd /c dir", "MSYS-01"),
    ("bash", "taskkill /F /PID 12", "MSYS-01"),
    ("bash", "docker run img ls /tmp", "MSYS-02"),
    ("bash", "cd C:\\Users\\example\\proj", "MSYS-04"),
    ("bash", 'powershell -Command "$x = 1; $x"', "MSYS-05"),
    ("bash", "make > NUL", "NULL-01"),
    ("powershell5", "npm ci && npm test", "PS-AND-01"),
    ("powershell5", "git pull || Write-Host failed", "PS-AND-01"),
    ("powershell5", '"hi" > out.txt', "PS-ENC-01"),
    ("powershell5", '"hi" | Set-Content a.txt', "PS-ENC-02"),
    ("powershell5", "$o | ConvertTo-Json", "PS-JSON-02"),
    ("powershell5", "curl -s https://example.com", "PS-ALIAS-01"),
    ("powershell5", "rm -rf build", "PS-ALIAS-02"),
    ("powershell5", "sc query Spooler", "PS-ALIAS-03"),
    ("powershell5", "export FOO=bar", "PS-BASH-01"),
    ("powershell5", "FOO=bar python x.py", "PS-BASH-02"),
    ("powershell5", "Write-Host $USERPROFILE", "PS-BASH-07"),
    ("powershell5", "python a.py '{\"a\":1}'", "PS-QUOTE-01"),
    ("powershell5", 'python a.py "C:\\My Dir\\"', "PS-QUOTE-02"),
    ("powershell5", "python ~/x.py", "PS-TILDE-01"),
    ("powershell5", "git status > /dev/null", "NULL-02"),
    ("cmd", "cd /d C:\\Spool & Steel\\app && npm run build", "CMD-AMP-01"),
    ("cmd", "git show HEAD^", "CMD-CARET-01"),
    ("cmd", "echo hi 2>/dev/null", "NULL-03"),
    ("cmd", "set X=1 && echo hi", "CMD-SET-01"),
    ("bash", "git -c core.fsmonitor=true status", "GIT-FSMON-01"),
    ("bash", "git config core.autocrlf true", "GIT-CRLF-01"),
    ("bash", "python3 x.py", "PY-STORE-01"),
    ("bash", "python -c \"print('\u2713')\"", "PY-ENC-01"),
    ("bash", "rm app.log", "LOCK-01"),
    ("bash", "mv readme.md README.md", "NAME-03"),
    ("bash", "touch report.txt.", "NAME-02"),
]


@pytest.mark.parametrize("shell,text,rule", FIXABLE)
def test_fix_is_provided_and_no_longer_triggers_rule(shell, text, rule):
    hits = [f for f in check(text, shell) if f.rule == rule]
    assert hits and hits[0].fix, (shell, text)
    fix = hits[0].fix
    if rule in ("PS-ENC-01", "PS-ENC-02"):
        assert "-Encoding" in fix
        return
    fixed_rules = {f.rule for f in check(fix, shell)}
    assert rule not in fixed_rules, (text, fix, fixed_rules)


def test_documented_fix_strings_for_chain_operator():
    f = [x for x in check("git pull && git push", "powershell5") if x.rule == "PS-AND-01"][0]
    assert f.fix == "git pull; if ($LASTEXITCODE -eq 0) { git push }"
    g = [x for x in check("Get-Item a && Get-Item b", "powershell5") if x.rule == "PS-AND-01"][0]
    assert g.fix == "Get-Item a; if ($?) { Get-Item b }"


def test_reserved_name_fix_renames():
    f = [x for x in check("touch con.txt", "bash") if x.rule == "NAME-01"][0]
    assert "con.txt" not in f.fix.replace("_con.txt", "")


def test_findings_are_sorted_and_deduplicated():
    fs = check("a && b\nc && d", "powershell5")
    assert [f.line for f in fs] == sorted(f.line for f in fs)
    assert len({(f.rule, f.line, f.snippet) for f in fs}) == len(fs)


def test_all_rules_have_documented_fields():
    from st_core import RULES, SEVERITY, SHELLS
    for r in RULES.values():
        assert r.severity in SEVERITY and r.title and len(r.why) > 30 and r.evidence
        assert set(r.shells) <= set(SHELLS)
