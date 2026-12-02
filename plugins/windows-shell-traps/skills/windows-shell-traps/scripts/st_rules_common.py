"""Cross-shell rules: Git, Python, file locks, path and file names."""
import re

from st_core import Hit, rule

ALL = "all"
LIVE = "tested live on Windows 10"
CREATE_HEADS = {"mkdir", "md", "touch", "new-item", "ni", "mv", "cp", "copy", "move", "git",
                "ren", "rename", "move-item", "copy-item", "tee", "set-content", "out-file"}
TEXT_HEADS = {"echo", "printf", "write-output", "write-host", "write"}
RESERVED = {"CON", "PRN", "AUX", "NUL"} | {"COM%d" % i for i in range(1, 10)} | {
    "LPT%d" % i for i in range(1, 10)}
GIT_TREE_CMDS = {"status", "diff", "add", "commit", "checkout", "switch", "stash", "merge",
                 "rebase", "pull", "reset", "restore", "ls-files"}
GIT_LONG_CMDS = {"clone", "checkout", "pull", "add", "clean", "switch", "submodule", "restore"}


def git_sub(seg):
    """Return (subcommand, args after it) for a git segment, skipping global options."""
    a = seg.arg_texts()
    i = 0
    while i < len(a):
        if a[i] in ("-c", "-C", "--git-dir", "--work-tree", "--namespace"):
            i += 2
        elif a[i].startswith("-"):
            i += 1
        else:
            return a[i], a[i + 1:]
    return "", []


def _env_set(ctx, name):
    return name.lower() in ctx.lower


@rule("GIT-FSMON-01", ALL, "medium",
      "core.fsmonitor / the fsmonitor daemon was enabled",
      "The built-in file-system monitor starts a background git.exe daemon per repository. "
      "It keeps the directory open (so it cannot be deleted or moved), survives your shell, "
      "and is a common cause of `git status` hanging or repos that will not delete.",
      LIVE + ": `git -c core.fsmonitor=true status` started `fsmonitor-daemon is watching ...` "
      "and left a git.exe process until `git fsmonitor--daemon stop`; the hang itself is "
      "reported by users and NOT reproduced here")
def git_fsmon_on(ctx):
    for seg in ctx.segs:
        text = seg.raw.lower()
        if seg.head == "git" and (
                re.search(r"core\.fsmonitor[= ]\s*(true|builtin)\b", text) or "fsmonitor--daemon start" in text):
            yield Hit(seg.line, seg.raw, re.sub(r"(?i)core\.fsmonitor([= ])\s*(true|builtin)", r"core.fsmonitor\1false", seg.raw),
                      "Stop it with `git fsmonitor--daemon stop`.")


@rule("GIT-FSMON-02", ALL, "low",
      "Git command without core.fsmonitor=false (agent/automation advice)",
      "Where git status hangs or a daemon blocks cleanup, run git with -c core.fsmonitor=false.",
      "advice; see GIT-FSMON-01 for what was tested", strict=True)
def git_fsmon_off(ctx):
    for seg in ctx.segs:
        if seg.head != "git":
            continue
        sub, _ = git_sub(seg)
        if sub in GIT_TREE_CMDS and "core.fsmonitor=false" not in seg.raw:
            yield Hit(seg.line, seg.raw, seg.raw.replace(seg.head_tok.raw, "git -c core.fsmonitor=false", 1))


@rule("GIT-CRLF-01", ALL, "medium",
      "core.autocrlf=true converts shell scripts and breaks them on Linux",
      "With autocrlf=true (the Git for Windows installer default) a checkout writes CRLF, so "
      ".sh files, Dockerfile heredocs and shebangs fail in WSL/Docker/CI. Pin LF with "
      ".gitattributes (`*.sh text eol=lf`) and use autocrlf=input or false.",
      LIVE + ": system gitconfig had core.autocrlf=true; a committed LF script checked out as "
      "CRLF (od showed \\r\\n)")
def git_autocrlf(ctx):
    for seg in ctx.segs:
        if seg.head == "git" and re.search(r"core\.autocrlf[= ]\s*true\b", seg.raw, re.I):
            yield Hit(seg.line, seg.raw, re.sub(r"(?i)(core\.autocrlf[= ]\s*)true", r"\1input", seg.raw))


