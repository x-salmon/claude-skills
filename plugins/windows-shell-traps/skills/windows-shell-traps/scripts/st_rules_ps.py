"""PowerShell 5.1 / 7 rules."""
import re

from st_core import Hit, rule

PS = ["powershell5", "pwsh"]
LIVE = "tested live in Windows PowerShell 5.1.19041"

ALIASES = {
    "curl": "Invoke-WebRequest", "wget": "Invoke-WebRequest", "rm": "Remove-Item",
    "sc": "Set-Content", "ls": "Get-ChildItem", "cat": "Get-Content", "cp": "Copy-Item",
    "mv": "Move-Item", "kill": "Stop-Process", "ps": "Get-Process", "echo": "Write-Output",
    "diff": "Compare-Object", "sort": "Sort-Object", "tee": "Tee-Object", "man": "help",
    "cd": "Set-Location", "pwd": "Get-Location", "type": "Get-Content", "sleep": "Start-Sleep",
    "where": "Where-Object", "copy": "Copy-Item", "del": "Remove-Item", "dir": "Get-ChildItem",
    "cls": "Clear-Host", "clear": "Clear-Host", "sl": "Set-Location", "gc": "Get-Content",
    "sp": "Set-ItemProperty", "select": "Select-Object", "group": "Group-Object",
    "measure": "Measure-Object", "move": "Move-Item", "ren": "Rename-Item", "rd": "Remove-Item",
    "rmdir": "Remove-Item", "erase": "Remove-Item", "gm": "Get-Member",
    "ac": "Add-Content", "iex": "Invoke-Expression", "irm": "Invoke-RestMethod",
    "iwr": "Invoke-WebRequest", "ft": "Format-Table", "fl": "Format-List", "gci": "Get-ChildItem",
    "gi": "Get-Item", "si": "Set-Item", "ni": "New-Item", "ri": "Remove-Item", "h": "Get-History",
    "history": "Get-History", "write": "Write-Output", "set": "Set-Variable",
    "start": "Start-Process", "saps": "Start-Process", "gp": "Get-ItemProperty",
    "compare": "Compare-Object",
}
PS_WORDS = set(ALIASES) | {
    "if", "else", "elseif", "foreach", "for", "while", "do", "switch", "function", "param",
    "try", "catch", "finally", "return", "exit", "break", "continue", "throw", "filter", "mkdir",
    "more", "oh", "pushd", "popd", "begin", "process", "end", "class", "using", "trap",
    "%", "?", "&", ".",
}
BASH_ONLY = {
    "grep": "Select-String", "sed": "(Get-Content f) -replace 'a','b'", "awk": "ForEach-Object",
    "which": "Get-Command", "touch": "New-Item -ItemType File",
    "chmod": "icacls (usually not needed)", "head": "Select-Object -First N",
    "tail": "Get-Content -Tail N", "wc": "Measure-Object", "xargs": "ForEach-Object",
    "sudo": "an elevated shell (Start-Process -Verb RunAs)", "source": ". .\\script.ps1",
    "unset": "Remove-Item Env:NAME", "ln": "New-Item -ItemType SymbolicLink",
    "uname": "$PSVersionTable / [Environment]::OSVersion", "basename": "Split-Path -Leaf",
    "dirname": "Split-Path -Parent", "realpath": "Resolve-Path",
}
ENV_VARS = ("PATH USER USERNAME TEMP TMP TMPDIR APPDATA LOCALAPPDATA USERPROFILE COMPUTERNAME "
            "HOSTNAME SHELL PATHEXT SYSTEMROOT PROGRAMFILES").split()
ENC_CMDLETS = {"out-file", "set-content", "add-content", "ac"}


def is_native(head: str) -> bool:
    """True when `head` (already normalised) is probably an external program."""
    h = head.lower()
    if not h or h[0] in "$([{@\"'" or "-" in h or h in PS_WORDS:
        return False
    return True


def seg_native(seg) -> bool:
    h = seg.head_tok
    return bool(h) and (h.text.lower().endswith(".exe") or is_native(seg.head))


