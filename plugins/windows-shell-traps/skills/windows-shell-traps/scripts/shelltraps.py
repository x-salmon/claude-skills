#!/usr/bin/env python3
"""shelltraps: flag Windows shell traps in a command or script. Pure text analysis.

  python shelltraps.py --shell bash -c "cmd /c dir"
  python shelltraps.py build.ps1 --json
  python shelltraps.py --list-rules | --explain MSYS-01

Exit code: 0 clean, 1 findings at or above --min-severity, 2 usage error.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from st_core import RULES, SEVERITY, SHELLS, run_rules  # noqa: E402
from st_lex import build_ctx  # noqa: E402
import st_rules_bash, st_rules_ps, st_rules_cmd, st_rules_common  # noqa: E402,F401,E401

EXT_SHELL = {".sh": "bash", ".bash": "bash", ".ps1": "powershell5", ".psm1": "powershell5",
             ".cmd": "cmd", ".bat": "cmd"}


def check(text, shell, filename="", is_file=False, strict=False, min_severity="low"):
    """Return the findings for `text` as a list of Finding objects."""
    if shell not in SHELLS:
        raise ValueError("unknown shell %r (choose from %s)" % (shell, ", ".join(SHELLS)))
    ctx = build_ctx(text, shell, filename, is_file, strict)
    floor = SEVERITY[min_severity]
    return [f for f in run_rules(ctx) if SEVERITY[f.severity] >= floor]


def read_file(path):
    data = Path(path).read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    return data.decode("utf-8-sig", errors="replace")


def format_text(findings, shell, source):
    if not findings:
        return "windows-shell-traps: no known traps found (%s, %s)." % (shell, source)
    out = ["windows-shell-traps: %d finding(s) (%s, %s)" % (len(findings), shell, source)]
    for f in findings:
        out += ["", "[%s] %s  line %d: %s" % (f.severity.upper(), f.rule, f.line, f.title),
                "  code:     " + f.snippet, "  why:      " + f.message]
        if f.fix:
            out.append("  fix:      " + f.fix)
        out.append("  evidence: " + f.evidence)
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("file", nargs="?", help="a .sh/.ps1/.cmd/.bat file, or - for stdin")
    p.add_argument("-c", "--command", help="command string to check")
    p.add_argument("--shell", choices=SHELLS, help="bash | powershell5 | pwsh | cmd")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--strict", action="store_true", help="also run advisory rules")
    p.add_argument("--min-severity", choices=list(SEVERITY), default="low")
    p.add_argument("--list-rules", action="store_true")
    p.add_argument("--explain", metavar="RULE")
    a = p.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")

    if a.list_rules:
        for r in RULES.values():
            print("%-15s %-6s %-34s %s" % (r.id, r.severity, ",".join(r.shells), r.title))
        return 0
    if a.explain:
        r = RULES.get(a.explain.upper())
        if not r:
            print("unknown rule " + a.explain, file=sys.stderr)
            return 2
        print("%s [%s] %s\nshells: %s%s\n\n%s\n\nevidence: %s" % (
            r.id, r.severity, r.title, ", ".join(r.shells), " (strict only)" if r.strict else "",
            r.why, r.evidence))
        return 0

    is_file, name = False, ""
    if a.command is not None:
        text, source = a.command, "command"
    elif a.file == "-":
        text, source = sys.stdin.read(), "stdin"
    elif a.file:
        try:
            text = read_file(a.file)
        except OSError as e:
            print("cannot read %s: %s" % (a.file, e), file=sys.stderr)
            return 2
        is_file, name, source = True, a.file, Path(a.file).name
    else:
        p.print_usage(sys.stderr)
        print("give -c COMMAND or a file", file=sys.stderr)
        return 2
    shell = a.shell or EXT_SHELL.get(Path(name).suffix.lower()) if name else a.shell
    if not shell:
        print("--shell is required (bash | powershell5 | pwsh | cmd)", file=sys.stderr)
        return 2
    findings = check(text, shell, name, is_file, a.strict, a.min_severity)
    if a.json:
        print(json.dumps({"shell": shell, "source": source, "count": len(findings),
                          "findings": [f.to_dict() for f in findings]}, indent=2))
    else:
        print(format_text(findings, shell, source))
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
