#!/usr/bin/env python3
"""mrp.py: release helper for game mods. Standard library only.

  mrp.py detect    <project> [--json]
  mrp.py check     <project> [--zip FILE] [--target KIND] [--strict] [--json]
  mrp.py bump      <project> major|minor|patch|X.Y.Z [--dry-run] [--date YYYY-MM-DD]
  mrp.py changelog <project> [--version V] [--since TAG] [--entry TEXT ...] [--from-file F]
                             [--all] [--write] [--date D]
  mrp.py package   <project> [--target auto|thunderstore|smapi|minecraft|workshop|nexus|all]
                             [--out DIR] [--dll PATH ...] [--exclude GLOB ...] [--include-pdb]
                             [--wrap DIR] [--appid ID] [--epoch N] [--force] [--json]

Exit codes: 0 ok, 1 errors found, 2 usage problem (or warnings with --strict).
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import mrp_bump  # noqa: E402
import mrp_changelog as cl  # noqa: E402
import mrp_check  # noqa: E402
import mrp_files  # noqa: E402
import mrp_package  # noqa: E402
import mrp_project as mp  # noqa: E402


def _out(args, obj, text):
    print(json.dumps(obj, indent=2) if getattr(args, "json", False) else text)


def cmd_detect(args):
    project = mp.detect(args.project)
    rows = [{"kind": t.kind, "manifest": _rel(project, t.manifest), "name": t.name,
             "version": t.version, "parse_error": t.parse_error} for t in project.targets]
    text = "\n".join(f"{r['kind']:<13} {r['name']:<24} {r['version'] or '-':<10} {r['manifest'] or ''}"
                     + (f"  [{r['parse_error']}]" if r["parse_error"] else "") for r in rows)
    text += f"\nprimary: {project.primary.kind}  suggested package: {mrp_package.resolve_type(project, 'auto')}"
    _out(args, {"targets": rows, "primary": project.primary.kind,
                "package": mrp_package.resolve_type(project, "auto")}, text)
    return 0


def _rel(project, p):
    if not p:
        return ""
    try:
        return Path(p).relative_to(project.root).as_posix()
    except ValueError:
        return str(p)


def _show(path, root):
    p = Path(str(path)) if path else None
    if p is not None and root is not None and p.is_absolute():
        try:
            return p.relative_to(root).as_posix()
        except ValueError:
            return p.name
    return str(path)


def _print_findings(args, findings, root=None):
    counts = mrp_check.summarize(findings)
    lines = [f"{f.severity.upper():<5} {f.code}: {f.message}" + (f"  ({_show(f.path, root)})" if f.path else "")
             for f in findings]
    lines.append(f"{counts['error']} error(s), {counts['warn']} warning(s), {counts['info']} note(s)")
    for f in findings:
        f.path = _show(f.path, root)
    _out(args, {"counts": counts, "findings": [f.as_dict() for f in findings]}, "\n".join(lines))
    if counts["error"]:
        return 1
    return 2 if args.strict and counts["warn"] else 0


def cmd_check(args):
    if args.zip:
        return _print_findings(args, mrp_check.check_zip(args.zip, args.target or "auto"))
    project = mp.detect(args.project)
    return _print_findings(args, mrp_check.check_project(project), project.root)


def cmd_bump(args):
    project = mp.detect(args.project)
    try:
        old, new, changes, boms, notes = mrp_bump.plan_bump(project, args.part, args.date)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"{old} -> {new}")
    for p in changes:
        print(f"  {'would update' if args.dry_run else 'updating'}: {_rel(project, p)}")
    for n in notes:
        print(f"  note: {n}")
    if args.dry_run:
        d = mrp_bump.diff_text(project, changes)
        if d:
            print(d)
        return 0
    mrp_bump.commit_changes(changes, boms)
    return 0


def cmd_changelog(args):
    root = Path(args.project)
    items = []
    manual = list(args.entry or [])
    if args.from_file:
        manual += Path(args.from_file).read_text(encoding="utf-8-sig").splitlines()
    source = "manual"
    if manual:
        items = cl.parse_manual(manual)
    else:
        try:
            since = args.since or cl.latest_tag(root)
            commits = cl.git_commits(root, since)
            items = [c for c in (cl.classify(s, b, args.all) for s, b in commits) if c]
            source = f"git since {since or 'the first commit'}"
        except cl.GitError as e:
            print(f"error: {e}. Use --entry 'fix: ...' or --from-file for a manual changelog.", file=sys.stderr)
            return 2
    version = args.version
    if not version:
        try:
            version = mp.detect(root).primary.version or "Unreleased"
        except ValueError:
            version = "Unreleased"
    entry = cl.render_entry(version, items, args.date)
    if not args.write:
        print(entry)
        print(f"<!-- {len(items)} item(s) from {source} -->", file=sys.stderr)
        return 0
    path = root / "CHANGELOG.md"
    existing = path.read_text(encoding="utf-8") if path.is_file() else None
    try:
        path.write_text(cl.insert_entry(existing, entry, version), encoding="utf-8", newline="")
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"wrote {path} ({len(items)} item(s) from {source})")
    return 0


def cmd_package(args):
    project = mp.detect(args.project)
    findings = mrp_check.check_project(project)
    counts = mrp_check.summarize(findings)
    if counts["error"] and not args.force:
        for f in findings:
            if f.severity == "error":
                print(f"ERROR {f.code}: {f.message}", file=sys.stderr)
        print("Fix the errors above or pass --force.", file=sys.stderr)
        return 1
    types = mrp_package.PACKAGE_TYPES if args.target == "all" else [mrp_package.resolve_type(project, args.target)]
    if args.target == "all":
        types = [t for t in types if _applicable(project, t)]
    results = []
    for t in types:
        try:
            results.append(mrp_package.package(project, t, args.out or project.root / "dist", args.name,
                                               args.include_pdb, args.include_source, args.exclude or [],
                                               args.dll or [], args.wrap, args.appid, args.epoch))
        except (FileNotFoundError, ValueError) as e:
            print(f"error ({t}): {e}", file=sys.stderr)
            return 1
    text = []
    for r in results:
        text.append(f"[{r['type']}] {r['name']} {r['version']}")
        for o in r["outputs"]:
            text.append(f"  {o['file']}" + (f"  sha256 {o['sha256']}" if "sha256" in o else ""))
        for n in r["notes"]:
            text.append(f"  note: {n}")
        for f in r.get("layout_findings", []):
            if f["severity"] != "info":
                text.append(f"  {f['severity'].upper()} {f['code']}: {f['message']}")
        if r["skipped"]:
            text.append(f"  left out {len(r['skipped'])} file(s): " + ", ".join(sorted({x[1] for x in r['skipped']})))
    _out(args, results, "\n".join(text))
    bad = any(f["severity"] == "error" for r in results for f in r.get("layout_findings", []))
    return 1 if bad else 0


def _applicable(project, t):
    return {"thunderstore": bool(project.target("thunderstore")), "smapi": bool(project.target("smapi")),
            "minecraft": any(project.target(k) for k in ("fabric", "forge", "neoforge")),
            "workshop": bool(project.target("workshop")), "nexus": True}[t]


def build_parser():
    ap = argparse.ArgumentParser(prog="mrp.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("detect")
    d.add_argument("project")
    d.add_argument("--json", action="store_true")
    d.set_defaults(fn=cmd_detect)
    c = sub.add_parser("check")
    c.add_argument("project", nargs="?", default=".")
    c.add_argument("--zip")
    c.add_argument("--target")
    c.add_argument("--strict", action="store_true")
    c.add_argument("--json", action="store_true")
    c.set_defaults(fn=cmd_check)
    b = sub.add_parser("bump")
    b.add_argument("project")
    b.add_argument("part")
    b.add_argument("--dry-run", action="store_true")
    b.add_argument("--date")
    b.set_defaults(fn=cmd_bump)
    g = sub.add_parser("changelog")
    g.add_argument("project", nargs="?", default=".")
    g.add_argument("--version")
    g.add_argument("--since")
    g.add_argument("--entry", action="append")
    g.add_argument("--from-file")
    g.add_argument("--all", action="store_true")
    g.add_argument("--write", action="store_true")
    g.add_argument("--date")
    g.set_defaults(fn=cmd_changelog)
    p = sub.add_parser("package")
    p.add_argument("project")
    p.add_argument("--target", default="auto", choices=["auto", "all"] + mrp_package.PACKAGE_TYPES)
    p.add_argument("--out")
    p.add_argument("--name")
    p.add_argument("--dll", action="append")
    p.add_argument("--exclude", action="append")
    p.add_argument("--include-pdb", action="store_true")
    p.add_argument("--include-source", action="store_true")
    p.add_argument("--wrap")
    p.add_argument("--appid")
    p.add_argument("--epoch", type=int)
    p.add_argument("--force", action="store_true")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_package)
    return ap


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.fn(args)
    except (ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