@rule("PS-AND-01", ["powershell5"], "high",
      "&& and || are parse errors in Windows PowerShell 5.1",
      "Pipeline chain operators arrived in PowerShell 7. In 5.1 the whole script fails to "
      "parse (\"The token '&&' is not a valid statement separator\"), so nothing runs.",
      LIVE + ": `Write-Output a && Write-Output b` -> ParserError, exit 1")
def ps_chain(ctx):
    for no, raw, m in ctx.code_lines():
        mt = re.search(r"&&|\|\|", m)
        if not mt:
            continue
        left, right = raw[:mt.start()].strip(), raw[mt.end():].strip()
        first = (left.split() or [""])[0]
        native = is_native(first)
        if mt.group(0) == "&&":
            cond = "$LASTEXITCODE -eq 0" if native else "$?"
        else:
            cond = "$LASTEXITCODE -ne 0" if native else "-not $?"
        yield Hit(no, raw, "%s; if (%s) { %s }" % (left, cond, right))


@rule("PS-TERNARY-01", ["powershell5"], "high",
      "Ternary operator ?: does not exist in Windows PowerShell 5.1",
      "`$x = $c ? 1 : 2` is a parse error before PowerShell 7.",
      LIVE + ": `$x = $true ? 1 : 2` -> Unexpected token '?'")
def ps_ternary(ctx):
    for no, raw, m in ctx.code_lines():
        if re.search(r"\S\s+\?\s+[^{}\s|][^:|{}]*\s:\s+\S", m) and not re.search(r"\|\s*\?\s*\{", m):
            yield Hit(no, raw, "$x = if ($cond) { 1 } else { 2 }")


@rule("PS-COALESCE-01", ["powershell5"], "high",
      "?? and ??= (null-coalescing) are not available in 5.1",
      "Null-coalescing needs PowerShell 7. In 5.1 it is a parse error.",
      LIVE + ": `$a ?? \"d\"` -> Unexpected token '??'")
def ps_coalesce(ctx):
    for no, raw, m in ctx.code_lines():
        if "??" in m:
            yield Hit(no, raw, "$x = if ($null -ne $a) { $a } else { 'default' }")


@rule("PS-NULLCOND-01", ["powershell5"], "high",
      "?. and ?[] (null-conditional) are silently wrong in 5.1",
      "In 5.1 `$a?.Length` is parsed as the variable `$a?` plus `.Length`, so it does not "
      "fail; it quietly returns nothing/0.",
      LIVE + ": `$a=\"x\"; $a?.Length` printed 0")
def ps_nullcond(ctx):
    for no, raw, m in ctx.code_lines():
        if re.search(r"(?:\$\w+|\))\?(?:\.|\[)", m):
            yield Hit(no, raw, "if ($null -ne $a) { $a.Length }")


@rule("PS-STDERR-01", ["powershell5"], "high",
      "2>&1 on a native command wraps stderr in ErrorRecords and sets $? to false",
      "In 5.1 every stderr line of a native exe becomes an ErrorRecord (NativeCommandError "
      "noise in red), $? turns false even when the exit code is 0, and with "
      "$ErrorActionPreference='Stop' it throws. Judge success by $LASTEXITCODE.",
      LIVE + ": cmd /c with stderr output piped via 2>&1 gave ErrorRecord objects, $? False, "
      "LASTEXITCODE 0; under EAP Stop it was caught as an exception")
def ps_stderr(ctx):
    for seg in ctx.segs:
        if not seg_native(seg):
            continue
        if any(re.match(r"^[2*]>&1$", t.text) for t, _ in seg.redirs):
            base = re.sub(r"\s*[2*]>&1", "", seg.raw)
            yield Hit(seg.line, seg.raw,
                      base + ' 2>&1 | ForEach-Object { "$_" }; if ($LASTEXITCODE -ne 0) { ... }',
                      "Test $LASTEXITCODE, never $?; or let stderr through and drop 2>&1.")


