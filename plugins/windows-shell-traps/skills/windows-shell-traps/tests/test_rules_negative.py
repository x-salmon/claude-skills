"""Correct commands must NOT trigger the rule. Table-driven: (shell, text, rule that must stay quiet)."""
import pytest

from conftest import rule_ids

B, P5, PW, C = "bash", "powershell5", "pwsh", "cmd"

NEGATIVE = [
    # --- MSYS
    (B, "cmd //c dir", "MSYS-01"),
    (B, "MSYS_NO_PATHCONV=1 cmd /c dir", "MSYS-01"),
    (B, "export MSYS2_ARG_CONV_EXCL='*'\ncmd /c dir", "MSYS-01"),
    (B, "ls /c", "MSYS-01"),                        # MSYS program: never converted
    (B, "grep -r /tmp .", "MSYS-02"),
    (B, "python /tmp/x.py", "MSYS-02"),             # only advisory under --strict
    (B, "docker run -v //c/Users/example/app://app img", "MSYS-02"),
    (B, "MSYS_NO_PATHCONV=1 docker run img ls /tmp", "MSYS-02"),
    (B, "curl https://example.com/tmp/x", "MSYS-02"),
    (B, "python -c \"print('hello')\"", "MSYS-03"),
    (B, "python -c \"import os; print(os.devnull)\"", "MSYS-03"),
    (B, "echo /tmp/x", "MSYS-03"),
    (B, "cd C:/Users/example/proj", "MSYS-04"),
    (B, "cd 'C:\\Users\\example\\proj'", "MSYS-04"),
    (B, 'cd "C:\\Users\\example\\proj"', "MSYS-04"),
    (B, "powershell -Command 'Get-Process | Select -First 1'", "MSYS-05"),
    (B, 'powershell -Command "Get-Date"', "MSYS-05"),
    (B, "powershell -NoProfile -File x.ps1", "MSYS-05"),
    (B, "make > /dev/null 2>&1", "NULL-01"),
    (B, "echo null > nullable.txt", "NULL-01"),
    # --- PowerShell syntax
    (PW, "Write-Output a && Write-Output b", "PS-AND-01"),     # fine in PowerShell 7
    (P5, "Write-Output 'a && b'", "PS-AND-01"),                # inside a string
    (P5, "Write-Output a; if ($?) { Write-Output b }", "PS-AND-01"),
    (P5, "# a && b", "PS-AND-01"),
    (PW, "$x = $true ? 1 : 2", "PS-TERNARY-01"),
    (P5, "Get-Process | ? { $_.Id -gt 4 }", "PS-TERNARY-01"),
    (P5, "Write-Output 'is it? yes: no'", "PS-TERNARY-01"),
    (P5, "$x = if ($ok) { 1 } else { 2 }", "PS-TERNARY-01"),
    (PW, '$a ?? "d"', "PS-COALESCE-01"),
    (P5, "Write-Output 'what ??'", "PS-COALESCE-01"),
    (PW, "$s?.Length", "PS-NULLCOND-01"),
    (P5, "$s.Length", "PS-NULLCOND-01"),
    (PW, "python x.py 2>&1", "PS-STDERR-01"),
    (P5, "python x.py 2>$null", "PS-STDERR-01"),
    (P5, "Get-Item x 2>&1", "PS-STDERR-01"),                  # cmdlet, not native
    (P5, "ConvertFrom-Json $j", "PS-JSON-01"),
    (PW, "ConvertFrom-Json $j -AsHashtable", "PS-JSON-01"),
    (PW, "Set-Content a.txt x -Encoding utf8NoBOM", "PS-ENC-04"),
    (P5, "Set-Content a.txt x -Encoding utf8", "PS-ENC-04"),
    # --- encodings
    (PW, '"hello" > out.txt', "PS-ENC-01"),
    (P5, "git status > $null", "PS-ENC-01"),
    (P5, "git status 2> $null", "PS-ENC-01"),
    (P5, '"x" | Out-File -Encoding utf8 a.txt', "PS-ENC-01"),
    (P5, '"x" | Out-File -Encoding utf8 a.txt', "PS-ENC-02"),
    (P5, "Set-Content a.txt x -Enc ASCII", "PS-ENC-02"),
    (P5, "Get-Content a.txt", "PS-ENC-02"),
    (P5, "$o | ConvertTo-Json -Depth 5", "PS-JSON-02"),
    (P5, "$o | ConvertTo-Json -depth 5 -Compress", "PS-JSON-02"),
    # --- aliases
    (P5, "curl.exe -s https://example.com", "PS-ALIAS-01"),
    (PW, "curl -s https://example.com", "PS-ALIAS-01"),       # alias status in 7 untested
    (P5, "Invoke-WebRequest https://example.com", "PS-ALIAS-01"),
    (P5, "Remove-Item -Recurse -Force build", "PS-ALIAS-02"),
    (P5, "rm build", "PS-ALIAS-02"),
    (P5, "ls", "PS-ALIAS-02"),
    (P5, "ls C:\\x", "PS-ALIAS-02"),
    (P5, "cat file.txt", "PS-ALIAS-02"),
    (B, "rm -rf build", "PS-ALIAS-02"),
    (P5, "sc.exe query Spooler", "PS-ALIAS-03"),
    (P5, "where.exe python", "PS-ALIAS-03"),
    (P5, "Get-Process | where { $_.Id -gt 4 }", "PS-ALIAS-03"),
    (P5, "sc -Path a.txt -Value x", "PS-ALIAS-03"),
    (P5, "function Get-Thing { 1 }", "PS-ALIAS-04"),
    (P5, "function lsx { 1 }", "PS-ALIAS-04"),
    # --- bash in PowerShell
    (P5, '$env:FOO = "bar"', "PS-BASH-01"),
    (P5, "Write-Host export", "PS-BASH-01"),
    (P5, "$x = 1", "PS-BASH-02"),
    (P5, "$env:FOO = 'bar'; python x.py", "PS-BASH-02"),
    (P5, "if (Test-Path x) { 'y' }", "PS-BASH-03"),
    (P5, "$a = @(1,2)[0]", "PS-BASH-03"),
    (P5, "Write-Host \"`n done\"", "PS-BASH-04"),
    (P5, "$d = Get-Date", "PS-BASH-04"),
    (P5, "$p = $(Get-Location)", "PS-BASH-04"),
    (P5, "cmd 2>&1", "PS-BASH-05"),
    (P5, "Select-String foo a.txt", "PS-BASH-06"),
    (P5, "Get-Command python", "PS-BASH-06"),
    (P5, "Write-Host $env:PATH", "PS-BASH-07"),
    (P5, "Write-Host $HOME $PWD", "PS-BASH-07"),
    (P5, "Write-Host 'costs $PATH'", "PS-BASH-07"),
    # --- here-strings
    (P5, "$h = @'\ntext\n'@\n", "PS-HERE-01"),
    (P5, "$h = @\"\ntext $x\n\"@\n", "PS-HERE-01"),
    (P5, "$h = @'\n    indented body is fine\n'@ | Out-Null\n", "PS-HERE-01"),
    # --- quoting
    (P5, "python a.py '{\\\"a\\\":1}'", "PS-QUOTE-01"),
    (P5, "python a.py 'plain text'", "PS-QUOTE-01"),
    (P5, "Write-Output '{\"a\":1}'", "PS-QUOTE-01"),             # cmdlet, no argv splitting
    (PW, "python a.py '{\"a\":1}'", "PS-QUOTE-01"),             # 7.3+ differs (documented only)
    (P5, 'python a.py "C:\\My Dir\\\\"', "PS-QUOTE-02"),
    (P5, 'python a.py "C:\\My Dir"', "PS-QUOTE-02"),
    (P5, 'Set-Location "C:\\My Dir\\"', "PS-QUOTE-02"),
    (C, 'cd "C:\\My Dir\\"', "PS-QUOTE-02"),
    (P5, "python a.py --% plain", "PS-QUOTE-03"),
    (P5, 'python ~/x.py'.replace("~", "$HOME"), "PS-TILDE-01"),
    (P5, "Get-Content ~/x.txt", "PS-TILDE-01"),
    (P5, "python 'a~b'", "PS-TILDE-01"),
    (P5, "git status > $null", "NULL-02"),
    (P5, "git status *> $null", "NULL-02"),
    (B, "git status > /dev/null", "NULL-02"),
    # --- cmd
    (C, 'cd /d "C:\\Spool & Steel\\app" && npm run build', "CMD-AMP-01"),
    (C, "cd C:\\app & dir", "CMD-AMP-01"),
    (C, "echo a & echo b", "CMD-AMP-01"),
    (C, 'git show "HEAD^"', "CMD-CARET-01"),
    (C, "git show HEAD~1", "CMD-CARET-01"),
    (C, "echo a^&b", "CMD-CARET-01"),
    (C, "echo ok 2>NUL", "NULL-03"),
    (B, "echo ok 2>/dev/null", "NULL-03"),
    (C, "dir", "CMD-BASH-01"),
    (C, "type a.txt", "CMD-BASH-01"),
    (C, 'set "X=1" && echo hi', "CMD-SET-01"),
    (C, "set X=1", "CMD-SET-01"),
    (C, 'set "X=1" & set "Y=2"', "CMD-SET-01"),
    # --- git
    (B, "git -c core.fsmonitor=false status", "GIT-FSMON-01"),
    (B, "git status", "GIT-FSMON-01"),
    (B, "git -c core.fsmonitor=false status", "GIT-FSMON-02"),
    (B, "git config --global core.autocrlf input", "GIT-CRLF-01"),
    (B, "git config core.autocrlf false", "GIT-CRLF-01"),
    (B, "git clone https://example.com/r.git", "GIT-FSMON-01"),
    # --- python
    (B, "python script.py", "PY-STORE-01"),
    (B, "py -3 script.py", "PY-STORE-01"),
    (B, "python -m pip install x", "PY-STORE-01"),
    (B, "PYTHONUTF8=1 python -c \"print('\u2713')\"", "PY-ENC-01"),
    (P5, "$env:PYTHONUTF8 = '1'; python -c \"print('\u2713')\"", "PY-ENC-01"),
    (B, "python -c \"print('ascii only')\"", "PY-ENC-01"),
    (B, "python -X utf8 -c \"print('\u2713')\"", "PY-ENC-01"),
    (B, "python -c \"open('f.txt','w',encoding='utf-8').write('x')\"", "PY-ENC-02"),
    (B, "python -c \"open('f.bin','rb').read()\"", "PY-ENC-02"),
    (B, "PYTHONUTF8=1 python -c \"open('f.txt').read()\"", "PY-ENC-02"),
    # --- locks
    (B, "rm out.txt", "LOCK-01"),
    (B, "rm -rf dist", "LOCK-01"),
    (B, "cp app.log app.copy.log", "LOCK-01"),
    (P5, "Copy-Item server.log server.copy.log", "LOCK-01"),
    (B, "echo rm app.log", "LOCK-01"),
    (B, "cat notes.txt", "LOCK-02"),
    # --- names
    (B, "touch console.txt", "NAME-01"),
    (B, "echo con", "NAME-01"),
    (B, "cmd //c type nul", "NAME-01"),
    (C, "dir > NUL", "NAME-01"),
    (B, "ls aux", "NAME-01"),
    (B, "python -c print(1) > /dev/null", "NAME-01"),
    (B, "touch notes.txt", "NAME-02"),
    (B, "ls .", "NAME-02"),
    (B, "cd ..", "NAME-02"),
    (B, "ls ./src/..", "NAME-02"),
    (B, "echo Done reading file.txt.", "NAME-02"),
    (B, "mv readme.md docs.md", "NAME-03"),
    (B, "mv readme.md README2.md", "NAME-03"),
    (B, "git mv a.js a.js", "NAME-03"),
    (B, "cp a.txt A.txt b/", "NAME-03"),
]


@pytest.mark.parametrize("shell,text,rule", NEGATIVE)
def test_rule_stays_quiet(shell, text, rule):
    assert rule not in rule_ids(text, shell), (shell, text)


def test_clean_scripts_have_no_findings():
    ps = "$ErrorActionPreference = 'Stop'\nSet-Location $PSScriptRoot\n" \
         "git -c core.fsmonitor=false status | Out-Host\n$o = @{a=1} | ConvertTo-Json -Depth 5\n" \
         "[IO.File]::WriteAllText((Join-Path $PWD 'o.json'), $o, (New-Object Text.UTF8Encoding($false)))\n"
    assert rule_ids(ps, P5) == set()
    sh = "#!/usr/bin/env bash\nset -euo pipefail\ncd \"$(dirname \"$0\")\"\nMSYS_NO_PATHCONV=1 docker run --rm img ls /app\n"
    assert rule_ids(sh, B) == set()
    bat = "@echo off\nsetlocal\nfor %%i in (1 2) do echo %%i\necho 100%%\nendlocal\n"
    assert rule_ids(bat, C, is_file=True) == set()
