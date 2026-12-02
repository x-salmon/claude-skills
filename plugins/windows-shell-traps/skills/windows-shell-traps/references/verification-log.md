# Verification log

What was actually run, and what was not. Test machine: Windows 10 Home 22H2 (build 19045),
Git for Windows 2.52 (MSYS2 bash, `MSYSTEM=MINGW64`), Windows PowerShell 5.1.19041, Python
3.13, npm 11.7, cmd.exe. **PowerShell 7 (`pwsh`) was not installed**, so no claim about 7 was
run. Scripts were executed from files (`powershell -NoProfile -ExecutionPolicy Bypass -File`)
to avoid the quoting traps being documented.

Each checker rule prints its own `evidence:` line; `shelltraps.py --explain RULE-ID` shows it.

## Verified live

| Area | Result |
|---|---|
| MSYS arg conversion | `/tmp`, `/c/Users/example`, `/d`, `--flag=/tmp`, `-I:/tmp`, `/tmp:/var` rewritten; quoting does not protect; `//tmp` -> `/tmp`; `MSYS_NO_PATHCONV=1` and `MSYS2_ARG_CONV_EXCL='*'` stop it; `MSYS2_ARG_CONV_EXCL=/tmp` excludes only that prefix |
| `cmd /c` from Git Bash | hung at an interactive prompt; `cmd //c` and `MSYS_NO_PATHCONV=1 cmd /c` worked |
| Inline code | `python -c "open('/tmp/x','w')"` wrote `C:\tmp\x`; `/dev/null` -> FileNotFoundError; heredoc same |
| `> NUL` in bash | creates a real file named NUL; `rm NUL` removed it |
| Unquoted `C:\Users\example\x` in bash | became `C:Usersexamplex` |
| bash expanding `$x` in `powershell -Command "..."` | observed repeatedly while testing |
| PS 5.1 `&&`, ternary, `??` | parse errors (exit 1) |
| PS 5.1 `$a?.Length` | no error, printed `0` |
| PS 5.1 `-AsHashtable`, `-Encoding utf8NoBOM` | parameter errors |
| PS 5.1 encodings | `>` and Out-File = UTF-16LE+BOM; Set-Content/Add-Content = ANSI; `-Encoding utf8` = BOM; ascii replaced e-acute with `?`; .NET UTF8Encoding($false) = no BOM; Get-Content read BOM-less UTF-8 as ANSI |
| PS 5.1 `ConvertTo-Json` | depth 2 truncation, no error |
| PS 5.1 `2>&1` on native exe | ErrorRecord objects, `$?` False with exit code 0, throws under `$ErrorActionPreference='Stop'`; `2>$null` also left `$?` False |
| PS 5.1 aliases | curl, wget, rm, sc, ls, cat, cp, mv, kill, ps, echo, diff, sort, tee, man, sleep, where, type, copy, del, dir resolved as listed; `mkdir` is a function; `function ls` is shadowed by the alias |
| PS 5.1 behaviours | `rm -rf`, `cat -n` -> unknown parameter; `sc query` hung on a prompt; `where python` silent; `export`, `FOO=bar cmd`, `if [ ]` fail; here-string indented closer is a parse error |
| PS 5.1 native args | `'{"a":1}'` -> `{a:1}`; `\"` escapes work; `--%` keeps no quotes; trailing `\` before `"` eats the quote; `""` vanishes; `~` literal; `$PWD` vs `[Environment]::CurrentDirectory` differ |
| PS `> /dev/null`, `2>NUL` | errors in 5.1 |
| cmd | `a&b` splits; `^&` escapes; `HEAD^` loses the caret; `%%i` needed in batch, `%i` fails; `100%%` prints `100%`; `/dev/null` not found; quoted `cd /d "x & y"` works |
| cmd /c quote stripping | quoted path alone with `&` failed; `"path" arg` and `call "path" arg` worked |
| Git | `core.fsmonitor=true` starts `fsmonitor-daemon`, visible in tasklist, `fsmonitor--daemon stop` ends it; system `core.autocrlf=true` and a committed LF script checked out as CRLF; `core.ignorecase=true`; `core.longpaths` unset |
| Python | stdout `cp1252`; non-ASCII to a redirected stdout raised UnicodeEncodeError; `PYTHONUTF8=1` and `-X utf8` fixed it; 3.13 `open()` wrote cp1252 bytes; WindowsApps `python.exe`/`python3.exe` are redirector links; `py.exe` in `C:\Windows` |
| File locks | delete and rename failed on a file held with FileShare.Read; read and copy worked; delete worked when the holder allowed Delete sharing |
| Names | `New-Item con.txt`, `NUL.txt`, `aux` failed; `trail.txt.` became `trail.txt`; `Test-Path CASE.TXT` True |
| Paths | `LongPathsEnabled=1`: a 370-char directory was created from PS 5.1 and .NET |
| npm and `&` in path | simple scripts and a `.bin` shim ran fine under npm 11.7 |

## Documented only (not run)

- `MSYS2_ENV_CONV_EXCL`, MSYS2 conversion heuristics beyond the cases listed.
- PowerShell 7 behaviour: default UTF-8 no BOM, chain operators, ternary (7.0), `??` (7.0), `?.` (7.1), `$PSNativeCommandArgumentPassing` (7.3), `$PSNativeCommandUseErrorActionPreference` (7.4), stderr no longer wrapped in 7.2+.
- `<`, `<<`, `&>` unsupported in PowerShell (rules PS-BASH-05).
- `$PATH`/`$USER`/`$TEMP` unset in PowerShell (PS-BASH-07).
- cmd: trailing space after `set X=1 &&`, `^` line continuation, `%ERRORLEVEL%` parse-time expansion, `chcp 65001` caveats, BOM in `.cmd`.
- Python 3.15 UTF-8 default (PEP 686).
- Exclusive-lock behaviour (FileShare.None) and Sysinternals `handle.exe`.
- App execution alias settings page, `fsutil file setCaseSensitiveInfo`, `\\?\` prefix.
- `ConvertTo-Json -Depth` default of 2 in PowerShell 7.

## Not reproduced (reported by users, kept with a warning)

- `git status` **hanging** because of `core.fsmonitor` (only the daemon's start was reproduced).
- CRLF breaking shell scripts: this Git Bash ran CRLF scripts without error. It fails on Linux, WSL, Docker and CI per documentation.
- `npm run` failing in a project path containing `&`.
- `curl`/`wget` aliases in PowerShell 7.
- Whether `$(date +%s)`-style bash utilities exist depends on PATH (GNU `date` was found here because Git's `usr\bin` is on PATH).

## Checker limits

The checker is a heuristic text scanner (no shell is run). It splits lines on `;`, `&&`,
`||`, `|`, `&`, understands quotes, heredocs and here-strings, and skips comments. It does
not follow variables, functions, `eval`, line continuations or multi-line strings, and it
guesses whether a PowerShell command is native from its name. Treat a clean result as "no
known trap matched", not as proof the command is correct.