@rule("PS-ENC-01", ["powershell5"], "high",
      "> and >> write UTF-16LE (with BOM) in Windows PowerShell 5.1",
      "Redirection to a file uses Out-File's default encoding, UTF-16LE with a BOM. Bash, git, "
      "Python, JSON parsers and most tools then see NUL bytes.",
      LIVE + ": `\"h\\u00e9llo\" > a.txt` -> bytes FF FE 68 00 E9 00")
def ps_redirect_enc(ctx):
    for seg in ctx.segs:
        for tok, tgt in seg.redirs:
            if tgt is None or not re.match(r"^(?:1|\*)?>>?$", tok.text):
                continue
            if tgt.text.lower() in ("$null", "nul", "/dev/null"):
                continue
            left = seg.raw[: tok.start - seg.start].strip()
            app = " -Append" if tok.text.endswith(">>") else ""
            yield Hit(seg.line, seg.raw,
                      "%s | Out-File -Encoding utf8%s %s" % (left, app, tgt.raw),
                      "-Encoding utf8 writes a BOM in 5.1; for BOM-less use "
                      "[IO.File]::WriteAllText($p, $s, (New-Object Text.UTF8Encoding($false))).")


@rule("PS-ENC-02", ["powershell5"], "medium",
      "Out-File/Set-Content/Add-Content without -Encoding use a lossy default",
      "In 5.1 Out-File writes UTF-16LE with BOM; Set-Content/Add-Content write the ANSI code "
      "page (non-Latin characters become '?'). Always pass -Encoding.",
      LIVE + ": Out-File -> FF FE...; Set-Content of 'h\\u00e9llo' -> 68 E9 6C 6C 6F (ANSI); "
      "-Encoding utf8 -> EF BB BF (BOM)")
def ps_cmdlet_enc(ctx):
    for seg in ctx.segs:
        if seg.head in ENC_CMDLETS and not re.search(r"(?i)\s-enc", " " + seg.raw):
            yield Hit(seg.line, seg.raw, seg.raw + " -Encoding utf8",
                      "utf8 adds a BOM in 5.1 (breaks JSON/shebang/.env readers); "
                      "use WriteAllText with UTF8Encoding($false) for BOM-less.")


@rule("PS-ENC-03", ["powershell5"], "low",
      "-Encoding utf8 writes a UTF-8 BOM in Windows PowerShell 5.1",
      "The BOM (EF BB BF) breaks JSON parsers, shebang lines, .env files and some git tools.",
      LIVE + ": Set-Content -Encoding utf8 -> EF BB BF", strict=True)
def ps_bom(ctx):
    for seg in ctx.segs:
        if re.search(r"(?i)-enc\w*\s+utf-?8\b", seg.raw):
            yield Hit(seg.line, seg.raw, "[IO.File]::WriteAllText($path, $text, "
                      "(New-Object Text.UTF8Encoding($false)))")


@rule("PS-ENC-04", ["powershell5"], "high",
      "Encoding or switch value that only exists in PowerShell 7",
      "utf8NoBOM, utf8BOM and -AsByteStream are PowerShell 6+ only; 5.1 fails to bind them.",
      LIVE + ": `-Encoding utf8NoBOM` -> Cannot bind parameter 'Encoding'")
def ps_enc_invalid(ctx):
    for seg in ctx.segs:
        if re.search(r"(?i)-enc\w*\s+utf8(nobom|bom)\b|-asbytestream\b", seg.raw):
            yield Hit(seg.line, seg.raw, re.sub(r"(?i)utf8(nobom|bom)", "utf8", seg.raw))


@rule("PS-JSON-01", ["powershell5"], "high",
      "ConvertFrom-Json -AsHashtable does not exist in 5.1",
      "-AsHashtable arrived in PowerShell 6. In 5.1 you get a PSCustomObject only.",
      LIVE + ": -> A parameter cannot be found that matches parameter name 'AsHashtable'")
