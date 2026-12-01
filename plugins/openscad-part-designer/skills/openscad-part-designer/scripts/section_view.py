#!/usr/bin/env python
"""Draw a 2D cross-section of an STL on a millimetre grid, to eyeball wall thickness,
clearances and hidden internals that the outside renders can't show.

  python section_view.py stl/box.stl                 # Z cut through the middle
  python section_view.py stl/box.stl --axis x --at 12.5 --at 40
  python section_view.py stl/assembled/box.stl stl/assembled/lid.stl --axis y   # parts together

Several STLs are drawn in different colours on the same cut, which shows the gap between
mating parts. Writes <out>/<stem>_section_<axis><value>.png (default out: preview/ beside the
first STL's folder). Run it with the skill's venv python.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import meshutil as mu
from meshutil import Array, Mesh, load_mesh

np = mu.np
from PIL import Image, ImageDraw

AXES = {"x": 0, "y": 1, "z": 2}
IMAGE_PX = 1000  # longest side of the drawing area
MARGIN_PX = 60
GRID_STEPS = (0.5, 1, 2, 5, 10, 20, 50, 100)  # pick the first giving <= ~25 lines
PALETTE = [(70, 110, 160), (220, 130, 40), (90, 160, 90), (170, 80, 160)]


def plane_axes(axis: str) -> tuple[int, int]:
    """In-plane (horizontal, vertical) coordinate indices for a cut normal to `axis`."""
    return {"x": (1, 2), "y": (0, 2), "z": (0, 1)}[axis]


def section_loops(mesh: Mesh, axis: str, at: float) -> list[Array]:
    normal = np.zeros(3)
    normal[AXES[axis]] = 1.0
    origin = normal * at
    path = mesh.section(plane_origin=origin, plane_normal=normal)
    if path is None:
        return []
    h, v = plane_axes(axis)
    return [loop[:, [h, v]] for loop in path.discrete if len(loop) >= 3]


def grid_step(span: float) -> float:
    return next((s for s in GRID_STEPS if span / s <= 25), GRID_STEPS[-1])


def draw_section(cuts: list[tuple[str, list[Array]]], title: str, out: Path) -> None:
    pts = np.vstack([loop for _, loops in cuts for loop in loops])
    lo, hi = pts.min(axis=0), pts.max(axis=0)
    span = max(float((hi - lo).max()), 1e-6)
    scale = IMAGE_PX / span
    w = int((hi[0] - lo[0]) * scale) + 2 * MARGIN_PX
    h = int((hi[1] - lo[1]) * scale) + 2 * MARGIN_PX

    def px(p: Array | tuple[float, float]) -> tuple[float, float]:
        return (MARGIN_PX + (p[0] - lo[0]) * scale, h - MARGIN_PX - (p[1] - lo[1]) * scale)

    img = Image.new("RGB", (w, h), "white")
    draw = ImageDraw.Draw(img)
    step = grid_step(span)
    for i, axis_lo in enumerate(lo):
        start = math.floor(axis_lo / step) * step
        val = start
        while val <= hi[i] + step:
            a = (val, lo[1] - step) if i == 0 else (lo[0] - step, val)
            b = (val, hi[1] + step) if i == 0 else (hi[0] + step, val)
            draw.line([px(a), px(b)], fill=(225, 225, 225))
            draw.text(px((val, lo[1])) if i == 0 else px((lo[0], val)), f"{val:g}", fill=(150, 150, 150))
            val += step

    for k, (name, loops) in enumerate(cuts):
        mask = np.zeros((h, w), dtype=bool)
        for loop in loops:  # even-odd fill: holes cancel out
            layer = Image.new("1", (w, h), 0)
            ImageDraw.Draw(layer).polygon([px(p) for p in loop], fill=1)
            mask ^= np.array(layer, dtype=bool)
        colour = PALETTE[k % len(PALETTE)]
        fill = Image.new("RGB", (w, h), colour)
        img.paste(fill, (0, 0), Image.fromarray((mask * 160).astype(np.uint8)))
        draw = ImageDraw.Draw(img)
        for loop in loops:
            draw.line([px(p) for p in loop] + [px(loop[0])], fill=colour, width=1)
        draw.text((MARGIN_PX + 160 * k, h - MARGIN_PX / 2), f"{name}", fill=colour)

    draw.text((10, 10), f"{title}   grid {step:g} mm", fill="black")
    img.save(out)


def default_out(stl: Path) -> Path:
    """preview/ in the project folder: climb out of stl/ and stl/assembled/."""
    folder = stl.resolve().parent
    while folder.name in ("stl", "assembled"):
        folder = folder.parent
    return folder / "preview"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stls", type=Path, nargs="+")
    ap.add_argument("--axis", choices=list(AXES), default="z", help="cut normal to this axis")
    ap.add_argument(
        "--at", type=float, action="append", help="cut position in mm (repeatable; default middle)"
    )
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()

    meshes = [(p.stem, load_mesh(p)) for p in args.stls]
    out_dir = args.out or default_out(args.stls[0])
    out_dir.mkdir(parents=True, exist_ok=True)

    i = AXES[args.axis]
    bounds = np.vstack([m.bounds for _, m in meshes])
    positions = args.at or [float((bounds[:, i].min() + bounds[:, i].max()) / 2)]
    stem = "_".join(name for name, _ in meshes)
    status = 0
    for at in positions:
        cuts = [(name, section_loops(m, args.axis, at)) for name, m in meshes]
        cuts = [(n, loops) for n, loops in cuts if loops]
        if not cuts:
            print(f"No material at {args.axis}={at:g}")
            status = 1
            continue
        h, v = (c.upper() for c in "xyz" if c != args.axis)
        out = out_dir / f"{stem}_section_{args.axis}{at:g}.png"
        draw_section(
            cuts, f"{stem}: cut at {args.axis.upper()}={at:g} mm (horizontal {h}, vertical {v})", out
        )
        print(f"wrote {out}")
    return status


if __name__ == "__main__":
    sys.exit(main())
