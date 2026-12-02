#!/usr/bin/env python3
"""skill-linter: lint Claude Code skills, plugins and marketplaces before publishing.

    python skill_lint.py PATH [--json] [--strict] [--ignore RULE] ...

PATH may be a skill folder (has SKILL.md), a plugin folder, a marketplace repo
(has .claude-plugin/marketplace.json), or a folder that simply contains skill
folders. Exit code: 0 clean, 1 on any error (or any warning with --strict),
2 for a bad invocation.
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sl_budget import budget_chars, summarize, DEFAULT_CONTEXT_TOKENS  # noqa: E402
from sl_model import Report, SEVERITY_RANK, ERROR, WARN, INFO  # noqa: E402
from sl_plugin import lint_marketplace, lint_plugin  # noqa: E402
from sl_privacy import run_privacy_check  # noqa: E402
from sl_skill import lint_skill, rel, MAX_BODY_LINES, NEAR_BODY_LINES  # noqa: E402

KINDS = ("auto", "skill", "plugin", "marketplace", "skills-dir")
BUDGET_SHARE_WARN = 25.0   # percent of the listing budget one skill may use before a warning


def detect_kind(path):
    if (path / "SKILL.md").is_file():
        return "skill"
    if (path / ".claude-plugin" / "marketplace.json").is_file():
        return "marketplace"
    if (path / ".claude-plugin" / "plugin.json").is_file() or (path / "skills").is_dir():
        return "plugin"
    if any((c / "SKILL.md").is_file() for c in path.iterdir() if c.is_dir()):
        return "skills-dir"
    if (path / ".claude-plugin").is_dir():
        return "plugin"
    return None


def plugin_skill_dirs(plugin_dir):
    skills = plugin_dir / "skills"
    dirs = sorted(p.parent for p in skills.glob("*/SKILL.md")) if skills.is_dir() else []
    if (plugin_dir / "SKILL.md").is_file():
        dirs.append(plugin_dir)
    return dirs


def lint_plugin_with_skills(plugin_dir, report, root, opts, entries):
    lint_plugin(plugin_dir, report, root, expected_name=plugin_dir.name)
    for sd in plugin_skill_dirs(plugin_dir):
        record(lint_skill(sd, report, root, opts), report, entries)


def record(result, report, entries):
    if result:
        report.skills.append(result[0])
        entries.append(result)


def run(path, kind, opts):
    path = Path(path).resolve()
    if path.is_file() and path.name == "SKILL.md":
        path = path.parent
    kind = detect_kind(path) if kind == "auto" else kind
    if kind is None:
        return None
    root = path if kind != "skill" else path.parent
    report = Report(root=str(path).replace("\\", "/"), kind=kind)
    entries = []
    if kind == "skill":
        record(lint_skill(path, report, root, opts), report, entries)
    elif kind == "plugin":
        lint_plugin_with_skills(path, report, path, opts, entries)
    elif kind == "marketplace":
        done = set()
        for entry, plugin_dir in lint_marketplace(path, report, path):
            if plugin_dir is not None and plugin_dir.resolve() not in done:
                done.add(plugin_dir.resolve())
                lint_plugin_with_skills(plugin_dir, report, path, opts, entries)
    else:
        for child in sorted(p for p in path.iterdir() if p.is_dir() and (p / "SKILL.md").is_file()):
            record(lint_skill(child, report, path, opts), report, entries)
    add_budget(report, entries, opts)
    if opts.get("privacy"):
        run_privacy_check(path, report, opts.get("privacy_script"))
    report.sort()
    return report


def add_budget(report, entries, opts):
    if not entries:
        return
    budget, source = budget_chars(opts["context_window"], opts.get("budget"))
    report.budget = summarize(entries, budget, source)
    for item in report.budget["skills"]:
        pct = item["percent_of_budget"] or 0
        if pct >= BUDGET_SHARE_WARN:
            report.add("BG002", WARN, "skill %r alone is about %.1f%% of the listing budget (approximate)" % (
                item["name"], pct), hint="shorten the description or set disable-model-invocation / "
                "skillOverrides name-only for rarely used skills")
    total = report.budget["total_chars"]
    if total > budget:
        report.add("BG003", WARN, "these %d skills alone need about %d characters of listing, over the "
                   "approximate %d budget (%s); other skills will lose their descriptions" % (
                       len(entries), total, budget, source),
                   hint="raise the budget with SLASH_COMMAND_TOOL_CHAR_BUDGET or skillListingBudgetFraction")
    report.add("BG001", INFO, "listing cost about %d chars across %d skill(s), roughly %s%% of the budget "
               "(approximate; run /doctor in Claude Code for the real figure)" % (
                   total, len(entries), report.budget["percent_of_budget"]))


def drop_ignored(report, ignore):
    report.findings = [f for f in report.findings if f.rule not in ignore]


def hide_below(report, min_severity):
    floor = SEVERITY_RANK[min_severity]
    report.findings = [f for f in report.findings if SEVERITY_RANK[f.severity] >= floor]


def render_text(report):
    c = report.counts()
    lines = ["skill-linter: %s (%s, %d skill%s)" % (report.root, report.kind, len(report.skills),
                                                  "" if len(report.skills) == 1 else "s")]
    last = None
    for f in report.findings:
        if f.path != last:
            lines.append("")
            lines.append(f.path or "(general)")
            last = f.path
        where = ":%d" % f.line if f.line else ""
        lines.append("  %-5s %s%s  %s" % (f.severity.upper(), f.rule, where, f.message))
        if f.hint:
            lines.append("        hint: %s" % f.hint)
    if not report.findings:
        lines.append("")
        lines.append("no findings")
    if report.budget:
        b = report.budget
        lines.append("")
        lines.append("Listing budget (approximate): %d chars used of %d (%s%%), source: %s" % (
            b["total_chars"], b["budget_chars"], b["percent_of_budget"], b["budget_source"]))
    lines.append("")
    lines.append("Summary: %d error, %d warn, %d info" % (c[ERROR], c[WARN], c[INFO]))
    return "\n".join(lines)


def exit_code(report, strict):
    c = report.counts()
    return 1 if c[ERROR] or (strict and c[WARN]) else 0


def build_parser():
    p = argparse.ArgumentParser(prog="skill_lint", description="Lint Claude Code skills, plugins and marketplaces.")
    p.add_argument("path", help="skill folder, plugin folder, marketplace repo, or folder of skills")
    p.add_argument("--kind", choices=KINDS, default="auto", help="override auto-detection")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--strict", action="store_true", help="exit non-zero on warnings too")
    p.add_argument("--ignore", action="append", default=[], metavar="RULE", help="skip a rule id (repeatable)")
    p.add_argument("--min-severity", choices=("info", "warn", "error"), default="info",
                   help="hide findings below this level (does not change the exit code)")
    p.add_argument("--max-lines", type=int, default=MAX_BODY_LINES, help="SKILL.md length limit (default 500)")
    p.add_argument("--context-window", type=int, default=DEFAULT_CONTEXT_TOKENS,
                   help="model context window in tokens, for the budget estimate (default 200000)")
    p.add_argument("--budget", type=int, help="listing budget in characters (default: "
                   "SLASH_COMMAND_TOOL_CHAR_BUDGET if set, else ~1%% of the context window)")
    p.add_argument("--privacy", action="store_true", help="also run privacy-check if it can be found")
    p.add_argument("--privacy-script", help="explicit path to privacy_check.py")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    path = Path(args.path)
    if not path.exists():
        print("skill-linter: no such path: %s" % args.path, file=sys.stderr)
        return 2
    opts = {"max_lines": args.max_lines, "near_lines": min(NEAR_BODY_LINES, args.max_lines - 1),
            "context_window": args.context_window, "budget": args.budget,
            "privacy": args.privacy, "privacy_script": args.privacy_script}
    report = run(path, args.kind, opts)
    if report is None:
        print("skill-linter: %s is not a skill, plugin, marketplace or folder of skills" % args.path,
              file=sys.stderr)
        return 2
    drop_ignored(report, set(args.ignore))
    code = exit_code(report, args.strict)
    hide_below(report, args.min_severity)
    print(json.dumps(report.to_dict(), indent=2) if args.json else render_text(report))
    return code


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(errors="replace")
    except AttributeError:
        pass
    sys.exit(main())