def ps_ashashtable(ctx):
    for seg in ctx.segs:
        if re.search(r"(?i)-AsHashtable\b", seg.raw):
            yield Hit(seg.line, seg.raw, re.sub(r"(?i)\s*-AsHashtable\b", "", seg.raw),
                      "Walk the PSCustomObject (.psobject.Properties) or use "
                      "System.Web.Script.Serialization.JavaScriptSerializer.")


@rule("PS-JSON-02", PS, "medium",
      "ConvertTo-Json truncates nested data at -Depth 2",
      "Without -Depth, objects below the second level are replaced by their type name "
      "(\"System.Collections.Hashtable\"). No error is raised.",
      LIVE + ": 4-level hashtable -> {\"a\":{\"b\":{\"c\":\"System.Collections.Hashtable\"}}}")
def ps_json_depth(ctx):
    for seg in ctx.segs:
        if seg.head == "convertto-json" and not re.search(r"(?i)\s-depth", " " + seg.raw):
            yield Hit(seg.line, seg.raw, seg.raw + " -Depth 10")


@rule("PS-ALIAS-01", ["powershell5"], "high",
      "curl and wget are aliases of Invoke-WebRequest in 5.1",
      "`curl -s -X POST ...` binds curl flags as PowerShell parameters or treats them as URLs; "
      "Invoke-WebRequest also returns an object, not the body. Call curl.exe explicitly.",
      LIVE + ": `curl --version` -> Invoke-WebRequest 'remote name could not be resolved'")
def ps_curl(ctx):
    for seg in ctx.segs:
        h = seg.head_tok
        if h and h.text.lower() in ("curl", "wget"):
            yield Hit(seg.line, seg.raw, seg.raw.replace(h.raw, "curl.exe", 1))


def _alias_fix(seg) -> str:
    texts = seg.arg_texts()
    rest = " ".join(x for x in texts if not re.match(r"^-[A-Za-z]+$", x))
    if seg.head in ("rm", "del", "rmdir", "rd"):
        return ("Remove-Item -Recurse -Force " + rest).strip()
    if seg.head in ("cp", "copy"):
        return ("Copy-Item -Recurse " + rest).strip()
    if seg.head in ("ls", "dir"):
        return ("Get-ChildItem -Force " + rest).strip()
    if seg.head == "kill":
        return ("Stop-Process -Force -Id " + rest.lstrip("-")).strip()
    if seg.head == "ps":
        return "Get-Process | Format-Table"
    if seg.head == "cat":
        return ("Get-Content " + rest + " | ForEach-Object { $i++; '{0,6}  {1}' -f $i, $_ }").strip()
    return ""


_ALIAS_FLAGS = {
    "rm": r"^-(?:[rR]f?|f[rR]?|[rR][a-z]+)$", "del": r"^-[rRf]+$", "rmdir": r"^-[rRf]+$",
    "cp": r"^-[rR]f?$", "copy": r"^-[rR]f?$",
    "ls": r"^-[a-zA-Z]*[laLRh1][a-zA-Z]*$", "dir": r"^-[laLRh1]+$",
    "cat": r"^-[nAbsE]$", "kill": r"^-\d+$", "ps": r"^(?:aux|-ef|-aux)$",
}


@rule("PS-ALIAS-02", PS, "high",
      "Bash-style flags on PowerShell aliases (rm -rf, cp -r, ls -la, cat -n, kill -9)",
      "rm, cp, ls, cat, kill, ps are aliases of cmdlets whose parameters are -Recurse, "
      "-Force, ... ; `-rf` and `-la` are not parameters.",
      LIVE + ": `rm -rf tdir` -> parameter 'rf' not found; `cat -n x` -> parameter 'n' not found "
      "(ls/cp/kill/ps forms are documented, not run)")
def ps_alias_flags(ctx):
    for seg in ctx.segs:
        pat = _ALIAS_FLAGS.get(seg.head)
        h = seg.head_tok
        if pat and h and h.text.lower() == seg.head and any(
                re.match(pat, t) for t in seg.arg_texts()):
            yield Hit(seg.line, seg.raw, _alias_fix(seg) or "Use the full cmdlet and its parameters.")