@rule("GIT-LONG-01", ALL, "low",
      "Long paths: git needs core.longpaths on Windows",
      "Without core.longpaths=true (and OS LongPathsEnabled) clone/checkout fails with "
      "'Filename too long' once a path passes 260 characters.",
      LIVE + ": LongPathsEnabled=1 here, so a 370-char path worked; core.longpaths was unset",
      strict=True)
def git_longpaths(ctx):
    for seg in ctx.segs:
        if seg.head != "git":
            continue
        sub, _ = git_sub(seg)
        if sub in GIT_LONG_CMDS and "core.longpaths" not in seg.raw.lower():
            yield Hit(seg.line, seg.raw, seg.raw.replace(seg.head_tok.raw, "git -c core.longpaths=true", 1))


@rule("PATH-LEN-01", ALL, "medium",
      "Path is 260+ characters (MAX_PATH)",
      "Many Windows APIs and tools (Explorer, older .NET, cmd, git without core.longpaths) "
      "fail beyond 259 characters. Shorten it, enable LongPathsEnabled plus the app "
      "manifest, or use the \\\\?\\ prefix where the tool supports it.",
      LIVE + ": the limit did NOT trigger here because LongPathsEnabled=1; behaviour depends "
      "on that setting and the program")
def path_len(ctx):
    for no, raw, _ in ctx.code_lines():
        for m in re.finditer(r"(?<![\\?])[A-Za-z]:[\\/][^\s\"'|<>*?]+", raw):
            if len(m.group(0)) >= 260:
                yield Hit(no, raw[:120] + "...", "", "Path length %d." % len(m.group(0)))


@rule("PATH-AMP-01", ALL, "low",
      "Ampersand in a path can break cmd.exe-based tooling",
      "npm .cmd shims, `cmd /c` and older build scripts re-parse paths through cmd.exe, where "
      "& splits the command. Prefer calling `node <entry.js>` directly, quote every path, or "
      "use an 8.3 short path.",
      "partly UNVERIFIED: npm 11.7 ran plain scripts and a .bin shim fine from a folder named "
      "'A & B'; unquoted use in cmd /c did break (see CMD-AMP-01)")
def path_amp(ctx):
    tools = re.search(r"\b(npm|npx|yarn|pnpm)\b|cmd(\.exe)? [/]{1,2}c", ctx.lower)
    if not tools:
        return
    for seg in ctx.segs:
        for t in seg.words:
            if t.quoted and "&" in t.text and re.search(r"[\\/]", t.text):
                yield Hit(seg.line, seg.raw, "")
                break


@rule("PY-STORE-01", ALL, "medium",
      "python3/pip3 or the WindowsApps stub: the Microsoft Store alias, not Python",
      "Windows ships App Execution Alias stubs (python.exe, python3.exe under "
      "%LOCALAPPDATA%\\Microsoft\\WindowsApps) that open the Store or fail when no Python is "
      "installed. Real installs provide `python` and the `py` launcher, usually not python3.",
      LIVE + ": WindowsApps\\python.exe and python3.exe exist as AppInstallerPythonRedirector "
      "links; `py.exe` lives in C:\\Windows")
def py_store(ctx):
    for seg in ctx.segs:
        if seg.head in ("python3", "pip3"):
            yield Hit(seg.line, seg.raw, seg.raw.replace(seg.head_tok.raw, "py -3" if seg.head == "python3" else "py -3 -m pip", 1))
        elif re.search(r"WindowsApps[\\/]+python", seg.raw, re.I):
            yield Hit(seg.line, seg.raw, "py -3 ...", "Do not hard-code the stub path.")
        elif seg.head == "pip" and ctx.strict:
            yield Hit(seg.line, seg.raw, seg.raw.replace(seg.head_tok.raw, "python -m pip", 1))


def _utf8_set(ctx):
    low = ctx.lower
    return "pythonutf8" in low or "pythonioencoding" in low or "-x utf8" in low


