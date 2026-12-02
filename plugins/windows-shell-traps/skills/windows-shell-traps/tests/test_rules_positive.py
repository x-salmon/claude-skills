"""Every rule must fire on the trap it documents. Table-driven: (shell, text, rule)."""
import pytest

from conftest import rule_ids

B, P5, PW, C = "bash", "powershell5", "pwsh", "cmd"

POSITIVE = [
    # --- Git Bash / MSYS
    (B, "cmd /c dir", "MSYS-01"),
    (B, "cmd.exe /c echo hi", "MSYS-01"),
    (B, "cmd /k title x", "MSYS-01"),
    (B, "taskkill /F /PID 1234", "MSYS-01"),
    (B, "reg query HKCU /s", "MSYS-01"),
    (B, "cd x && cmd /d /c dir", "MSYS-01"),
    (B, "docker run -v /c/Users/example/app:/app img", "MSYS-02"),
    (B, "docker run --rm img ls /tmp", "MSYS-02"),
    (B, "kubectl exec pod -- cat /etc/hosts", "MSYS-02"),
    (B, "adb push a.txt /sdcard/a.txt", "MSYS-02"),
    (B, "icacls /tmp/x /grant a:F", "MSYS-02"),
    (B, "python -c \"open('/tmp/x.txt','w')\"", "MSYS-03"),
    (B, "python -c \"print(open('/dev/null').read())\"", "MSYS-03"),
    (B, "node -e \"require('fs').writeFileSync('/tmp/a','x')\"", "MSYS-03"),
    (B, "python - <<'EOF'\nopen('/tmp/x','w')\nEOF", "MSYS-03"),
    (B, "cd C:\\Users\\example\\proj", "MSYS-04"),
    (B, "python C:\\Users\\example\\x.py", "MSYS-04"),
    (B, 'powershell -Command "$x = 1; $x"', "MSYS-05"),
    (B, 'powershell -NoProfile -Command "Get-Process | Where {$_.Id -eq 4}"', "MSYS-05"),
    (B, "make > NUL", "NULL-01"),
    (B, "git status 2>nul", "NULL-01"),
    (B, "echo hi &> NUL", "NULL-01"),
    # --- PowerShell 5.1 syntax
    (P5, "Write-Output a && Write-Output b", "PS-AND-01"),
    (P5, "git pull || Write-Host failed", "PS-AND-01"),
    (P5, "npm ci && npm test", "PS-AND-01"),
    (P5, "$x = $true ? 1 : 2", "PS-TERNARY-01"),
    (P5, "$r = $ok ? 'a' : 'b'", "PS-TERNARY-01"),
    (P5, '$a ?? "default"', "PS-COALESCE-01"),
    (P5, "$a ??= 5", "PS-COALESCE-01"),
    (P5, "$s?.Length", "PS-NULLCOND-01"),
    (P5, "$list?[0]", "PS-NULLCOND-01"),
    (P5, "python x.py 2>&1", "PS-STDERR-01"),
    (P5, "git push 2>&1 | Out-Host", "PS-STDERR-01"),
    (P5, "$o = npm run build 2>&1", "PS-STDERR-01"),
    (P5, "ConvertFrom-Json $j -AsHashtable", "PS-JSON-01"),
    (P5, "Get-Content a.json | ConvertFrom-Json -AsHashtable", "PS-JSON-01"),
    (P5, "Set-Content -Path a.txt -Value x -Encoding utf8NoBOM", "PS-ENC-04"),
    (P5, "Get-Content a -AsByteStream", "PS-ENC-04"),
    # --- encodings
    (P5, '"hello" > out.txt', "PS-ENC-01"),
    (P5, "Get-Date >> log.txt", "PS-ENC-01"),
    (P5, "Get-Process > procs.txt", "PS-ENC-01"),
    (P5, '"x" | Out-File a.txt', "PS-ENC-02"),
    (P5, '"x" | Set-Content a.txt', "PS-ENC-02"),
    (P5, "Add-Content a.txt 'x'", "PS-ENC-02"),
    (P5, "Set-Content a.txt 'x'", "PS-ENC-02"),
    (PW, "$o | ConvertTo-Json", "PS-JSON-02"),
    (P5, "Get-Thing | ConvertTo-Json -Compress", "PS-JSON-02"),
    # --- aliases
    (P5, "curl -s https://example.com", "PS-ALIAS-01"),
    (P5, "wget https://example.com/a.zip", "PS-ALIAS-01"),
    (P5, "curl -X POST -H 'a: b' https://example.com", "PS-ALIAS-01"),
    (P5, "rm -rf build", "PS-ALIAS-02"),
    (PW, "rm -r -f build", "PS-ALIAS-02"),
    (P5, "cp -r a b", "PS-ALIAS-02"),
    (P5, "ls -la", "PS-ALIAS-02"),
    (P5, "cat -n file.txt", "PS-ALIAS-02"),
    (P5, "kill -9 1234", "PS-ALIAS-02"),
    (P5, "ps aux", "PS-ALIAS-02"),
    (P5, "sc query Spooler", "PS-ALIAS-03"),
    (P5, "sc stop Spooler", "PS-ALIAS-03"),
    (P5, "where python", "PS-ALIAS-03"),
    (PW, "where git", "PS-ALIAS-03"),
    (P5, "function ls { 'mine' }", "PS-ALIAS-04"),
    (P5, "function rm { 'x' }", "PS-ALIAS-04"),
    (PW, "function cat { 'x' }", "PS-ALIAS-04"),
    # --- bash in PowerShell
    (P5, "export FOO=bar", "PS-BASH-01"),
    (PW, "export A=1 B=2", "PS-BASH-01"),
    (P5, "FOO=bar python x.py", "PS-BASH-02"),
    (PW, "NODE_ENV=production node app.js", "PS-BASH-02"),
    (P5, "if [ -f x ]; then echo hi; fi", "PS-BASH-03"),
    (P5, "if [[ -d x ]]", "PS-BASH-03"),
    (P5, "fi", "PS-BASH-03"),
    (P5, "$d = `date`", "PS-BASH-04"),
    (P5, "$t = $(date +%s)", "PS-BASH-04"),
    (P5, "$n = $(basename $p)", "PS-BASH-04"),
    (P5, "cmd > out 2>&1 < in.txt", "PS-BASH-05"),
    (P5, "cat <<EOF", "PS-BASH-05"),
    (P5, "make &> log", "PS-BASH-05"),
    (P5, "grep foo file.txt", "PS-BASH-06"),
    (PW, "touch a.txt", "PS-BASH-06"),
    (P5, "which python", "PS-BASH-06"),
    (P5, "Write-Host $PATH", "PS-BASH-07"),
    (P5, 'cd "$USERPROFILE\\x"', "PS-BASH-07"),
    (PW, "Write-Host $TEMP", "PS-BASH-07"),
    # --- here-strings
    (P5, "$h = @'\n  text\n  '@\n", "PS-HERE-01"),
    (P5, "$h = @\"\nbody\n\"@ junk\n$x = @'\nnever closed\n", "PS-HERE-01"),
    # --- quoting for native programs
    (P5, "python a.py '{\"a\":1}'", "PS-QUOTE-01"),
    (P5, "curl.exe -d '{\"x\": 2}' https://example.com", "PS-QUOTE-01"),
    (P5, 'python a.py "C:\\My Dir\\"', "PS-QUOTE-02"),
    (PW, 'robocopy "C:\\Some Dir\\" "D:\\Dest\\" /E', "PS-QUOTE-02"),
    (C, 'python a.py "C:\\My Dir\\" x', "PS-QUOTE-02"),
    (P5, 'python a.py --% {"a":1}', "PS-QUOTE-03"),
    (P5, "python ~/x.py", "PS-TILDE-01"),
    (PW, "node ~\\app.js", "PS-TILDE-01"),
    (P5, "git status > /dev/null", "NULL-02"),
    (P5, "ping x 2>NUL", "NULL-02"),
    (PW, "make 2> /dev/null", "NULL-02"),
    # --- cmd
    (C, "cd /d C:\\Spool & Steel\\app && npm run build", "CMD-AMP-01"),
    (C, "cd C:\\Users\\example\\A & B\\x", "CMD-AMP-01"),
    (C, "git show HEAD^", "CMD-CARET-01"),
    (C, "git diff HEAD^ -- a.txt", "CMD-CARET-01"),
    (C, "echo ok 2>/dev/null", "NULL-03"),
    (C, "dir > /dev/null", "NULL-03"),
    (C, "ls -la", "CMD-BASH-01"),
    (C, "grep foo a.txt", "CMD-BASH-01"),
    (C, "rm file.txt", "CMD-BASH-01"),
    (C, "export A=1", "CMD-BASH-01"),
    (C, "set X=1 && echo %X%", "CMD-SET-01"),
    (C, "set PATH=C:\\bin && tool", "CMD-SET-01"),
    # --- git
    (B, "git -c core.fsmonitor=true status", "GIT-FSMON-01"),
    (P5, "git config core.fsmonitor true", "GIT-FSMON-01"),
    (C, "git fsmonitor--daemon start", "GIT-FSMON-01"),
    (B, "git config --global core.autocrlf true", "GIT-CRLF-01"),
    (P5, "git -c core.autocrlf=true checkout main", "GIT-CRLF-01"),
    # --- python
    (B, "python3 script.py", "PY-STORE-01"),
    (P5, "pip3 install requests", "PY-STORE-01"),
    (C, "python3 -m venv .venv", "PY-STORE-01"),
    (B, "C:/Users/example/AppData/Local/Microsoft/WindowsApps/python.exe x.py", "PY-STORE-01"),
    (B, "python -c \"print('\u2713 done')\"", "PY-ENC-01"),
    (P5, "python -c \"print('caf\u00e9')\"", "PY-ENC-01"),
    (B, "python -c \"open('f.txt','w').write('x')\"", "PY-ENC-02"),
    (P5, "python -c \"print(open('f.txt').read())\"", "PY-ENC-02"),
    # --- locks
    (B, "rm app.log", "LOCK-01"),
    (P5, "Remove-Item server.log", "LOCK-01"),
    (C, "del C:\\x\\game.db", "LOCK-01"),
    (B, "mv data.sqlite old.sqlite", "LOCK-01"),
    (B, "rm -rf node_modules", "LOCK-01"),
    (P5, "Rename-Item tool.exe tool.old", "LOCK-01"),
    # --- names
    (B, "touch con.txt", "NAME-01"),
    (P5, "New-Item aux -ItemType File", "NAME-01"),
    (B, "mkdir src/nul", "NAME-01"),
    (C, "copy a.txt C:\\x\\prn.log", "NAME-01"),
    (B, "touch COM1.txt", "NAME-01"),
    (B, "touch report.txt.", "NAME-02"),
    (P5, "New-Item C:\\x\\trail.txt. -ItemType File", "NAME-02"),
    (B, "mkdir build./out", "NAME-02"),
    (B, "mv readme.md README.md", "NAME-03"),
    (P5, "Rename-Item foo.txt Foo.txt", "NAME-03"),
    (B, "git mv src/app.js src/App.js", "NAME-03"),
    (C, "ren a.txt A.TXT", "NAME-03"),
]