@rule("PS-ALIAS-03", PS, "high",
      "sc and where are PowerShell aliases, not the Windows tools",
      "`sc query` runs Set-Content (and prompts for a value, so it hangs); `where python` is "
      "Where-Object and prints nothing. Use sc.exe / where.exe.",
      LIVE + ": `sc query` hung at the Set-Content value prompt; `where python` printed nothing")
def ps_sc_where(ctx):
    verbs = {"query", "queryex", "qc", "start", "stop", "config", "create", "delete",
             "failure", "description"}
    for seg in ctx.segs:
        a = seg.arg_texts()
        h = seg.head_tok
        if not h:
            continue
        if h.text.lower() == "sc" and a and a[0].lower() in verbs:
            yield Hit(seg.line, seg.raw, seg.raw.replace(h.raw, "sc.exe", 1))
        elif (h.text.lower() == "where" and seg.sep != "|" and a
              and not a[0].startswith(("-", "{", "$"))):
            yield Hit(seg.line, seg.raw, seg.raw.replace(h.raw, "where.exe", 1))


@rule("PS-ALIAS-04", PS, "medium",
      "A function named like an alias is never called",
      "Command precedence is alias > function > cmdlet > external. `function ls {...}` is "
      "shadowed by the built-in alias.",
      LIVE + ": after `function ls { 'my ls' }`, `ls` still listed the directory")
def ps_shadow(ctx):
    for no, raw, m in ctx.code_lines():
        mt = re.match(r"\s*function\s+([\w-]+)", m, re.I)
        if mt and mt.group(1).lower() in ALIASES:
            name = mt.group(1)
            yield Hit(no, raw, raw.replace(name, name + "-Custom", 1),
                      "Rename it, or `Remove-Item Alias:%s` first." % name)


@rule("PS-HERE-01", PS, "high",
      "Here-string terminator must be at column 0",
      "The closing '@ or \"@ must be the first characters on its line; any indentation is a "
      "parse error (\"White space is not allowed before the string terminator\"). Also nothing "
      "may follow the opening @' on its line.",
      LIVE + ": indented '@ -> ParserError")
def ps_here(ctx):
    for no, msg in ctx.here_issues:
        yield Hit(no, ctx.lines[no - 1], "", msg)


@rule("PS-BASH-01", PS, "high", "export is not a PowerShell command",
      "Bash `export NAME=value` fails with 'export is not recognized'.",
      LIVE + ": `export FOO=bar` -> CommandNotFoundException")
def ps_export(ctx):
    for seg in ctx.segs:
        if seg.head == "export":
            parts = []
            for t in seg.args:
                k, _, v = t.text.partition("=")
                parts.append("$env:%s = '%s'" % (k, v.replace("'", "''")))
            yield Hit(seg.line, seg.raw, "; ".join(parts))


@rule("PS-BASH-02", PS, "high", "NAME=value command prefix is bash-only",
      "`FOO=bar cmd` does not set a per-command variable in PowerShell; it tries to run a "
      "command called FOO=bar. Set $env:FOO and remove it afterwards.",
      LIVE + ": `FOO=bar python -c ...` -> 'FOO=bar' is not recognized")
def ps_envprefix(ctx):
    for seg in ctx.segs:
        h = seg.head_tok
        if h and re.match(r"^[A-Za-z_]\w*=", h.text) and len(seg.words) > 1:
            k, _, v = h.text.partition("=")
            rest = seg.raw[seg.words[1].start - seg.start:]
            yield Hit(seg.line, seg.raw,
                      "$env:%s = '%s'; %s; Remove-Item Env:%s" % (k, v, rest, k))


@rule("PS-BASH-03", PS, "high", "Bash if [ ... ]; then ... fi is not PowerShell",
      "PowerShell needs `if (condition) { ... }`; `[ -f x ]`, then, fi, done and esac are errors.",
      LIVE + ": `if [ -f x ]; then echo hi; fi` -> Missing '(' after 'if'")
