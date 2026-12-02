# Windows PowerShell 5.1 (and where PowerShell 7 differs)

`powershell.exe` is Windows PowerShell 5.1 (frozen, ships with Windows). `pwsh.exe` is
PowerShell 7+, installed separately. Many "PowerShell" snippets online assume 7. Check
with `$PSVersionTable.PSVersion`.

Legend: **[live]** run on Windows PowerShell 5.1.19041. **[docs]** from Microsoft docs, not
run (PowerShell 7 was **not installed** on the test machine, so every claim about 7 is
**[docs]** or **[?]**). Run scripts with `powershell -NoProfile -ExecutionPolicy Bypass -File x.ps1`.

## Syntax that does not exist in 5.1

| Symptom | Cause | Fix |
|---|---|---|
| `The token '&&' is not a valid statement separator in this version.` | Pipeline chain operators `&&` `\|\|` need 7.0+ **[live; docs]** | `a; if ($LASTEXITCODE -eq 0) { b }` for native `a`, `if ($?)` for cmdlets |
| `Unexpected token '?' in expression or statement` | Ternary needs 7.0+ **[live]** | `$x = if ($c) { 1 } else { 2 }` |
| `Unexpected token '??'` | Null-coalescing needs 7.0 (`??=` too) **[live for ??; docs for ??=]** | `if ($null -ne $a) { $a } else { 'd' }` |
| `$a?.Length` prints `0`, no error | In 5.1 `$a?` is a variable name; null-conditional `?.` and `?[]` arrived in 7.1 **[live; 7.1 per docs]** | Explicit null check. This one fails silently. |
| `A parameter cannot be found that matches parameter name 'AsHashtable'` | `ConvertFrom-Json -AsHashtable` is 6+ **[live]** | Use the PSCustomObject, or `JavaScriptSerializer` |
| `Cannot bind parameter 'Encoding'... utf8NoBOM` | `utf8NoBOM`, `utf8BOM`, `-AsByteStream` are 6+ **[live for utf8NoBOM; docs for rest]** | `-Encoding utf8` (adds BOM) or `[IO.File]::WriteAllText` |

## Output, redirection and encodings

All **[live]** unless marked. `h` + e-acute + `llo` was written and the first bytes read back.

| Command (5.1) | Bytes written |
|---|---|
| `"h?llo" > a.txt` | `FF FE 68 00 E9 00 ...`: UTF-16LE with BOM |
| `... \| Out-File b.txt` | same, UTF-16LE with BOM |
| `... \| Set-Content c.txt` | `68 E9 6C 6C 6F 0D 0A`: ANSI (system code page), non-Latin text becomes `?` |
| `... \| Set-Content -Encoding utf8 d.txt` | `EF BB BF 68 C3 A9 ...`: UTF-8 **with BOM** |
| `... \| Out-File -Encoding utf8 e.txt` | UTF-8 with BOM |
| `... \| Out-File -Encoding ascii f.txt` | `68 3F 6C 6C 6F`: e-acute became `?` |
| `... \| Add-Content g.txt` | ANSI |
| `[IO.File]::WriteAllText(p, s, (New-Object Text.UTF8Encoding($false)))` | UTF-8 **no BOM** |

Consequences: JSON parsers, shebang lines, `.env` loaders, and `git diff` all dislike a BOM or
NUL bytes. Always pass `-Encoding`; for BOM-less UTF-8 use the .NET call above.
In **PowerShell 7** the default is UTF-8 without BOM for `>`, Out-File, Set-Content, and
`-Encoding utf8` means no BOM **[docs]**. Reading is the mirror image: BOM-less UTF-8
read by `Get-Content` in 5.1 is decoded as ANSI (`hÃ©`); add `-Encoding UTF8` **[live]**.

`ConvertTo-Json` stops at `-Depth 2` and writes the *type name* for deeper objects
(`"c":"System.Collections.Hashtable"`) with no warning **[live]**; always pass `-Depth`.

## stderr from native programs (`2>&1`)

**[live]** with `cmd /c "echo out & echo err 1>&2" 2>&1`:

- stdout lines arrive as strings, stderr lines as `ErrorRecord` objects (red NativeCommandError text in a host).
- `$?` is `False` afterwards although `$LASTEXITCODE` is `0`.
- `2>$null` also left `$?` `False` in this test.
- With `$ErrorActionPreference = 'Stop'` the first stderr line **throws** (`RemoteException`).

Fix: judge success by `$LASTEXITCODE`, never `$?`; if you must merge streams use
`cmd 2>&1 | ForEach-Object { "$_" }`, or run the program through `cmd /c "prog 2>&1"` so
cmd does the merge. PowerShell 7.2+ no longer wraps redirected stderr as errors, and 7.4
adds `$PSNativeCommandUseErrorActionPreference` **[docs; not tested]**.

## Quoting arguments for native programs

5.1 builds one command line string from your arguments and does not re-escape embedded
double quotes **[live]** (`python argv.py` printing `sys.argv`):

