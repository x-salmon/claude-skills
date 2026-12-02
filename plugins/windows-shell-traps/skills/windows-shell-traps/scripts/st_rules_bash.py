"""Git Bash (MSYS2) rules: path conversion, NUL, backslashes, quoting into PowerShell."""
import re

from st_core import Hit, rule

TESTED = "tested live in Git Bash (MSYS2) on Windows 10, Git for Windows 2.52"

FLAG_TOOLS = {
    "cmd", "taskkill", "tasklist", "reg", "sc", "net", "netsh", "schtasks", "icacls", "cacls",
    "attrib", "findstr", "where", "ipconfig", "robocopy", "xcopy", "wmic", "fsutil", "msiexec",
    "powershell", "pwsh", "shutdown", "cscript", "wscript", "sfc", "dism", "bcdedit", "chkdsk",
}
CONTAINER_TOOLS = {"docker", "podman", "kubectl", "adb", "wsl"}
NATIVE_TOOLS = FLAG_TOOLS | CONTAINER_TOOLS | {
    "python", "python3", "py", "pip", "node", "npm", "npx", "pnpm", "yarn", "dotnet", "java",
    "go", "cargo", "rustc", "code", "explorer", "php",
}
RE_FLAGLIKE = re.compile(r"^/[A-Za-z?][A-Za-z0-9:?]*$")
MSYS_ROOTS = r"tmp|usr|bin|etc|home|var|opt|dev|mnt|proc|lib|sbin|mingw64|mingw32|ucrt64|clang64"
RE_MSYS_PATH = re.compile(r"(?:^|[=:;,])(/(?:(?:%s)(?=[/:;]|$)|[A-Za-z](?=/)))" % MSYS_ROOTS)
RE_ANY_ABS = re.compile(r"(?:^|[=:])/[A-Za-z]")
INLINE_HEADS = {"python", "python3", "py", "node", "powershell", "pwsh", "php", "cmd"}
RE_INLINE_PATH = re.compile(r"(?<![\w.:/])/(?:tmp|c|d|e|home|usr|var|dev/null)(?=/|\b)")


def _suppressed(ctx) -> bool:
    low = ctx.lower
    return "msys_no_pathconv" in low or "msys2_arg_conv_excl" in low


@rule("MSYS-01", ["bash"], "high",
      "Flag-style argument is rewritten into a drive path (cmd /c hangs, taskkill /F breaks)",
      "Git Bash rewrites any argument that starts with a single / when it calls a native "
      "Windows program: /c becomes C:/ and /d becomes D:/. `cmd /c ...` then starts an "
      "interactive shell and hangs; `taskkill /F /PID 5` gets mangled arguments.",
      TESTED + ": `cmd /c echo hi` hung; `cmd //c echo hi` and MSYS_NO_PATHCONV=1 worked")
def msys_flag(ctx):
    if _suppressed(ctx):
        return
    for seg in ctx.segs:
        if seg.head not in FLAG_TOOLS or any(e.text.startswith("MSYS") for e in seg.env):
            continue
        if not [t for t in seg.args if RE_FLAGLIKE.match(t.text)]:
            continue
        fixed = re.sub(r"(?<![\w/])/(?=[A-Za-z?][A-Za-z0-9:?]*(?=\s|$))", "//", seg.raw)
        yield Hit(seg.line, seg.raw, fixed,
                  "Double the slash (//c), or set MSYS_NO_PATHCONV=1 for the call.")


@rule("MSYS-02", ["bash"], "medium",
      "Path-looking argument is rewritten before a native Windows program sees it",
      "Arguments such as /tmp, /c/Users/example, --opt=/usr/x or /a:/b lists are converted to "
      "Windows paths when passed to non-MSYS programs (even when quoted). That breaks "
      "container paths (docker -v, kubectl exec, adb push) and anything meant literally. "
      "Inside scripts, heredocs and inline code nothing is converted.",
      TESTED + ": python argv showed /tmp -> C:/Users/.../Temp, /c/Users/example -> "
      "C:/Users/example, //tmp -> /tmp; MSYS_NO_PATHCONV=1 and MSYS2_ARG_CONV_EXCL='*' stopped it")
def msys_path(ctx):
    if _suppressed(ctx):
        return
    for seg in ctx.segs:
        h = seg.head
        if h not in NATIVE_TOOLS or any(e.text.startswith("MSYS") for e in seg.env):
            continue
        if h not in FLAG_TOOLS | CONTAINER_TOOLS and not ctx.strict:
            continue
        rx = RE_ANY_ABS if h in CONTAINER_TOOLS else RE_MSYS_PATH
        hits = [t.text for t in seg.args
                if not t.text.startswith("//") and rx.search(t.text)
                and not (h in FLAG_TOOLS and RE_FLAGLIKE.match(t.text))]
        if hits:
            yield Hit(seg.line, seg.raw, "MSYS_NO_PATHCONV=1 " + seg.raw,
                      "Converted: %s. Use MSYS_NO_PATHCONV=1, MSYS2_ARG_CONV_EXCL='*' or a "
                      "leading // for a literal path." % ", ".join(hits))


