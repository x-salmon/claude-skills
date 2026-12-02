---
name: windows-shell-traps
description: Avoid and diagnose command failures on Windows in Git Bash (MSYS2), PowerShell 5.1/7 and cmd.exe. Use whenever you run, write or review shell commands, .sh/.ps1/.cmd/.bat files, npm scripts or CI steps on Windows, and whenever a command fails with symptoms like cmd /c hanging, /tmp or /c turning into C:/ paths, a file named NUL, '&&' is not a valid statement separator, NativeCommandError from redirected stderr, UTF-16 or BOM files from Out-File, curl or rm acting oddly in PowerShell, here-string errors, 'export' not recognized, & or ^ in a path, git status hanging (fsmonitor), Filename too long, CRLF in scripts, the Store python stub, UnicodeEncodeError charmap, locked files, or reserved names like CON. A stdlib checker returns rule ids, explanations and corrected commands; references hold tested symptom-to-fix tables and a bash-to-PowerShell translation table.
---

# Windows shell traps

Commands that work on Linux or macOS often fail on Windows in quiet ways: a flag is
rewritten into a drive path, a redirect writes UTF-16, an operator is a parse error. Run
the checker before a command you are unsure about, and read the matching reference when a
command has already failed.

## Steps

1. **Know the shell.** Git Bash (`bash`), Windows PowerShell 5.1 (`powershell5`, the
   `powershell.exe` that ships with Windows), PowerShell 7 (`pwsh`), or `cmd`. If unsure:
   `$PSVersionTable.PSVersion` in PowerShell, `echo $MSYSTEM` in Git Bash. Prefer
   `powershell -NoProfile -ExecutionPolicy Bypass -File x.ps1` over long inline snippets.
2. **Check the command** (paths relative to this skill's folder; Python 3.8+, stdlib only):

   ```
   python scripts/shelltraps.py --shell bash -c "cmd /c dir"
   python scripts/shelltraps.py --shell powershell5 -c "git pull && git push"
   python scripts/shelltraps.py path/to/build.ps1          # shell inferred from .sh/.ps1/.cmd/.bat
   python scripts/shelltraps.py - --shell cmd < script.txt  # stdin
   ```

   Add `--json` for machine-readable output, `--strict` for advisory rules (add
   `-c core.fsmonitor=false` to git calls, flag reads of `.log` files), and
   `--min-severity high` to see only certain failures. Exit code 1 means findings, 0 clean,
   2 bad usage. `--list-rules` lists every rule; `--explain RULE-ID` shows its explanation
   and evidence.
3. **Apply the `fix:` line** for each finding, re-run the checker on the corrected command,
   then run it. The fix is a best-effort rewrite; read it before using it.
4. **After a failure**, match the symptom in the references instead of retrying blindly:
   - Git Bash path rewriting, NUL, backslashes, quoting into PowerShell: `references/git-bash-msys.md`
   - PowerShell 5.1 syntax, encodings, `2>&1`, aliases, argument quoting: `references/powershell-5.1.md`
   - cmd.exe and batch files (`&`, `^`, `%`): `references/cmd-and-batch.md`
   - Git, Python, file locks, reserved names, long paths, `/dev/null` vs `NUL`: `references/git-python-files.md`
   - Bash idiom to PowerShell 5.1 equivalent: `references/translation-table.md`
   - What was tested live and what was not: `references/verification-log.md`

## Quick rules that prevent most failures

- Git Bash calling a Windows program with `/x` flags: `cmd //c`, or prefix `MSYS_NO_PATHCONV=1`.
- Redirect to `/dev/null` in bash, `NUL` in cmd, `$null` in PowerShell. Never `> NUL` in bash.
- PowerShell 5.1: no `&&`, `||`, `?:`, `??`, `?.`. Use `; if ($LASTEXITCODE -eq 0) { ... }`.
- PowerShell 5.1 writes: always `-Encoding utf8` (adds a BOM) or `[IO.File]::WriteAllText` with `UTF8Encoding($false)`; `>` is UTF-16LE.
- Native exe in PowerShell: `curl.exe`, `sc.exe`, `where.exe`; escape `"` as `\"`; judge success by `$LASTEXITCODE`, not `$?`.
- cmd: quote paths containing `&`; `%%i` in batch files; quote `HEAD^`.
- Python: `py -3` or `python`, never assume `python3`; `PYTHONUTF8=1` when output has non-ASCII.
- Do not delete, rename or move something a running program holds open; copy logs first.
- Avoid CON, PRN, AUX, NUL, COM1-9, LPT1-9, trailing dots/spaces, and case-only renames.

## Rules for using this skill

- The checker only reads text. It never runs the command and never edits files.
- A clean result means no known trap matched, not that the command is right. The scanner
  guesses which commands are native programs and does not follow variables or functions.
- Claims in the references are tagged **[live]** (run on a real Windows 10 machine),
  **[docs]** or **[?]** (uncertain). PowerShell 7 claims are documentation only. Say so when
  you rely on an untested one.
- Do not paste real user paths, names or secrets into examples; use `C:\Users\example`.
