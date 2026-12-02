# Git, Python, file locks, names and paths on Windows

Legend: **[live]** run on the test machine (Windows 10 22H2, Git for Windows 2.52, Python
3.13); **[docs]** Microsoft / Git / Python documentation; **[?]** uncertain.

## Git

| Symptom | Cause | Fix |
|---|---|---|
| A `git.exe fsmonitor--daemon` process keeps running; the repo folder cannot be deleted or moved; `git status` hangs on some repos | `core.fsmonitor=true` (or `builtin`) starts a per-repo daemon **[live: `git -c core.fsmonitor=true status` printed "fsmonitor-daemon is watching ..." and left a git.exe until `git fsmonitor--daemon stop`]**. The hang itself is widely reported but **[? not reproduced]** | Per command: `git -c core.fsmonitor=false status`. Persistent: `git config core.fsmonitor false`. Stop: `git fsmonitor--daemon stop` |
| Shell scripts fail on Linux/WSL/Docker after a Windows checkout | `core.autocrlf=true` (the installer default; this machine's system config has it **[live]**) writes CRLF. A committed LF script was checked out with `\r\n` **[live: od showed `\r \n`]** | `.gitattributes`: `*.sh text eol=lf` (also `*.bash`, `Dockerfile`); `git config core.autocrlf input`; re-checkout |
| `warning: LF will be replaced by CRLF the next time Git touches it` | Same setting **[live]** | Informational; fix as above |
| `error: unable to create file ...: Filename too long` | Path over 259 chars **[docs]**. On this machine the registry `LongPathsEnabled=1` and a 370-char path was created fine **[live]**, while `core.longpaths` was unset | `git config --global core.longpaths true`; enable `LongPathsEnabled`; shorten the clone path |
| `git mv foo Foo` does nothing or errors | Case-insensitive file system **[live: `core.ignorecase=true`]** | `git mv foo foo.tmp && git mv foo.tmp Foo` |
| `git add` of a file named `aux`, `con.txt`, `nul` fails | Reserved device names, see below | Rename in a Linux checkout/WSL, or use `git update-index` tricks **[?]** |
| Config shows `core.symlinks=false` | Symlinks need Developer Mode or admin **[live: system config]** | Enable Developer Mode, or avoid symlinks |

Git for Windows' bundled `git.exe` is a native program: from Git Bash, `git -C /c/x status`
works because the argument is converted (see `git-bash-msys.md`).

## Python

| Symptom | Cause | Fix |
|---|---|---|
| Store window opens or "Python was not found; run without arguments to install" | `python.exe` / `python3.exe` under `%LOCALAPPDATA%\Microsoft\WindowsApps` are App Execution Alias stubs **[live: both exist and are reparse links to `AppInstallerPythonRedirector.exe`]**. Real installs often provide only `python` and the `py` launcher | `py -3 script.py` (the launcher lived in `C:\Windows` **[live]**), or turn the aliases off in *Settings > Apps > Advanced app settings > App execution aliases* **[docs]** |
| `python3: command not found` | Python on Windows normally has no `python3` | `python` or `py -3` |
| `pip` installs into a different Python | Multiple installs on PATH (three `python.exe` were found here: two real, one stub **[live]**) | `python -m pip ...` or `py -3 -m pip ...`; `where.exe python` / `py -0p` to list |
| `UnicodeEncodeError: 'charmap' codec can't encode character '\u2713'` | stdout is a pipe/file/legacy console, so Python uses the ANSI code page **[live: `sys.stdout.encoding` was `cp1252`; redirect to a file raised the error]** | `PYTHONUTF8=1` **[live: fixed it]**, or `PYTHONIOENCODING=utf-8`, or `python -X utf8` **[live: `locale.getpreferredencoding` became `utf-8`]**. In PowerShell: `$env:PYTHONUTF8='1'` |
| Files written by Python look wrong in other tools | `open()` without `encoding=` used cp1252 **[live: wrote byte `E9` for e-acute on 3.13]** | `open(p, encoding='utf-8')`. UTF-8 mode becomes the default in Python 3.15 per PEP 686 **[docs]** |
| `python -c` works in Git Bash but a path inside it does not | Inline code is not path-converted | See `git-bash-msys.md` |

## File locking

Windows does not let you delete, rename or move a file (or its parent folder) that another
process holds open without delete sharing. Live test with a .NET `FileStream` held open with
`FileShare.Read`:

| Operation while held | Result **[live]** |
|---|---|
| `Remove-Item` | "The process cannot access the file ... because it is being used by another process." |
| `Rename-Item` | same error |
| `Get-Content` (read) | worked (writer allowed read sharing) |
| `Copy-Item` | worked |
| Held with `FileShare.ReadWrite,Delete`: copy and delete | both worked |

So: **copy first, read the copy** for logs of running programs; stop the owner before
deleting (`Get-Process`, `Stop-Process`, Resource Monitor > Associated Handles; `handle.exe`
from Sysinternals **[docs]**). If the owner grabs an exclusive lock (`FileShare.None`, common
for game logs), even read and copy fail **[docs; not reproduced]**. Dev servers lock
`node_modules\.bin` and native `.node` files; `rm -rf node_modules` fails while they run.
`git clean`/checkout fail the same way on open files.

## Names

| Rule | Evidence |
|---|---|
| `CON PRN AUX NUL COM1-9 LPT1-9` are device names, with or without extension (`con.txt`, `aux.js`) | **[live]** `New-Item con.txt` and `NUL.txt` -> "asked to open a device that was not a file"; `aux` -> could not find `\\.\aux`. Docs: *Naming Files, Paths, and Namespaces* |
| Trailing dots and spaces are stripped | **[live]** `New-Item 'trail.txt.'` created `trail.txt` |
| Paths are case-insensitive, case-preserving | **[live]** `Test-Path CASE.TXT` was True for `Case.txt` (per-directory case sensitivity exists via `fsutil file setCaseSensitiveInfo` **[docs]**) |
| In Git Bash, `> NUL` makes a *file* named NUL | **[live]**; `rm NUL` removed it |
| Forbidden characters `< > : " / \ \| ? *` | **[docs]** |

## Path length

MAX_PATH is 260 including the terminating NUL (259 usable characters) **[docs]**. It applies
to many Win32 APIs, Explorer, cmd, and tools without a long-path manifest. It lifts only
when `HKLM\SYSTEM\CurrentControlSet\Control\FileSystem\LongPathsEnabled=1` **and** the
program opts in (recent .NET and Python 3.6+ do) **[docs]**. On the test machine it was
enabled, so a 370-character directory was created from PowerShell 5.1 and .NET **[live]**;
do not assume that on another PC. Workarounds: shorter root (`C:\w\x`), `subst`, the
`\\?\C:\...` prefix for APIs that accept it **[docs]**, `git config core.longpaths true`.

## `/dev/null` vs `NUL` vs `$null`

| Shell | Discard output with | Wrong forms |
|---|---|---|
| Git Bash | `> /dev/null 2>&1` | `> NUL` (creates a file) **[live]** |
| cmd | `> NUL 2>&1` | `/dev/null` -> path not found **[live]** |
| PowerShell 5.1 | `> $null`, `\| Out-Null`, `2>$null` | `> /dev/null` **[live: C:\dev\null]**; `2>NUL` **[live: error]** |
| PowerShell 7 | `$null` | `NUL` **[?]** untested |
| Python | `os.devnull` | `'/dev/null'` **[live: FileNotFoundError]** |