@rule("MSYS-03", ["bash"], "medium",
      "Paths inside inline code or heredocs are NOT converted",
      "MSYS only rewrites command-line arguments. In `python -c`, `node -e`, `powershell "
      "-Command` strings and in heredoc bodies, /tmp and /dev/null reach the program "
      "unchanged and resolve against the current drive root (C:\\tmp) or do not exist.",
      TESTED + ": python -c \"open('/tmp/x','w')\" wrote C:\\tmp\\x, not the Git /tmp; "
      "open('/dev/null') raised FileNotFoundError")
def msys_inline(ctx):
    for seg in ctx.segs:
        if seg.head not in INLINE_HEADS:
            continue
        for t in seg.args:
            if t.quoted and RE_INLINE_PATH.search(t.text):
                yield Hit(seg.line, seg.raw, "",
                          "Use os.devnull / tempfile.gettempdir() in Python, or pass the path "
                          "as an argument (converted) via \"$(cygpath -w /tmp)\".")
                break
    for head, start, body in ctx.heredocs:
        if head in INLINE_HEADS and any(RE_INLINE_PATH.search(txt) for _, txt in body):
            yield Hit(start, ctx.lines[start - 1], "",
                      "The heredoc body is not converted; use C:/... paths or os.devnull.")


@rule("MSYS-04", ["bash"], "high",
      "Unquoted backslashes are eaten by bash",
      "In bash an unquoted backslash escapes the next character, so C:\\Users\\example\\x "
      "becomes C:Usersexamplex.",
      TESTED + ": echo C:\\Users\\example\\x printed C:Usersexamplex")
def bash_backslash(ctx):
    for seg in ctx.segs:
        for t in seg.words:
            if not t.quoted and re.match(r"^(?:[\w-]*=)?[A-Za-z]:\\\S", t.raw):
                yield Hit(seg.line, seg.raw, seg.raw.replace(t.raw, t.raw.replace("\\", "/")),
                          "Use forward slashes (C:/Users/example) or single-quote the path.")
                break


@rule("MSYS-05", ["bash"], "high",
      "bash expands $variables inside a double-quoted powershell -Command string",
      "`powershell -Command \"$x = 1\"` is expanded by bash first ($x becomes empty, $(...) "
      "and backticks run in bash). PowerShell receives broken code.",
      TESTED + ": double-quoted PowerShell snippets lost their $variables until moved to a file")
def bash_ps_dollar(ctx):
    for seg in ctx.segs:
        if seg.head not in ("powershell", "pwsh"):
            continue
        for t in seg.args:
            if t.raw.startswith('"') and re.search(r"\$[\w{(_?]|`", t.text):
                fixed = seg.raw
                if "'" not in t.text:
                    fixed = seg.raw.replace(t.raw, "'" + t.text + "'")
                yield Hit(seg.line, seg.raw, fixed,
                          "Use single quotes around the whole snippet, or write a .ps1 and "
                          "run `powershell -NoProfile -File x.ps1`.")
                break


@rule("NULL-01", ["bash"], "high",
      "Redirecting to NUL in bash creates a real file called NUL",
      "NUL is a cmd/PowerShell device name. In Git Bash `> NUL` writes an ordinary file named "
      "NUL (hard to delete from Explorer). Use /dev/null.",
      TESTED + ": echo x > NUL created a 2-byte file NUL")
def bash_nul(ctx):
    for seg in ctx.segs:
        for _tok, tgt in seg.redirs:
            if tgt and tgt.text.lower() == "nul":
                yield Hit(seg.line, seg.raw, seg.raw.replace(tgt.raw, "/dev/null"))


@rule("FILE-CRLF-01", ["bash"], "high",
      "Shell script has CRLF line endings",
      "Linux, WSL, Docker and CI run `bash` scripts with CRLF as `$'\\r': command not found` "
      "or `/bin/bash^M: bad interpreter`. Checkouts with core.autocrlf=true produce CRLF.",
      "documented behaviour; NOT reproduced: this Git Bash tolerated CRLF in a test script")
def crlf_script(ctx):
    if ctx.has_crlf:
        yield Hit(1, ctx.lines[0] if ctx.lines else "", "sed -i 's/\\r$//' script.sh",
                  "Add `*.sh text eol=lf` to .gitattributes and re-checkout.")