def ps_if(ctx):
    for no, raw, m in ctx.code_lines():
        if (re.match(r"\s*(?:if|elif|while|until)\s+\[", m) or re.search(r";\s*then\b", m)
                or re.match(r"\s*(?:fi|done|esac)\s*$", m)):
            yield Hit(no, raw, "if (Test-Path x) { ... } else { ... }")


@rule("PS-BASH-04", PS, "high", "Backtick or $(date +%s) command substitution from bash",
      "In PowerShell the backtick is the escape character, so `cmd` does not run cmd. "
      "$(...) works but runs PowerShell, so `$(date +%s)`, `$(basename x)` etc. fail.",
      LIVE + ": a backtick-quoted date produced a command-not-found for 'date<newline>'")
def ps_subst(ctx):
    for no, raw, m in ctx.code_lines():
        if re.search(r"`[A-Za-z][\w .-]{2,}`", m) or re.search(
                r"\$\((?:date\s+\+|(?:uname|basename|dirname|readlink|realpath|nproc|seq)\b)", raw):
            yield Hit(no, raw, "$d = (Get-Date -UFormat %s)  # or (command args) / $(command args)")


@rule("PS-BASH-05", PS, "high", "Bash redirection forms &>, <, << are not supported",
      "`&> file`, heredocs `<<EOF` and `<` input redirection do not exist in PowerShell. "
      "Use `*> file`, here-strings @' '@ and Get-Content | command.",
      "documented (about_Redirection; '<' is reserved); not run live")
def ps_redir(ctx):
    for seg in ctx.segs:
        for tok, _ in seg.redirs:
            if tok.text.startswith("<") or tok.text == "&>":
                yield Hit(seg.line, seg.raw, "Get-Content in.txt | command   # or  command *> out.txt")


@rule("PS-BASH-06", PS, "medium", "Bash-only utility used in PowerShell",
      "grep, sed, awk, head, tail, touch, which, ... exist only if Git's usr\\bin is on PATH, "
      "and then behave as MSYS programs (path and encoding differences).",
      "behaviour depends on PATH; on the test machine `date` resolved to GNU date from Git")
def ps_bash_cmds(ctx):
    for seg in ctx.segs:
        h = seg.head_tok
        if seg.head in BASH_ONLY and h.text.lower() == seg.head:
            yield Hit(seg.line, seg.raw, "Use " + BASH_ONLY[seg.head])


@rule("PS-BASH-07", PS, "medium",
      "$PATH / $USER / $TEMP are not environment variables in PowerShell",
      "Environment variables live in the env: drive. `$PATH` is an empty, unset variable; "
      "write $env:PATH. ($HOME and $PWD are real automatic variables.)",
      "documented (about_Environment_Variables)")
def ps_envvars(ctx):
    rx = re.compile(r"\$(?!env:)(%s)\b" % "|".join(ENV_VARS), re.I)
    for no, raw, _ in ctx.code_lines():
        mt = rx.search(re.sub(r"'[^']*'", "", raw))
        if mt:
            yield Hit(no, raw, raw.replace(mt.group(0), "$env:" + mt.group(1), 1))


@rule("PS-QUOTE-01", ["powershell5"], "high",
      "Double quotes inside arguments to native programs are stripped (JSON, SQL)",
      "5.1 passes the string to the program without re-escaping embedded \" so "
      "'{\"a\":1}' arrives as {a:1}. Escape each \" as \\\" (and note that --% does not "
      "help). PowerShell 7.3+ changed this (see references; not tested here).",
      LIVE + ": python argv.py '{\"a\":1}' -> ['{a:1}']; '{\\\"a\\\":1}' -> ['{\"a\":1}']")
def ps_native_quotes(ctx):
    for seg in ctx.segs:
        if not seg_native(seg):
            continue
        for t in seg.args:
            if t.quoted and '"' in t.text and '\\"' not in t.raw:
                new = "'" + t.text.replace('"', '\\"').replace("'", "''") + "'"
                yield Hit(seg.line, seg.raw, seg.raw.replace(t.raw, new))
                break


