# cmd.exe and batch files

Legend: **[live]** run on Windows 10 with cmd.exe, **[docs]** from `cmd /?`, `set /?`,
`for /?` and Microsoft docs, **[?]** uncertain.

## Symptom -> cause -> fix

| Symptom | Cause | Fix |
|---|---|---|
| `'Steel' is not recognized as an internal or external command` for a path like `C:\Spool & Steel\app` | `&` separates commands. `cd C:\Spool` ran, then `Steel\app` was run **[live]** | Quote: `cd /d "C:\Spool & Steel\app"` **[live: worked]**, or escape `^&` outside quotes **[live: `echo a^&b` printed `a&b`]** |
| `cmd /c "C:\A & B\t.cmd"` (a quoted path and nothing else) fails with `'C:\A' is not recognized` | `cmd /c` strips the first and last quote unless a list of conditions holds, and a path containing `&` breaks that list **[live; rule per `cmd /?`]** | Add an argument after the quoted path (`"path" arg` ran **[live]**), or `cmd /c call "path"` **[live: ran]**, or skip cmd: PowerShell's `& $path` ran it **[live]**. Doubling the outer quotes from PowerShell 5.1 did **not** work **[live]** (its own argument quoting interferes) |
| `git show HEAD^` shows HEAD | `^` is cmd's escape character and is eaten **[live: `echo HEAD^` printed `HEAD`]** | `git show "HEAD^"`, `HEAD^^`, or `HEAD~1` |
| `i was unexpected at this time.` in a `.cmd` file | `for %i` must be `for %%i` inside batch files **[live]** | `for %%i in (...) do echo %%i` |
| `for %%i` typed at the prompt fails | The reverse: use one `%` interactively **[docs]** | `for %i in (...) do echo %i` |
| `echo 100%` prints `100` | A lone `%` is consumed in batch files **[live: `100%%` printed `100%`]** | Write `%%` |
| `set X=1 && echo [%X%]` shows `[%X%]` or an old value | `%X%` expands when the line is parsed, before `set` runs **[live: stayed unexpanded in `cmd /c`]**; the value also keeps the trailing space before `&&` **[docs; not reproduced]** | `set "X=1"` plus `call echo %X%`, or `setlocal EnableDelayedExpansion` and `!X!` |
| `2>/dev/null` -> "The system cannot find the path specified." | cmd has `NUL`, not `/dev/null` **[live]** | `2>NUL` |
| `ls`, `rm`, `cat`, `grep` not recognized | Not cmd commands; they exist only if Git's `usr\bin` is on PATH **[?]** | `dir`, `del`/`rmdir /s /q`, `type`, `findstr` |
| `python a.py "C:\My Dir\"` loses its closing quote | `\"` is an escaped quote for the C runtime **[live via PowerShell; same parser in cmd]** | Remove or double the trailing `\` |
| `npm run x` fails only when the project path contains `&` | **[?]** Not reproduced: npm 11.7 ran plain scripts and a `.bin\foo.cmd` shim from a folder called `A & B`. Failures come from tools that rebuild the path into a cmd string without quoting | Call `node path\to\entry.js` directly, quote everything, or use the 8.3 short name (`dir /x`) |

## Rules worth knowing **[docs]**

- Special characters outside quotes: `& | < > ^ ( ) %`. Inside double quotes only `%` (and `!` with delayed expansion) still act.
- `cmd /c` strips quotes from the command unless the string has exactly two quotes, no special characters, no spaces in the path, and the path is an executable. Otherwise the first and last quote are stripped; wrapping the whole command in one extra pair of quotes is the documented remedy (`cmd /s /c`), but it did not survive PowerShell 5.1 quoting in a live test **[?]**.
- A line ending in `^` continues on the next line, so `echo a^` plus a blank line swallows the next command.
- `%~dp0` is the script's directory (with trailing `\`); quote it: `"%~dp0tool.exe"`.
- `exit /b N` returns from a script; `exit N` closes the cmd process.
- `if errorlevel 1` means *greater or equal* 1; `%ERRORLEVEL%` is the exact value (and is expanded at parse time inside parenthesised blocks).
- Output of `chcp` shows the console code page (437/850/1252); UTF-8 is `chcp 65001`, which some programs still mishandle **[?]**.
- A `.cmd` file should be ASCII or OEM codepage text; a UTF-8 BOM before `@echo off` produces a garbage first line error **[docs; commonly reported, not tested]**.

## NUL, reserved names

`NUL` is valid as a redirect target in cmd (`> NUL`, `2>NUL`, `type nul > empty.txt`) but
not as a file name (see `git-python-files.md`).