@rule("PY-ENC-01", ALL, "medium",
      "Python output with non-ASCII text can raise UnicodeEncodeError (cp1252 console/pipe)",
      "When stdout is a pipe, file or legacy console, Python uses the ANSI code page "
      "(cp1252): print('\u2713') raises UnicodeEncodeError. Set PYTHONUTF8=1 (or "
      "PYTHONIOENCODING=utf-8).",
      LIVE + ": print('\\u2713') redirected to a file -> UnicodeEncodeError 'charmap'; with "
      "PYTHONUTF8=1 it worked")
def py_stdout_enc(ctx):
    if _utf8_set(ctx):
        return
    for i, seg in enumerate(ctx.segs):
        if seg.head not in ("python", "python3", "py"):
            continue
        non_ascii = any(ord(c) > 127 for c in seg.raw)
        piped = (any(r[0].text.startswith((">", "1>", "*>")) for r in seg.redirs)
                 or (i + 1 < len(ctx.segs) and ctx.segs[i + 1].sep == "|"))
        if non_ascii or (piped and ctx.strict):
            sh = ctx.shell
            fix = {"bash": "PYTHONUTF8=1 " + seg.raw,
                   "cmd": 'set "PYTHONUTF8=1" && ' + seg.raw}.get(sh, "$env:PYTHONUTF8 = '1'; " + seg.raw)
            yield Hit(seg.line, seg.raw, fix)


@rule("PY-ENC-02", ALL, "low",
      "open() without encoding= uses the ANSI code page on Windows",
      "Before Python 3.15's UTF-8 default, text-mode open() uses cp1252 here. Pass "
      "encoding='utf-8' or set PYTHONUTF8=1 so files read/written by other tools match.",
      LIVE + ": Python 3.13 open('u.txt','w').write('h\\u00e9') wrote byte E9 (cp1252)")
def py_open_enc(ctx):
    if _utf8_set(ctx):
        return
    for seg in ctx.segs:
        if seg.head not in ("python", "python3", "py"):
            continue
        for t in seg.args:
            if not t.quoted:
                continue
            for m in re.finditer(r"open\(([^)]*)\)", t.text):
                inner = m.group(1)
                if "encoding" not in inner and not re.search(r"['\"][rwax+]*b[rwax+]*['\"]", inner):
                    yield Hit(seg.line, seg.raw, "")
                    break


_LOCK_EXT = re.compile(r"\.(log|lock|db|sqlite3?|pid|exe|dll|mdb)$|node_modules|\.git[\\/]+index\.lock", re.I)
_DEL_HEADS = {"rm", "del", "erase", "rmdir", "rd", "remove-item", "ri", "mv", "move", "ren",
              "rename", "move-item", "mi", "rename-item", "rni", "unlink"}
_READ_HEADS = {"cat", "type", "get-content", "gc", "tail", "head", "less", "more", "grep", "select-string"}


@rule("LOCK-01", ALL, "medium",
      "Deleting or renaming a file that a running program probably holds open",
      "Windows refuses to delete or rename a file (or its folder) while any process has it "
      "open without delete-sharing: logs, databases, .exe/.dll of a running app, "
      "node_modules with a dev server. Stop the owner first, or copy and work on the copy.",
      LIVE + ": Remove-Item and Rename-Item on a file opened with FileShare.Read -> 'being used "
      "by another process'; copying a file opened with FileShare.ReadWrite,Delete worked")
def lock_delete(ctx):
    for seg in ctx.segs:
        if seg.head in _DEL_HEADS and any(_LOCK_EXT.search(t.text) for t in seg.args if not t.text.startswith("-")):
            target = next(t.text for t in seg.args if _LOCK_EXT.search(t.text))
            cp = "Copy-Item" if ctx.shell in ("powershell5", "pwsh") else "copy" if ctx.shell == "cmd" else "cp"
            yield Hit(seg.line, seg.raw, '%s "%s" "%s.copy"' % (cp, target, target),
                      "If it must go, stop the process first (Get-Process / Stop-Process).")