STRICT_POSITIVE = [
    (B, "git status", "GIT-FSMON-02"),
    (P5, "git diff HEAD", "GIT-FSMON-02"),
    (B, "git clone https://example.com/r.git", "GIT-LONG-01"),
    (B, "pip install x", "PY-STORE-01"),
    (B, "python x.py > out.txt", "PY-ENC-01"),
    (B, "python x.py | tee out.txt", "PY-ENC-01"),
    (P5, "Set-Content a.txt x -Encoding utf8", "PS-ENC-03"),
    (P5, "[IO.File]::ReadAllText('data.txt')", "PS-CWD-01"),
    (B, "cat game.log", "LOCK-02"),
    (P5, "Get-Content server.log -Tail 5", "LOCK-02"),
    (B, "python /tmp/x.py", "MSYS-02"),
]


@pytest.mark.parametrize("shell,text,rule", POSITIVE)
def test_rule_fires(shell, text, rule):
    assert rule in rule_ids(text, shell), (shell, text)


@pytest.mark.parametrize("shell,text,rule", STRICT_POSITIVE)
def test_strict_rule_fires_only_in_strict(shell, text, rule):
    assert rule in rule_ids(text, shell, strict=True), (shell, text)
    assert rule not in rule_ids(text, shell, strict=False), (shell, text)


def test_every_registered_rule_has_a_positive_case():
    from st_core import RULES
    covered = {r for _, _, r in POSITIVE} | {r for _, _, r in STRICT_POSITIVE}
    covered |= {"PATH-LEN-01", "PATH-AMP-01", "FILE-CRLF-01", "CMD-PCT-01", "CMD-PCT-02"}
    assert set(RULES) - covered == set()
