#!/usr/bin/env python
"""Clearance and interference between mating parts, exported in their assembled positions
(export_stl.py --placement assembled).

  python check_fit.py stl/assembled/box.stl stl/assembled/lid.stl --min-gap 0.3

For every pair: overlapping volume (boolean intersection), faces that touch, and zones where the
gap is under --min-gap, each with a location. Exit code 2 on interference, else 0.
Run it with the skill's venv python (~/.venvs/openscad-part).
"""

from __future__ import annotations

import argparse
import itertools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import meshutil as mu
from meshutil import Array, Finding, Mesh, Samples, cluster, load_mesh, sample_surface

np, trimesh = mu.np, mu.trimesh
cKDTree = mu.cKDTree

DEFAULT_MIN_GAP = 0.2  # mm per side; below this, printed parts usually bind
INTERFERENCE_TOL = 1.0  # mm3; touching faces report about this much from round-off
CONTACT_TOL = 0.05  # mm; closer than this counts as touching (far below any real fit)
DEFAULT_SAMPLES = 20000


def near(points: Array, mask: Array, distance: float) -> Array:
    """True for points within `distance` of any masked point. Used to drop the faces right
    beside a touching contact, which sit closer than min_gap only because they meet it."""
    if not mask.any():
        return np.zeros(len(points), dtype=bool)
    dist, _ = cKDTree(points[mask]).query(points, k=1)
    return dist <= distance


def overlap_volume(a: Mesh, b: Mesh) -> float:
    try:
        inter = trimesh.boolean.intersection([a, b], engine="manifold")
    except (ValueError, ImportError) as exc:
        print(f"  (overlap volume skipped: {exc})")
        return float("nan")
    if inter is None or len(inter.faces) == 0:
        return 0.0
    with np.errstate(invalid="ignore", divide="ignore"):
        return float(inter.volume)


def clearances(src: Mesh, dst: Mesh, count: int) -> tuple[Samples, Array]:
    """Clearance from samples on src's surface to dst: positive = air gap, negative = inside dst."""
    samples = sample_surface(src, count)
    signed = trimesh.proximity.ProximityQuery(dst).signed_distance(samples.points)
    return samples, -signed


def pair_findings(name_a: str, a: Mesh, name_b: str, b: Mesh, min_gap: float, count: int) -> list[Finding]:
    label = f"{name_a}/{name_b}"
    vol = overlap_volume(a, b)
    out: list[Finding] = []
    worst_gap = np.inf
    for src_name, src, dst in ((name_a, a, b), (name_b, b, a)):
        samples, gap = clearances(src, dst, count)
        radius = 3.0 * np.sqrt(samples.area_each)
        worst_gap = min(worst_gap, float(gap.min()))
        inside = gap < -CONTACT_TOL
        touching = np.abs(gap) <= CONTACT_TOL
        tight = (gap > CONTACT_TOL) & (gap < min_gap) & ~near(samples.points, touching, radius + min_gap)
        if inside.any() and src is a:  # report penetration once, from the first part's side
            out.append(
                Finding(
                    "FAIL" if vol > INTERFERENCE_TOL else "WARN",
                    label,
                    f"{name_a} passes {(-gap.min()):.2f} mm into {name_b} (overlap {vol:.1f} mm3)",
                    cluster(samples.points, inside, radius, samples.area_each, gap),
                )
            )
        if touching.any() and src is a:
            area = touching.sum() * samples.area_each
            out.append(
                Finding(
                    "INFO",
                    label,
                    f"~{area:.0f} mm2 of faces touch: right for resting or "
                    "stacked faces, wrong for anything that should slide or turn",
                    cluster(samples.points, touching, radius, samples.area_each, np.abs(gap), limit=3),
                )
            )
        if tight.any():
            out.append(
                Finding(
                    "WARN",
                    label,
                    f"{src_name}: gap under {min_gap} mm, may bind once printed",
                    cluster(samples.points, tight, radius, samples.area_each, gap),
                )
            )
    if not out:
        out.append(Finding("PASS", label, f"closest approach {worst_gap:.2f} mm, no overlap"))
    elif not any(f.level in ("FAIL", "WARN") for f in out):
        out.insert(0, Finding("PASS", label, f"no overlap; closest non-touching gap >= {min_gap} mm"))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stls", type=Path, nargs="+", help="two or more STLs in assembled position")
    ap.add_argument(
        "--min-gap", type=float, default=DEFAULT_MIN_GAP, help="smallest acceptable gap, mm per side"
    )
    ap.add_argument("--samples", type=int, default=DEFAULT_SAMPLES)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    if len(args.stls) < 2:
        sys.exit("Give at least two STLs")

    meshes = {p.stem: load_mesh(p) for p in args.stls}
    findings: list[Finding] = []
    for (na, a), (nb, b) in itertools.combinations(meshes.items(), 2):
        findings += pair_findings(na, a, nb, b, args.min_gap, args.samples)
    summary = [
        f"{name}: {m.extents[0]:.1f} x {m.extents[1]:.1f} x {m.extents[2]:.1f} mm"
        for name, m in meshes.items()
    ]
    summary.append(f"min gap {args.min_gap} mm per side, {args.samples} samples per part")
    mu.print_report("check_fit: " + ", ".join(meshes), summary, findings)
    mu.write_json(args.json, {"files": [str(p) for p in args.stls]}, findings)
    return mu.exit_code(findings)


if __name__ == "__main__":
    sys.exit(main())