@rule("LOCK-02", ALL, "low",
      "Reading a log that a running program may lock exclusively",
      "Reading usually works when the writer allows sharing, but some programs (games, "
      "installers) hold logs exclusively and the read fails. Copy first, then read the copy.",
      LIVE + ": reading and copying worked while the writer allowed FileShare.Read; exclusive "
      "locks were not reproduced", strict=True)
def lock_read(ctx):
    for seg in ctx.segs:
        if seg.head in _READ_HEADS and any(re.search(r"\.log$", t.text, re.I) for t in seg.args):
            yield Hit(seg.line, seg.raw, "", "Copy-Item / cp the log to a temp name and read that.")


def _segments_of(path):
    return [s for s in re.split(r"[\\/]+", path) if s]


@rule("NAME-01", ALL, "high",
      "Reserved device name (CON, PRN, AUX, NUL, COM1-9, LPT1-9) used as a file or folder name",
      "Windows treats these names (with or without an extension) as devices, so creating "
      "con.txt or src\\aux.js fails or hangs, and tools cannot delete them. Rename it.",
      LIVE + ": New-Item con.txt and NUL.txt -> 'asked to open a device that was not a file'; "
      "'aux' -> could not find \\\\.\\aux")
def reserved_names(ctx):
    for seg in ctx.segs:
        if seg.head in TEXT_HEADS:
            continue
        for t in seg.args:
            txt = t.text
            if txt.startswith("-") or txt == "/dev/null" or "$" in txt or txt.startswith("\\\\.\\"):
                continue
            parts = _segments_of(re.sub(r"^[A-Za-z]:", "", txt))
            for p in parts:
                base = p.split(".")[0].rstrip(" ").upper()
                if base not in RESERVED:
                    continue
                bare = len(parts) == 1 and "." not in p
                if bare and seg.head not in CREATE_HEADS:
                    continue
                if bare and base == "NUL" and seg.head != "mkdir":
                    continue
                yield Hit(seg.line, seg.raw, seg.raw.replace(t.raw, t.raw.replace(p, "_" + p, 1), 1))
                break


@rule("NAME-02", ALL, "medium",
      "Trailing dot or space in a Windows file name is silently stripped",
      "Win32 removes trailing dots and spaces, so `report.txt.` is created as report.txt and "
      "a folder named `x.` cannot be addressed by many tools.",
      LIVE + ": New-Item 'trail.txt.' created trail.txt")
def trailing_dot(ctx):
    for seg in ctx.segs:
        if seg.head in TEXT_HEADS:
            continue
        for t in seg.args:
            txt = t.text
            if txt.startswith("-") or txt in (".", "..") or re.search(r"[\\/]\.{1,2}$", txt):
                continue
            pathlike = bool(re.search(r"[\\/]", txt)) or seg.head in CREATE_HEADS
            if pathlike and (re.search(r"\w\.\w+\.$", txt) or (t.quoted and re.search(r"[\w.] $", txt) and "." in txt)
                             or re.search(r"\w\.[\\/]", txt)):
                yield Hit(seg.line, seg.raw, seg.raw.replace(t.raw, t.raw.replace(txt, txt.rstrip(". ")), 1))
                break


@rule("NAME-03", ALL, "medium",
      "Case-only rename or clash on a case-insensitive file system",
      "NTFS is case-insensitive: `mv readme.md README.md` is a no-op or error, and "
      "`git mv foo Foo` needs two steps. Two files differing only by case cannot coexist.",
      LIVE + ": Test-Path 'CASE.TXT' was True for Case.txt; git reported core.ignorecase=true")
def case_rename(ctx):
    heads = {"mv", "move", "ren", "rename", "move-item", "rename-item", "cp", "copy", "copy-item"}
    for seg in ctx.segs:
        h, args = seg.head, [t.text for t in seg.args if not t.text.startswith("-")]
        if h == "git" and args[:1] == ["mv"]:
            h, args = "mv", args[1:]
        if h in heads and len(args) == 2 and args[0] != args[1] and args[0].lower() == args[1].lower():
            tmp = args[0] + ".tmp"
            yield Hit(seg.line, seg.raw, "%s %s %s && %s %s %s" % (
                "git mv" if seg.head == "git" else h, args[0], tmp, "git mv" if seg.head == "git" else h, tmp, args[1]))
