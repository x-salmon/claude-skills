# Bash -> PowerShell 5.1 translation table

Use when you have a bash idiom and must run it in Windows PowerShell 5.1 (works in 7 too
unless noted). **[live]** = the PowerShell form was run on 5.1.19041; **[docs]** = standard
cmdlet behaviour, not run here; **[7]** = needs PowerShell 7.

## Variables and environment

| bash | PowerShell 5.1 |
|---|---|
| `X=1` | `$X = 1` |
| `export X=1` | `$env:X = '1'` **[live: bash form fails]** |
| `X=1 cmd args` | `$env:X='1'; cmd args; Remove-Item Env:X` |
| `echo $X`, `${X}` | `$X`, `${X}`; environment: `$env:X` |
| `$HOME`, `$PWD` | `$HOME`, `$PWD` (identical names, real variables) |
| `$PATH`, `$USER`, `$TMPDIR` | `$env:PATH`, `$env:USERNAME`, `$env:TEMP` |
| `unset X` | `Remove-Item Env:X` or `Remove-Variable X` |
| `$?` / `$(( ))` | `$?` (unreliable for native exes) / use `$LASTEXITCODE`; `$(1+2)` |
| `$(cmd)`, `` `cmd` `` | `$(cmd)` or `(cmd)` where cmd is PowerShell; backticks are escapes **[live]** |

## Control flow

| bash | PowerShell 5.1 |
|---|---|
| `a && b` | `a; if ($LASTEXITCODE -eq 0) { b }` (native) / `if ($?)` (cmdlet) **[live: && is a parse error]** |
| `a \|\| b` | `a; if ($LASTEXITCODE -ne 0) { b }` |
| `a; b` | `a; b` |
| `if [ -f f ]; then x; fi` | `if (Test-Path -PathType Leaf f) { x }` **[live: bash form fails]** |
| `[ -d d ]` | `Test-Path -PathType Container d` |
| `[ -z "$x" ]` | `[string]::IsNullOrEmpty($x)` |
| `[ "$a" = "$b" ]` | `$a -eq $b` (case-insensitive; `-ceq` for case-sensitive) |
| `for f in *.txt; do ...; done` | `foreach ($f in Get-ChildItem *.txt) { ... }` |
| `while read l; do ...; done < f` | `Get-Content f \| ForEach-Object { $_ }` |
| `set -e` | `$ErrorActionPreference = 'Stop'` (does not cover native exit codes) |
| `cmd \|\| true` | `cmd; $global:LASTEXITCODE = 0` |
| `x ? a : b` | `if (x) { a } else { b }` **[live: ternary fails]** |
| `${x:-default}` | `if ($x) { $x } else { 'default' }` |

## Files and text

| bash | PowerShell 5.1 |
|---|---|
| `ls`, `ls -la` | `Get-ChildItem`, `Get-ChildItem -Force` **[live: `ls -la` form not run; `rm -rf` form fails]** |
| `rm -rf d` | `Remove-Item -Recurse -Force d` |
| `rm -f f` | `Remove-Item -Force -ErrorAction SilentlyContinue f` |
| `cp -r a b` | `Copy-Item -Recurse a b` |
| `mv a b` | `Move-Item a b` |
| `mkdir -p a/b` | `New-Item -ItemType Directory -Force a\b` (`mkdir -p a/b` appears to work because `-p` binds `-Path` **[?]**) |
| `touch f` | `New-Item f -ItemType File -Force` (truncates an existing file; to only update the time: `(Get-Item f).LastWriteTime = Get-Date`) |
| `cat f` | `Get-Content f` (add `-Encoding UTF8` for BOM-less UTF-8 **[live]**) ; whole text: `Get-Content f -Raw` |
| `head -n 5 f`, `tail -n 5 f` | `Get-Content f -TotalCount 5`, `Get-Content f -Tail 5` |
| `wc -l f` | `(Get-Content f \| Measure-Object -Line).Lines` |
| `grep -rn foo .` | `Get-ChildItem -Recurse -File \| Select-String foo` |
| `grep -v` / `grep -i` | `Select-String -NotMatch` / default is case-insensitive (`-CaseSensitive` to restrict) |
| `sed -i 's/a/b/g' f` | `(Get-Content f -Raw) -replace 'a','b' \| Set-Content -NoNewline -Encoding UTF8 f` (BOM in 5.1) |
| `echo hi > f` | `'hi' \| Set-Content -Encoding utf8 f` ( `>` writes UTF-16LE **[live]**) |
| `echo hi >> f` | `Add-Content -Encoding utf8 f 'hi'` |
| `cmd > /dev/null 2>&1` | `cmd *> $null` (or `> $null 2>&1`) **[live: /dev/null fails]** |
| `cmd 2>&1 \| tee f` | `cmd 2>&1 \| Tee-Object f` (stderr wrapping caveats apply) |
| `find . -name '*.py'` | `Get-ChildItem -Recurse -Filter *.py` |
| `which python` | `Get-Command python` (`where` is Where-Object **[live]**) |
| `chmod +x f` | not needed; use the file extension |
| `ln -s a b` | `New-Item -ItemType SymbolicLink -Path b -Target a` (needs privilege) |
| `realpath f`, `basename`, `dirname` | `Resolve-Path`, `Split-Path -Leaf`, `Split-Path -Parent` |
| `~` | `$HOME` (`~` is not expanded for native exes **[live]**) |
| `/tmp/x` | `Join-Path $env:TEMP x` |
| `source f` | `. .\f.ps1` |

## Processes and network

| bash | PowerShell 5.1 |
|---|---|
| `curl -s url` | `curl.exe -s url` **[live: bare `curl` is Invoke-WebRequest]** or `(Invoke-WebRequest -UseBasicParsing url).Content` |
| `wget url -O f` | `Invoke-WebRequest -UseBasicParsing url -OutFile f` |
| `kill -9 PID` | `Stop-Process -Id PID -Force` |
| `ps aux \| grep x` | `Get-Process x*` |
| `sleep 2` | `Start-Sleep 2` |
| `date +%s` | `[DateTimeOffset]::UtcNow.ToUnixTimeSeconds()` |
| `sudo cmd` | `Start-Process powershell -Verb RunAs` (no inline sudo; Windows 11 24H2 has `sudo.exe` **[?]**) |
| `cmd &` | `Start-Process cmd -WindowStyle Hidden` or `Start-Job { ... }` |
| `nohup cmd &` | `Start-Process -WindowStyle Hidden` |
| `$(cat f)` | `(Get-Content f -Raw)` |
| `xargs` | `ForEach-Object` |
| `jq '.a' f` | `(Get-Content f -Raw \| ConvertFrom-Json).a` (use `-Depth` on the way back **[live]**) |

## Heredocs and quoting

```powershell
# bash: cat > f <<'EOF' ... EOF     (here-string; closer MUST be at column 0 [live])
@'
literal $text
'@ | Set-Content -Encoding utf8 f
# interpolating variant uses @" ... "@
```

| bash | PowerShell 5.1 |
|---|---|
| `'single'` is literal | `'single'` is literal too (`''` for a quote) **[live]** |
| `"$x"` interpolates | `"$x"` interpolates; sub-expressions need `$($x.Prop)` |
| `\"` in double quotes | `` `" `` or `""` |
| `\n` in `$'..'` | `` `n `` in double quotes |
| Passing JSON to a program | `'{\"a\":1}'` (escape each `"`) **[live]** |
| `--` end of options | `--` is passed through to native programs; `--%` stops parsing but still loses `"` **[live]** |
