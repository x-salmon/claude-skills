"""cmd.exe and batch-file rules."""
import re

from st_core import Hit, rule

LIVE = "tested live with cmd.exe on Windows 10"
CMD_KNOWN = {
    "echo", "cd", "chdir", "dir", "set", "call", "start", "if", "for", "type", "copy", "move",
    "del", "md", "mkdir", "rd", "rmdir", "pause", "exit", "cls", "where", "python", "py", "node",
    "npm", "npx", "git", "pushd", "popd", "setlocal", "endlocal", "goto", "ren", "rename",
    "findstr", "find", "more", "title", "color", "timeout", "xcopy", "robocopy", "taskkill",
    "tasklist", "powershell", "pwsh", "cmd", "rem", "ver", "vol", "path", "prompt",
}
BASH_TOOLS = {
    "rm": "del /q file  |  rmdir /s /q dir", "ls": "dir", "cat": "type", "grep": "findstr",
    "touch": "type nul > file", "which": "where", "export": "set NAME=value", "cp": "copy / xcopy",
    "mv": "move", "pwd": "cd", "clear": "cls", "head": "more / powershell Select-Object",
}


@rule("CMD-AMP-01", ["cmd"], "high",
      "An unquoted & in a path splits the command",
      "In cmd.exe & separates commands, so `cd C:\\Spool & Steel\\app` runs `cd C:\\Spool` and "
      "then tries to run `Steel\\app`. Quote the whole path (and escape & as ^& outside quotes).",
      LIVE + ": `cmd /c \"cd /d C:\\...\\Spool & Steel\"` -> path not found / 'Steel' is not recognized")
def cmd_amp(ctx):
    segs = ctx.segs
    for i, seg in enumerate(segs):
        if seg.sep != "&" or i == 0 or segs[i - 1].line != seg.line:
            continue
        head = seg.head_tok.text if seg.head_tok else ""
        prev = segs[i - 1].raw
        if head.lower() in CMD_KNOWN or not re.search(r"[A-Za-z]:\\[^\"]*\S\s*$", prev):
            continue
        fixed = re.sub(r"([A-Za-z]:\\[^&\"|]*?\S) & ([^\s&|\"]+)", r'"\1 & \2"', seg.raw if False else
                       ctx.lines[seg.line - 1], count=1)
        yield Hit(seg.line, ctx.lines[seg.line - 1], fixed,
                  "Everything after & ran as a separate command (%r)." % head)


@rule("CMD-CARET-01", ["cmd"], "medium",
      "An unquoted ^ is cmd's escape character and disappears",
      "`git show HEAD^` becomes `git show HEAD` (and a ^ at the end of a line continues the "
      "command). Quote it (\"HEAD^\"), double it (HEAD^^) or use HEAD~1.",
      LIVE + ": `echo HEAD^` printed HEAD; `echo a^^b` printed a^b")
def cmd_caret(ctx):
    for seg in ctx.segs:
        if seg.head in ("echo", "rem"):
            continue
        for t in seg.args:
            if not t.quoted and re.search(r"\w\^(?!\^)", t.raw):
                yield Hit(seg.line, seg.raw, seg.raw.replace(t.raw, '"' + t.text + '"'))
                break


@rule("CMD-PCT-01", ["cmd"], "high",
      "FOR loop variables need %% in batch files and % on the command line",
      "`for %i in (...)` in a .cmd/.bat file fails with \"i was unexpected at this time\"; "
      "`for %%i` typed at the prompt fails the other way.",
      LIVE + ": batch `for %i in (1 2)` -> 'i was unexpected at this time.'; `%%i` worked")
def cmd_for_var(ctx):
    for no, raw, m in ctx.code_lines():
        if ctx.is_file and re.search(r"(?i)\bfor\s+(?:/\w\s+)*%[A-Za-z](?!%)\s+in\b", m):
            yield Hit(no, raw, re.sub(r"%([A-Za-z])\b", r"%%\1", raw))
        elif not ctx.is_file and re.search(r"(?i)\bfor\s+(?:/\w\s+)*%%[A-Za-z]\s+in\b", m):
            yield Hit(no, raw, raw.replace("%%", "%"),
                      "On the command line use a single %.")


@rule("CMD-PCT-02", ["cmd"], "medium",
      "A literal % in a batch file must be written %%",
      "Batch files treat % specially (%1, %VAR%, %~dp0). `echo 100%` loses the percent sign; "
      "write 100%%.",
      LIVE + ": batch `echo 100%%` printed 100%")
def cmd_literal_pct(ctx):
    if not ctx.is_file:
        return
    for no, raw, m in ctx.code_lines():
        s = re.sub(r"%%|%~[\w$:]+|%\d|%\*|%[A-Za-z_][\w ]*(?::[^%]*)?%", "", m)
        if "%" in s and re.match(r"\s*(?:@?echo|set|rem)\b", m, re.I):
            yield Hit(no, raw, raw.replace("%", "%%"))


@rule("CMD-SET-01", ["cmd"], "medium",
      "`set X=1 && cmd` stores a trailing space and expands %X% too early",
      "Everything up to && belongs to the value, including the space, and %X% on the same "
      "line is expanded before set runs. Use set \"X=1\" and call/delayed expansion.",
      "documented (cmd set /?); trailing-space and early expansion not reproduced exactly: "
      "%X% stayed unexpanded in a one-shot `cmd /c`")
def cmd_set_space(ctx):
    for no, raw, m in ctx.code_lines():
        if re.search(r'(?i)\bset\s+[A-Za-z_]\w*=[^"&|]*\s&&?', m):
            fixed = re.sub(r'(?i)\bset\s+([A-Za-z_]\w*=[^"&|]*?)\s*(&&?)', r'set "\1" \2', raw)
            yield Hit(no, raw, fixed)


@rule("NULL-03", ["cmd"], "high", "/dev/null does not exist in cmd.exe",
      "cmd uses NUL: `2>/dev/null` fails with 'The system cannot find the path specified'.",
      LIVE + ": `echo hi 2>/dev/null` -> The system cannot find the path specified.")
def cmd_devnull(ctx):
    for seg in ctx.segs:
        for _tok, tgt in seg.redirs:
            if tgt and tgt.text == "/dev/null":
                yield Hit(seg.line, seg.raw, seg.raw.replace("/dev/null", "NUL"))


@rule("CMD-BASH-01", ["cmd"], "medium", "Bash command in cmd.exe",
      "ls, rm, cat, grep, touch, export, ... are not cmd commands (they exist only if Git's "
      "usr\\bin is on PATH, and then behave as MSYS tools).",
      "documented; behaviour depends on PATH")
def cmd_bash(ctx):
    for seg in ctx.segs:
        if seg.head in BASH_TOOLS and seg.head not in CMD_KNOWN:
            yield Hit(seg.line, seg.raw, BASH_TOOLS[seg.head])