| You write | Program receives |
|---|---|
| `'{"a":1}'` | `{a:1}` (quotes lost) |
| `'{\"a\":1}'` | `{"a":1}` |
| `'say "hi"'` | `say hi` |
| `--% {"a":1}` | `{a:1}`: the stop-parsing token does **not** keep the quotes |
| `"a b"`, `'c d'` | `a b`, `c d` (spaces are fine) |
| `"$p"` where `$p = 'C:\Dir With Space\'` | `C:\Dir With Space"`: trailing `\` eats the closing quote |
| `""` | the argument disappears entirely (empty arg dropped) |
| `~/x.py` | literal `~/x.py`: `~` is not expanded for native programs |

Fixes: escape `"` as `\"`; strip or double a trailing backslash; use `$HOME`;
for complex payloads write a file or pipe via stdin. PowerShell 7.3+ changed argument
passing (`$PSNativeCommandArgumentPassing`; default `Windows` on Windows, which keeps
legacy behaviour for some executables) **[docs; not tested, details uncertain]**.

## Aliases that shadow real tools

Checked with `Get-Alias` **[live, 5.1]**: `curl`, `wget` -> Invoke-WebRequest; `rm`, `del`,
`rd`, `rmdir`, `erase`, `ri` -> Remove-Item; `sc` -> Set-Content; `ls`, `dir`, `gci` ->
Get-ChildItem; `cat`, `type`, `gc` -> Get-Content; `cp`, `copy` -> Copy-Item; `mv`, `move` ->
Move-Item; `kill` -> Stop-Process; `ps` -> Get-Process; `echo` -> Write-Output; `diff` ->
Compare-Object; `sort` -> Sort-Object; `tee` -> Tee-Object; `man` -> help; `sleep` ->
Start-Sleep; `where` -> Where-Object. `mkdir` is a *function*, not an alias.

| Symptom | Cause | Fix |
|---|---|---|
| `curl --version` -> "remote name could not be resolved: '--version'" **[live]** | `curl` is Invoke-WebRequest | `curl.exe` |
| `rm -rf d` -> "parameter cannot be found... 'rf'" **[live]** | Remove-Item has no `-rf` | `Remove-Item -Recurse -Force d` |
| `cat -n x` -> "parameter... 'n'" **[live]** | Get-Content has no `-n` | `Get-Content x \| ForEach-Object ...` |
| `sc query` hangs at a prompt **[live]** | Set-Content waits for `Value` | `sc.exe query` |
| `where python` prints nothing **[live]** | Where-Object on empty input | `where.exe python` or `Get-Command python` |
| `function ls { 'mine' }; ls` still lists files **[live]** | Alias beats function | Pick another name or `Remove-Item Alias:ls` |
| `curl`/`wget` in PowerShell 7 | **[?]** Reported removed in 6+; not verified here | Use `curl.exe` anyway |

Path trap: `Set-Location` changes `$PWD` but not the process directory:
`[Environment]::CurrentDirectory` stayed `C:\Users\...\Documents` while `$PWD` moved
**[live]**. Native commands still start in `$PWD` (`cmd /c cd` printed it) but .NET calls
with relative paths do not. Use `Join-Path $PWD 'x'`.

## Here-strings

`@'` must end its line; the closer `'@` must start at column 0. An indented closer is a
parse error: "White space is not allowed before the string terminator" **[live]**. When a
here-string is generated inside a larger script, build it with `[Environment]::NewLine`
or write it from bash instead of indenting.

## Bash habits that fail

| Typed | Result | Do |
|---|---|---|
| `export A=1` | `export` is not recognized **[live]** | `$env:A = '1'` |
| `A=1 cmd` | tries to run command `A=1` **[live]** | `$env:A='1'; cmd; Remove-Item Env:A` |
| `if [ -f x ]; then ...; fi` | "Missing '(' after 'if'" **[live]** | `if (Test-Path x) { ... }` |
| `` `date` `` | backtick is an escape; error **[live]** | `(Get-Date)` |
| `$(date +%s)` | `$()` is valid, but `date` is not GNU date **[?]** (on the test machine GNU date was on PATH via Git) | `Get-Date -UFormat %s` |
| `cmd > /dev/null` | cannot find `C:\dev\null` **[live]** | `$null` |
| `cmd 2>NUL` | FileStream "device that was not a file" error **[live]** | `2>$null` |
| `cat <<EOF`, `&>`, `<` | not supported **[docs]** | here-strings, `*>`, `Get-Content \|` |
| `$PATH`, `$USER`, `$TEMP` | unset variables **[docs]** | `$env:PATH`; `$HOME` and `$PWD` are real |
| `touch`, `grep`, `head`, `which` | only work if Git `usr\bin` is on PATH **[?]** | see `translation-table.md` |

## Misc

- `-ErrorAction SilentlyContinue` on a failing cmdlet still sets the tool exit status in some harnesses; wrap in `try { ... -ErrorAction Stop } catch {}`.
- Prompts (`Remove-Item` on directories, missing mandatory parameters, `sc`) hang non-interactive runs; use `-Confirm:$false`, `-Force`, and always supply values.
- Script execution policy blocks `.ps1` files by default on client Windows; `-ExecutionPolicy Bypass` for the one process.
