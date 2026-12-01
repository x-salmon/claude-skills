#!/usr/bin/env python
"""Export STL files from an OpenSCAD file, one per printable part.

  python export_stl.py part.scad                        # every part in the `part` selector
  python export_stl.py part.scad --parts lid,body       # some of them
  python export_stl.py part.scad --placement assembled  # parts where they sit in use, for check_fit.py

A file without a `part = "..."; // [...]` selector exports as a single <stem>.stl.
"assembly", "all" and "exploded" are views, not parts, and are skipped.

Writes <out>/<part>.stl (default out: stl/ next to the .scad; --placement assembled writes to
stl/assembled/). Exits 1 if any export fails or OpenSCAD reports an ERROR.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oscad


def export_one(
    exe: str, scad: Path, stl: Path, part: str | None, args: argparse.Namespace, manifold: bool
) -> bool:
    defines = list(args.define or [])
    if part:
        defines.append(f"part={part}")
    if args.placement:
        defines.append(f"placement={args.placement}")
    cmd = ["-o", str(stl), "--export-format=binstl"] + oscad.define_args(defines) + [str(scad)]
    if manifold:
        cmd.insert(0, "--backend=manifold")
    started = time.monotonic()
    result = oscad.run_openscad(exe, cmd, timeout=args.timeout)
    label = part or scad.stem
    oscad.report_log(result, label)
    if not result.ok or not stl.exists() or stl.stat().st_size == 0:
        print(f"FAILED {label}")
        return False
    if any("Current top level object is empty" in w for w in result.warnings):
        print(f"FAILED {label}: the part rendered empty (is it named in the part selector's if/else?)")
        return False
    print(f"OK {label} -> {stl}  ({stl.stat().st_size // 1024} KB, {time.monotonic() - started:.1f}s)")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scad", type=Path)
    ap.add_argument("--parts", help="comma list (default: every printable part in the selector)")
    ap.add_argument("--out", type=Path, help="output folder (default: stl/ next to the .scad)")
    ap.add_argument(
        "--placement",
        choices=["print", "assembled"],
        help="sets the file's `placement` variable; assembled = positioned for fit checks",
    )
    ap.add_argument("-D", "--define", action="append", help="override a variable, e.g. -D wall=3")
    ap.add_argument("--timeout", type=int, default=oscad.DEFAULT_TIMEOUT_S)
    args = ap.parse_args()

    scad = args.scad
    if not scad.exists():
        sys.exit(f"No such file: {scad}")
    if args.placement and not oscad.has_variable(scad, "placement"):
        sys.exit(
            f"{scad.name} has no `placement` variable, so --placement would be ignored. "
            'Add `placement = "print"; // [print, assembled]` and the laid_out() helper '
            "(see assets/part_template.scad)."
        )

    exe = oscad.find_openscad()
    manifold = oscad.supports_manifold(exe)
    print(
        f"OpenSCAD {oscad.openscad_version(exe)}"
        + (" (manifold backend)" if manifold else " (CGAL, can be slow)")
    )

    default_out = scad.resolve().parent / "stl"
    if args.placement == "assembled":
        default_out = default_out / "assembled"
    out_dir = args.out or default_out
    out_dir.mkdir(parents=True, exist_ok=True)

    parts = [p.strip() for p in args.parts.split(",")] if args.parts else oscad.printable_parts(scad)
    known = oscad.list_parts(scad)
    unknown = [p for p in parts if known and p not in known]
    if unknown:
        sys.exit(f"Unknown part(s) {unknown}; the selector lists {known}")

    jobs = [(p, out_dir / f"{p}.stl") for p in parts] or [(None, out_dir / f"{scad.stem}.stl")]
    failures = [p for p, stl in jobs if not export_one(exe, scad, stl, p, args, manifold)]
    if failures:
        print(f"{len(failures)} of {len(jobs)} exports failed: {failures}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
