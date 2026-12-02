#!/usr/bin/env python3
"""data-file-profiler: profile, schema, diff and head for data files. Standard library only.

Run with `python -I scripts/dfp.py <command> ...`. Optional: pyarrow (Parquet), openpyxl (XLSX).
"""
import argparse
import json
import os
import sys


def _add_import_path():
    """`python -I` leaves this folder off sys.path; add it after the stdlib so no data file can shadow modules."""
    here = os.path.dirname(os.path.abspath(__file__))
    if here not in sys.path:
        sys.path.append(here)


_add_import_path()

from dfprof import __version__  # noqa: E402
from dfprof.common import MissingDependency, Options, ProfileError  # noqa: E402
from dfprof.diff import diff_profiles, render_diff  # noqa: E402
from dfprof.head import render_head  # noqa: E402
from dfprof.profile import profile_file  # noqa: E402
from dfprof.readers import FORMATS  # noqa: E402
from dfprof.render import render_markdown, render_text  # noqa: E402
from dfprof.schema import DIALECTS, TARGETS, emit  # noqa: E402


def _positive(text):
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an integer: {text}")
    if value < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return value


def _delimiter(text):
    names = {"tab": "\t", "\\t": "\t", "comma": ",", "semicolon": ";", "pipe": "|"}
    value = names.get(text.lower(), text)
    if len(value) != 1:
        raise argparse.ArgumentTypeError("delimiter must be one character (or tab, comma, semicolon, pipe)")
    return value


def add_source_args(p):
    p.add_argument("--table", help="SQLite table or XLSX sheet to use (default: all for profile, first for others)")
    p.add_argument("--input-format", dest="fmt", choices=FORMATS, help="override format detection")
    p.add_argument("--delimiter", type=_delimiter, help="CSV delimiter (default: sniffed)")
    p.add_argument("--encoding", help="text encoding (default: sniffed)")
    hdr = p.add_mutually_exclusive_group()
    hdr.add_argument("--header", dest="header", action="store_true", default=None, help="force: first row is a header")
    hdr.add_argument("--no-header", dest="header", action="store_false", help="force: no header row")


def add_stat_args(p):
    p.add_argument("--max-rows", type=_positive, help="read at most N rows (stats then cover only those rows)")
    p.add_argument("--sample", type=_positive, help="profile a uniform random sample of N rows (single pass)")
    p.add_argument("--seed", type=int, default=0, help="seed for sampling and reservoirs (default 0)")
    p.add_argument("--top", type=_positive, default=5, help="top values per column (default 5)")
    p.add_argument("--distinct-cap", type=_positive, default=20000,
                   help="exact distinct tracking per column before estimating (default 20000)")


def make_options(args, **extra):
    opts = Options(sample=getattr(args, "sample", None), max_rows=getattr(args, "max_rows", None),
                   top=getattr(args, "top", 5), distinct_cap=getattr(args, "distinct_cap", 20000),
                   seed=getattr(args, "seed", 0), fmt=args.fmt, table=args.table, delimiter=args.delimiter,
                   encoding=args.encoding, header=args.header)
    for k, v in extra.items():
        setattr(opts, k, v)
    return opts


def build_parser():
    ap = argparse.ArgumentParser(prog="dfp.py", description="Profile data files without reading them into the conversation.")
    ap.add_argument("--version", action="version", version=f"data-file-profiler {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("profile", help="profile a file (text by default)")
    p.add_argument("file")
    fmt = p.add_mutually_exclusive_group()
    fmt.add_argument("--json", action="store_true", help="machine-readable JSON")
    fmt.add_argument("--markdown", action="store_true", help="Markdown report")
    p.add_argument("--max-columns", type=_positive, default=50, help="columns shown in text/markdown (default 50)")
    p.add_argument("--output", help="write the report to this file instead of stdout")
    add_source_args(p)
    add_stat_args(p)

    s = sub.add_parser("schema", help="emit a JSON Schema, SQL CREATE TABLE or Python model")
    s.add_argument("file")
    s.add_argument("--to", choices=TARGETS, default="jsonschema", help="output kind (default jsonschema)")
    s.add_argument("--dialect", choices=DIALECTS, default="postgres", help="SQL dialect (default postgres)")
    s.add_argument("--output", help="write to this file instead of stdout")
    add_source_args(s)
    add_stat_args(s)

    d = sub.add_parser("diff", help="compare schemas and statistics of two files")
    d.add_argument("a")
    d.add_argument("b")
    d.add_argument("--json", action="store_true")
    d.add_argument("--exit-code", action="store_true", help="exit 1 when the schemas differ")
    add_source_args(d)
    add_stat_args(d)

    h = sub.add_parser("head", help="print the first N rows safely")
    h.add_argument("file")
    h.add_argument("-n", "--rows", type=_positive, default=10)
    h.add_argument("--max-cell", type=_positive, default=60, help="truncate cells to this many characters (default 60)")
    h.add_argument("--columns", help="comma-separated columns to show")
    h.add_argument("--mask-pii", action="store_true", help="withhold emails, phones and IPs")
    h.add_argument("--json", action="store_true")
    add_source_args(h)
    return ap


def _emit(text, output):
    if output:
        with open(output, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print(f"wrote {output}")
    else:
        sys.stdout.write(text)


def _table_for_schema(prof, name):
    tables = prof["tables"]
    if not tables:
        raise ProfileError("nothing to describe")
    return tables[0]


def run(args):
    if args.command == "profile":
        prof = profile_file(args.file, make_options(args))
        if args.json:
            text = json.dumps(prof, indent=2, ensure_ascii=True, default=str) + "\n"
        elif args.markdown:
            text = render_markdown(prof, args.max_columns)
        else:
            text = render_text(prof, args.max_columns)
        _emit(text, args.output)
    elif args.command == "schema":
        prof = profile_file(args.file, make_options(args))
        table = _table_for_schema(prof, args.table)
        extra = ""
        if len(prof["tables"]) > 1:
            extra = f"-- {len(prof['tables'])} tables found; showing {table['name']}. Use --table to choose.\n" \
                if args.to == "sql" else ""
        _emit(extra + emit(table, args.to, args.dialect), args.output)
    elif args.command == "diff":
        pa = profile_file(args.a, make_options(args))
        pb = profile_file(args.b, make_options(args))
        result = diff_profiles(pa, pb)
        _emit(json.dumps(result, indent=2, default=str) + "\n" if args.json else render_diff(result), None)
        if args.exit_code and result["schema_changed"]:
            return 1
    elif args.command == "head":
        cols = [c.strip() for c in args.columns.split(",")] if args.columns else None
        opts = make_options(args)
        _emit(render_head(args.file, opts, args.rows, args.max_cell, cols, args.mask_pii, args.json), None)
    return 0


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except MissingDependency as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    except ProfileError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    sys.exit(main())
