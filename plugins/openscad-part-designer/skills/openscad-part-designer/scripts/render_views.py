#!/usr/bin/env python
"""Render PNG previews of an OpenSCAD file (or an STL) from several angles, plus one
labelled contact sheet so all views can be inspected in a single image.

  python render_views.py part.scad                    # every view, part selector at its default
  python render_views.py part.scad --part lid         # one part
  python render_views.py part.scad --views iso,front  # a subset
  python render_views.py stl/lid.stl                  # an exported mesh
  python render_views.py part.scad --render           # full CGAL/Manifold geometry, no colours

Writes <out>/<stem>[_<part>]_<view>.png and <stem>[_<part>]_sheet.png (default out: preview/
next to the input). Exits 1 if OpenSCAD reports an ERROR (failed assert, syntax error).
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import oscad

# name: ((rot_x, rot_y, rot_z), projection). rot_x 0 looks straight down, 90 looks level.
# Axis views are orthographic so edges line up and proportions can be read; the iso views
# use perspective because it reads better as a 3D shape.
VIEWS = {
    "iso": ((55, 0, 25), "p"),  # above, front-left
    "front": ((90, 0, 0), "o"),  # looking along +Y
    "right": ((90, 0, 90), "o"),  # looking along -X
    "top": ((0, 0, 0), "o"),  # looking down -Z, +Y up the image
    "back_iso": ((55, 0, 205), "p"),  # above, back-right
    "under_iso": ((125, 0, 25), "p"),  # below, front-left: the bed face
}
DEFAULT_SIZE = (900, 675)
SHEET_COLUMNS = 3
LABEL_PAD = 6
COLOR_SCHEME = "Tomorrow"


def parse_size(text: str) -> tuple[int, int]:
    try:
        w, h = (int(v) for v in text.lower().split("x"))
        return w, h
    except ValueError:
        sys.exit(f"Bad --size {text!r}: expected WIDTHxHEIGHT, e.g. 900x675")


def stl_wrapper(stl: Path, tmpdir: Path) -> Path:
    """OpenSCAD can only render .scad files to PNG, so wrap an STL in an import()."""
    wrapper = tmpdir / "view_stl.scad"
    path = stl.resolve().as_posix()
    wrapper.write_text(f'color("gold") import("{path}");\n', encoding="utf-8")
    return wrapper


def render_view(exe: str, src: Path, png: Path, view: str, args: argparse.Namespace) -> oscad.RunResult:
    (rx, ry, rz), projection = VIEWS[view]
    w, h = args.size
    cmd = [
        "-o",
        str(png),
        f"--imgsize={w},{h}",
        f"--camera=0,0,0,{rx},{ry},{rz},500",
        "--viewall",
        "--autocenter",
        f"--projection={projection}",
        f"--colorscheme={COLOR_SCHEME}",
        "--view=axes,scales" if view == "iso" else "--view=axes",
    ]
    if args.render:
        cmd.append("--render")
    defines = list(args.define or [])
    if args.part:
        defines.append(f"part={args.part}")
    cmd += oscad.define_args(defines) + [str(src)]
    return oscad.run_openscad(exe, cmd, timeout=args.timeout)


def make_sheet(pngs: list[tuple[str, Path]], sheet: Path, title: str) -> bool:
    """Tile the views into one labelled image. Needs Pillow; skipped quietly without it."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        print("  (Pillow not installed: no contact sheet; open the single views instead)")
        return False
    images = [(name, Image.open(p).convert("RGB")) for name, p in pngs]
    w, h = images[0][1].size
    cols = min(SHEET_COLUMNS, len(images))
    rows = (len(images) + cols - 1) // cols
    title_h = 28
    canvas = Image.new("RGB", (w * cols, h * rows + title_h), "white")
    draw = ImageDraw.Draw(canvas)
    draw.text((LABEL_PAD, LABEL_PAD), title, fill="black")
    for i, (name, im) in enumerate(images):
        x, y = (i % cols) * w, (i // cols) * h + title_h
        canvas.paste(im, (x, y))
        draw.rectangle([x, y, x + w - 1, y + h - 1], outline=(200, 200, 200))
        draw.text((x + LABEL_PAD, y + LABEL_PAD), name, fill="black")
    canvas.save(sheet)
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", type=Path, help=".scad or .stl file")
    ap.add_argument("--part", help="value for the file's `part` selector (e.g. lid, assembly)")
    ap.add_argument("--views", default=",".join(VIEWS), help=f"comma list from: {', '.join(VIEWS)}")
    ap.add_argument("--out", type=Path, help="output folder (default: preview/ next to the input)")
    ap.add_argument("--size", type=parse_size, default=DEFAULT_SIZE, help="WIDTHxHEIGHT per view")
    ap.add_argument("--render", action="store_true", help="full geometry render (slower, no colours)")
    ap.add_argument("-D", "--define", action="append", help="override a variable, e.g. -D wall=3")
    ap.add_argument("--timeout", type=int, default=oscad.DEFAULT_TIMEOUT_S)
    args = ap.parse_args()

    if not args.input.exists():
        sys.exit(f"No such file: {args.input}")
    views = [v.strip() for v in args.views.split(",") if v.strip()]
    unknown = [v for v in views if v not in VIEWS]
    if unknown:
        sys.exit(f"Unknown view(s) {unknown}; choose from {list(VIEWS)}")

    exe = oscad.find_openscad()
    out_dir = args.out or args.input.resolve().parent / "preview"
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = args.input.stem + (f"_{args.part}" if args.part else "")

    with tempfile.TemporaryDirectory() as tmp:
        src = stl_wrapper(args.input, Path(tmp)) if args.input.suffix.lower() == ".stl" else args.input
        rendered: list[tuple[str, Path]] = []
        for view in views:
            png = out_dir / f"{stem}_{view}.png"
            result = render_view(exe, src, png, view, args)
            if view == views[0]:
                oscad.report_log(result, stem)  # same ECHO/WARNING for every view; print once
            if not result.ok or not png.exists():
                print(f"FAILED {view}: no image written")
                if view != views[0]:
                    oscad.report_log(result, f"{stem}:{view}")
                return 1
            rendered.append((view, png))
            print(f"  wrote {png}")

    sheet = out_dir / f"{stem}_sheet.png"
    title = (
        f"{args.input.name}"
        + (f"  part={args.part}" if args.part else "")
        + "   corner triad: X red, Y green, Z blue"
    )
    if make_sheet(rendered, sheet, title):
        print(f"SHEET {sheet}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