_CMD_BUILTINS = {"cd", "chdir", "dir", "echo", "set", "if", "for", "type", "copy", "move", "del",
                 "md", "mkdir", "rd", "rmdir", "call", "start", "pushd", "popd", "ren", "rename"}


@rule("PS-QUOTE-02", ["powershell5", "pwsh", "cmd"], "high",
      "A trailing backslash before the closing quote swallows the quote",
      "Native programs parse \\\" as a literal quote, so \"C:\\My Dir\\\" loses its closing "
      "quote and merges with the next argument. Double the backslash or drop it.",
      LIVE + ": python argv.py \"$p\" with $p ending in \\ -> one argument ending in a quote")
def ps_trailing_backslash(ctx):
    for seg in ctx.segs:
        if ctx.shell == "cmd":
            if seg.head in _CMD_BUILTINS:
                continue
        elif not seg_native(seg):
            continue
        for t in seg.args:
            if t.raw.startswith('"') and re.search(r"[^\\]\\$", t.text) and (
                    ":" in t.text or "\\" in t.text[:-1]):
                yield Hit(seg.line, seg.raw, seg.raw.replace(t.raw, '"' + t.text + '\\"'))
                break


@rule("PS-QUOTE-03", PS, "medium",
      "--% does not preserve double quotes",
      "The stop-parsing token still goes through Windows argument splitting, so \" are "
      "consumed; it also expands %VAR% and not $vars.",
      LIVE + ": python argv.py --% {\"a\":1} -> ['{a:1}']")
def ps_stop_parsing(ctx):
    for seg in ctx.segs:
        if any(w.text == "--%" for w in seg.words) and '"' in seg.raw.split("--%", 1)[1]:
            yield Hit(seg.line, seg.raw, "", "Use \\\" escapes or pass the data via a file/stdin.")


@rule("PS-TILDE-01", PS, "medium", "~ is not expanded for native programs",
      "PowerShell expands ~ only for its own cmdlets; a native exe receives a literal '~/x'.",
      LIVE + ": python argv.py ~/x.py -> ['~/x.py']")
def ps_tilde(ctx):
    for seg in ctx.segs:
        if not seg_native(seg):
            continue
        for t in seg.args:
            if not t.quoted and re.match(r"^~(?:[\\/]|$)", t.text):
                yield Hit(seg.line, seg.raw, seg.raw.replace(t.raw, '"$HOME' + t.text[1:] + '"'))
                break


@rule("PS-CWD-01", PS, "low",
      "Relative path in a .NET call uses the process directory, not $PWD",
      "Set-Location moves PowerShell's location, not [Environment]::CurrentDirectory, so "
      "[IO.File]::ReadAllText('x.txt') resolves somewhere else. Use (Join-Path $PWD 'x.txt').",
      LIVE + ": after Set-Location, $PWD and [Environment]::CurrentDirectory differed",
      strict=True)
def ps_cwd(ctx):
    rx = re.compile(r"\[(?:System\.)?IO\.(?:File|Directory|Path)\]::\w+\(\s*['\"](?![A-Za-z]:|\\\\|\$)[^'\"]+")
    for no, raw, _ in ctx.code_lines():
        if rx.search(raw):
            yield Hit(no, raw, "")


@rule("NULL-02", PS, "high", "/dev/null and 2>NUL are errors in PowerShell",
      "`> /dev/null` tries to open C:\\dev\\null; `2>NUL` makes PowerShell 5.1 open the NUL "
      "device through a FileStream and fail. Redirect to $null.",
      LIVE + ": '> /dev/null' -> could not find part of path C:\\dev\\null; '2>NUL' -> Out-File "
      "FileStream error. (NUL under PowerShell 7 not tested)")
def ps_devnull(ctx):
    for seg in ctx.segs:
        for _tok, tgt in seg.redirs:
            if not tgt:
                continue
            t = tgt.text.lower()
            if t == "/dev/null" or (t == "nul" and ctx.shell == "powershell5"):
                yield Hit(seg.line, seg.raw, seg.raw.replace(tgt.raw, "$null"))
