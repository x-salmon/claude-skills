#!/usr/bin/env python3
"""playtest.py: scaffold, validate and summarise a PLAYTEST.md. Standard library only.

  playtest.py scaffold <project folder> [--format json|md] [--out FILE] [--max-commits N]
  playtest.py validate <PLAYTEST.md> [--source DIR] [--log FILE] [--strict] [--json]
  playtest.py status   <PLAYTEST.md> [--json]
"""
import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pt_parse  # noqa: E402
import pt_scaffold  # noqa: E402

SOURCE_SUFFIXES = {".cs", ".gd", ".cpp", ".h", ".java", ".kt", ".py", ".js", ".ts", ".lua",
                   ".rs", ".go", ".psc", ".sp", ".c", ".json", ".csv", ".lang", ".properties", ".toml",
                   ".xaml", ".resx", ".xml", ".csproj", ".cfg", ".ini"}
SKIP = {".git", "node_modules", "bin", "obj", "__pycache__", ".godot", "build", "dist", "obj", "worktrees"}
MAX_SOURCE_BYTES = 2_000_000


def source_text(folder):
    root = Path(folder)
    if not root.is_dir():
        raise ValueError(f"not a folder: {folder}")
    chunks = []
    for p in sorted(root.rglob("*")):
        parts = p.relative_to(root).parts
        if (p.suffix.lower() in SOURCE_SUFFIXES and p.is_file() and not p.is_symlink()
                and not SKIP & set(parts) and not any(x.startswith(".") for x in parts)
                and p.name != "PLAYTEST.md" and p.stat().st_size <= MAX_SOURCE_BYTES):
            chunks.append(p.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(chunks)


def read_playtest(path):
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"file not found: {path}")
    return p.read_text(encoding="utf-8")


def cmd_scaffold(args):
    facts = pt_scaffold.scaffold(args.folder, args.max_commits)
    out = json.dumps(facts, indent=2) if args.format == "json" else pt_scaffold.render_markdown(facts)
    if args.out:
        Path(args.out).write_text(out, encoding="utf-8")
    else:
        sys.stdout.write(out + ("\n" if args.format == "json" else ""))
    return 0


def cmd_validate(args):
    src = source_text(args.source) if args.source else None
    log = read_playtest(args.log) if args.log else None
    _, issues = pt_parse.validate(read_playtest(args.file), src, log)
    errors = [i for i in issues if i.level == "ERROR"]
    warns = [i for i in issues if i.level == "WARN"]
    if args.json:
        print(json.dumps([asdict(i) for i in issues], indent=2))
    else:
        for i in issues:
            print(i.render())
        print(f"{len(errors)} error(s), {len(warns)} warning(s)")
    return 1 if errors or (args.strict and warns) else 0


def cmd_status(args):
    summary = pt_parse.summarise(pt_parse.parse(read_playtest(args.file)))
    print(json.dumps(summary, indent=2) if args.json else pt_parse.render_status(summary))
    return 0


def build_parser():
    ap = argparse.ArgumentParser(prog="playtest.py", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    sc = sub.add_parser("scaffold", help="gather project facts for a checklist")
    sc.add_argument("folder")
    sc.add_argument("--format", choices=("json", "md"), default="json")
    sc.add_argument("--out")
    sc.add_argument("--max-commits", type=int, default=15)
    sc.set_defaults(func=cmd_scaffold)
    va = sub.add_parser("validate", help="check structure, IDs and evidence")
    va.add_argument("file")
    va.add_argument("--source", help="project folder; Log spans must appear in its files")
    va.add_argument("--log", help="a real game or loader log; (game) spans must appear in it")
    va.add_argument("--strict", action="store_true", help="treat warnings as errors")
    va.add_argument("--json", action="store_true")
    va.set_defaults(func=cmd_validate)
    st = sub.add_parser("status", help="summarise pass/fail/blocked/untested")
    st.add_argument("file")
    st.add_argument("--json", action="store_true")
    st.set_defaults(func=cmd_status)
    return ap


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
