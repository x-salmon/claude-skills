#!/usr/bin/env python
"""Printability check for one STL in its print orientation (the face on z=min is the bed face).

  python check_part.py stl/lid.stl
  python check_part.py stl/lid.stl --nozzle 0.6 --min-wall 2 --bed 256x256x256 --json lid.json

Checks: closed solid, separate bodies, fits the bed, flat contact with the bed, wall/feature
thickness (ray cast inward from ~30k surface samples), narrow gaps inside the part that would
fuse, and overhangs steeper than --max-overhang (sloped regions and flat bridges).

Coordinates in the report are the STL's own (mm). Exit code 2 if anything FAILs, else 0.
Run it with the skill's venv python (~/.venvs/openscad-part).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import meshutil as mu
from meshutil import (
    Array,
    Finding,
    Mesh,
    Samples,
    cluster,
    facing_distance,
    load_mesh,
    sample_surface,
)

np, trimesh = mu.np, mu.trimesh

DEFAULT_BED = "420x420x480"  # Elegoo Neptune 4 Max
DEFAULT_NOZZLE = 0.4
DEFAULT_MIN_WALL = 1.2  # three perimeters at 0.4 mm
DEFAULT_MIN_GAP = 0.3  # narrower gaps inside one part tend to fuse shut
DEFAULT_MAX_OVERHANG = 45.0  # degrees from vertical
DEFAULT_MAX_BRIDGE = 20.0  # mm of unsupported flat span most printers bridge cleanly
MEASURE_TOL = 0.02  # mm; ray round-off, so a wall drawn at exactly min_wall passes
BED_TOL = 0.05  # mm; faces this close to z_min count as on the bed
FLAT_NZ = 0.985  # |normal z| above this (within ~10 deg) counts as flat
MIN_REGION_AREA = 2.0  # mm2; smaller flagged patches are edge/tip noise -> INFO
RELIEF_HEIGHT = 1.0  # mm; thin regions this short on near-vertical faces are text/texture
STEEP_NZ = 0.3  # mean |normal z| below this = the region's faces are near-vertical
CANTILEVER_OK = 1.0  # mm; a flat ledge with one anchored side can't reach further than this
CANTILEVER_COVERAGE = 0.4  # anchored share of the outline below this = cantilever, not bridge
SUPPORT_TOL = 0.1  # mm; a neighbour face dipping this far below a ceiling holds it up
REACH_SAMPLES = 1500
SMALL_ARCH = 8.0  # mm; overhangs this narrow across (XY) are hole tops / small arches
SAMPLE_DENSITY = 2.0  # samples per mm2 of surface, before clamping
SAMPLES_MIN, SAMPLES_MAX = 8000, 60000


def parse_bed(parts: list[str]) -> np.ndarray:
    """Accepts `420x420x480`, `420,420,480` or `420 420 480`."""
    text = " ".join(parts).lower().replace("x", " ").replace(",", " ")
    try:
        values = [float(v) for v in text.split()]
    except ValueError:
        values = []
    if len(values) != 3:
        sys.exit(f"Bad --bed {' '.join(parts)!r}: expected X Y Z in mm, e.g. 420x420x480")
    return np.array(values, dtype=float)


def check_health(mesh: Mesh) -> list[Finding]:
    out = []
    if mesh.is_watertight and mesh.is_winding_consistent:
        out.append(Finding("PASS", "mesh", "closed solid, consistent winding"))
    else:
        out.append(
            Finding(
                "FAIL",
                "mesh",
                "not a closed solid. Usually coincident faces in a "
                "difference(): extend cutters past the surface by eps",
            )
        )
    bodies = len(mesh.split(only_watertight=False))
    if bodies > 1:
        out.append(
            Finding(
                "WARN",
                "bodies",
                f"{bodies} separate bodies: fine for several parts on "
                "one plate, otherwise something is floating or a join doesn't overlap",
            )
        )
    return out


def check_bed_fit(mesh: Mesh, bed: np.ndarray) -> list[Finding]:
    ext = mesh.extents
    size = " x ".join(f"{e:.1f}" for e in ext)
    bed_txt = "x".join(f"{b:g}" for b in bed)
    if (ext[0] <= bed[0] and ext[1] <= bed[1] and ext[2] <= bed[2]) or (
        ext[1] <= bed[0] and ext[0] <= bed[1] and ext[2] <= bed[2]
    ):
        return [Finding("PASS", "bed", f"{size} mm fits {bed_txt}")]
    if np.all(np.sort(ext) <= np.sort(bed)):
        return [Finding("WARN", "bed", f"{size} mm fits {bed_txt} only in another orientation")]
    return [Finding("FAIL", "bed", f"{size} mm does not fit {bed_txt} in any orientation: split the part")]


def check_contact(mesh: Mesh) -> list[Finding]:
    zmin = mesh.bounds[0, 2]
    tri_zmax = mesh.triangles[:, :, 2].max(axis=1)
    on_bed = (tri_zmax < zmin + BED_TOL) & (mesh.face_normals[:, 2] < -FLAT_NZ)
    contact = float(mesh.area_faces[on_bed].sum())
    out = []
    if abs(zmin) > BED_TOL:
        out.append(
            Finding(
                "INFO",
                "origin",
                f"lowest point is z={zmin:.2f}, not 0: the slicer will drop it, "
                "but check this export is the print orientation",
            )
        )
    if contact < 1.0:
        out.append(
            Finding(
                "FAIL",
                "contact",
                "no flat face on the bed: lay the part on a flat face "
                "or add a flat (a 0.5 mm cut) to the bottom",
            )
        )
        return out
    footprint = _hull_area(mesh.vertices[:, :2])
    ratio = contact / footprint if footprint > 0 else 1.0
    level = "WARN" if ratio < 0.10 and contact < 100 else "PASS"
    msg = f"{contact:.0f} mm2 flat on the bed ({ratio:.0%} of the footprint)"
    if level == "WARN":
        msg += ": small contact for its size, add a brim or a flatter base"
    out.append(Finding(level, "contact", msg))
    return out


def _hull_area(xy: np.ndarray) -> float:
    from scipy.spatial import ConvexHull, QhullError

    try:
        return float(ConvexHull(xy).volume)  # in 2D, .volume is the area
    except QhullError:  # all points on a line: no footprint to compare against
        return 0.0


def check_walls(mesh: Mesh, samples: Samples, nozzle: float, min_wall: float, radius: float) -> list[Finding]:
    thick = facing_distance(mesh, samples, inward=True)
    finite = thick[np.isfinite(thick)]
    if finite.size == 0:
        return [Finding("WARN", "wall", "could not measure thickness (open mesh?)")]
    hard_min = 2 * nozzle
    regions = cluster(
        samples.points,
        thick < min_wall - MEASURE_TOL,
        radius,
        samples.area_each,
        thick,
        limit=20,
        normals=samples.normals,
    )
    sized = [r for r in regions if r["area_mm2"] >= MIN_REGION_AREA]
    relief = [r for r in sized if is_relief(r)]
    real = [r for r in sized if not is_relief(r)][:6]
    out = []
    if relief:
        out.append(
            Finding(
                "INFO",
                "relief",
                f"{len(relief)} thin spot(s) in shallow relief (text, knurl, "
                f"grooves <= {RELIEF_HEIGHT} mm tall): tips may round off, nothing breaks",
                relief[:3],
            )
        )
    thinnest = min((r["min"] for r in real), default=float(np.percentile(finite, 0.5)))
    if not real:
        tiny = len(regions) - len(sized)
        note = f" ({tiny} tiny spots at edges/tips ignored)" if tiny else ""
        return [
            Finding("PASS", "wall", f"thinnest wall/feature ~{thinnest:.2f} mm, all >= {min_wall} mm{note}")
        ] + out
    level = "FAIL" if thinnest < hard_min else "WARN"
    why = (
        f"below 2 perimeters ({hard_min:.2f} mm), the slicer may drop or gap it"
        if level == "FAIL"
        else f"under the {min_wall} mm target"
    )
    return [Finding(level, "wall", f"thinnest {thinnest:.2f} mm, {why}", real)] + out


def is_relief(region: dict) -> bool:
    """Thin measured sideways across a short feature sitting on solid material (debossed or
    embossed text, grip grooves): cosmetic, unlike a free-standing fin or a thin floor."""
    z_span = region["bbox_max"][2] - region["bbox_min"][2]
    return region.get("mean_abs_nz", 1.0) < STEEP_NZ and z_span <= RELIEF_HEIGHT


def check_gaps(mesh: Mesh, samples: Samples, min_gap: float, radius: float) -> list[Finding]:
    gap = facing_distance(mesh, samples, inward=False)
    regions = cluster(samples.points, gap < min_gap, radius, samples.area_each, gap)
    real = [r for r in regions if r["area_mm2"] >= MIN_REGION_AREA]
    if not real:
        return [Finding("PASS", "gap", f"no slots or gaps narrower than {min_gap} mm")]
    level = "FAIL" if min(r["min"] for r in real) < min_gap / 2 else "WARN"
    return [
        Finding(
            level,
            "gap",
            f"gaps under {min_gap} mm inside the part will likely fuse "
            "(fine only if they are meant to be solid)",
            real,
        )
    ]


def overhang_regions(mesh: Mesh, max_angle: float) -> list[Array]:
    n = mesh.face_normals
    zmin = mesh.bounds[0, 2]
    on_bed = mesh.triangles[:, :, 2].max(axis=1) < zmin + BED_TOL
    flagged = (n[:, 2] < -np.sin(np.radians(max_angle))) & ~on_bed
    faces = np.flatnonzero(flagged)
    if faces.size == 0:
        return []
    adj = mesh.face_adjacency
    keep = flagged[adj[:, 0]] & flagged[adj[:, 1]]
    return trimesh.graph.connected_components(adj[keep], nodes=faces, min_len=1)


def describe_overhang(mesh: Mesh, comp: Array, max_bridge: float) -> tuple[str, dict]:
    areas = mesh.area_faces[comp]
    area = float(areas.sum())
    verts = mesh.triangles[comp].reshape(-1, 3)
    lo, hi = verts.min(axis=0), verts.max(axis=0)
    span_xy = hi[:2] - lo[:2]
    mean_nz = float(np.average(mesh.face_normals[comp, 2], weights=areas))
    where = f"z {lo[2]:.1f}-{hi[2]:.1f}, x {lo[0]:.1f}..{hi[0]:.1f}, y {lo[1]:.1f}..{hi[1]:.1f}"
    if area < MIN_REGION_AREA:
        level, what = "INFO", "tiny"
    elif mean_nz < -FLAT_NZ:
        level, what = describe_ceiling(mesh, comp, float(verts[:, 2].mean()), max_bridge)
    elif span_xy.min() <= SMALL_ARCH:
        level, what = (
            "INFO",
            "narrow overhang: top of a horizontal hole, small arch or thin ledge (usually prints; teardrop or chamfer it if it sags)",
        )
    else:
        angle = float(np.degrees(np.arcsin(min(1.0, -mean_nz))))
        level, what = (
            "WARN",
            f"sloped overhang ~{angle:.0f} deg from vertical: needs support, a 45 deg chamfer, or reorienting",
        )
    return level, {"note": f"{what}; {area:.0f} mm2 at {where}", "area": area}


def ceiling_supports(mesh: Mesh, comp: Array, z: float) -> tuple[Array, float]:
    """Outline edges of a flat ceiling region that a wall below holds up (as XY segments),
    and the share of the outline length they make up."""
    in_region = np.zeros(len(mesh.faces), dtype=bool)
    in_region[comp] = True
    adj, adj_edges = mesh.face_adjacency, mesh.face_adjacency_edges
    crossing = in_region[adj[:, 0]] ^ in_region[adj[:, 1]]  # adjacency pairs on the outline
    outside = np.where(in_region[adj[crossing, 0]], adj[crossing, 1], adj[crossing, 0])
    edges = mesh.vertices[adj_edges[crossing]]  # (n, 2, 3)
    lengths = np.linalg.norm(edges[:, 1] - edges[:, 0], axis=1)
    goes_down = mesh.triangles[outside][:, :, 2].min(axis=1) < z - SUPPORT_TOL
    total = float(lengths.sum())
    coverage = float(lengths[goes_down].sum()) / total if total > 0 else 0.0
    return edges[goes_down][:, :, :2], coverage


def max_reach(mesh: Mesh, comp: Array, segments: Array) -> float:
    """Farthest any point of the region is (in XY) from its nearest supported edge."""
    if len(segments) == 0:
        return float("inf")
    sub = mesh.submesh([comp], append=True)
    count = int(np.clip(sub.area * 2, 50, REACH_SAMPLES))
    pts = np.vstack([trimesh.sample.sample_surface(sub, count, seed=3)[0], sub.vertices])[:, :2]
    a, b = segments[:, 0], segments[:, 1]
    ab = b - a
    denom = np.maximum((ab**2).sum(axis=1), 1e-12)
    t = np.clip(((pts[:, None, :] - a[None]) * ab[None]).sum(axis=2) / denom[None], 0, 1)
    nearest = a[None] + t[..., None] * ab[None]
    return float(np.linalg.norm(pts[:, None, :] - nearest, axis=2).min(axis=1).max())


def describe_ceiling(mesh: Mesh, comp: Array, z: float, max_bridge: float) -> tuple[str, str]:
    """Bridge (held on two or more sides) or cantilever (held on one), judged by how far the
    ceiling reaches from the walls that hold it up."""
    segments, coverage = ceiling_supports(mesh, comp, z)
    reach = max_reach(mesh, comp, segments)
    if not np.isfinite(reach):
        return (
            "WARN",
            "flat underside with nothing holding it up: it starts in mid-air, support it or reorient",
        )
    if coverage < CANTILEVER_COVERAGE:
        if reach <= CANTILEVER_OK:
            return "INFO", f"flat ledge reaching {reach:.1f} mm from its wall (fine)"
        return (
            "WARN",
            f"flat cantilever reaching {reach:.1f} mm from its wall: add a 45 deg gusset/chamfer under it, support it, or reorient",
        )
    span = 2 * reach
    if span > max_bridge:
        return "WARN", f"flat bridge ~{span:.0f} mm across: too long, support it, arch it, or reorient"
    return "INFO", f"flat bridge ~{span:.0f} mm across (bridgeable)"


def check_overhangs(mesh: Mesh, max_angle: float, max_bridge: float) -> list[Finding]:
    comps = overhang_regions(mesh, max_angle)
    if not comps:
        return [Finding("PASS", "overhang", f"nothing steeper than {max_angle:g} deg from vertical")]
    described = [describe_overhang(mesh, c, max_bridge) for c in comps]
    warns = sorted((d for lvl, d in described if lvl == "WARN"), key=lambda d: -d["area"])
    infos = sorted((d for lvl, d in described if lvl == "INFO"), key=lambda d: -d["area"])
    out = []
    if warns:
        out.append(
            Finding(
                "WARN",
                "overhang",
                f"{len(warns)} region(s) need support or a design change",
                [{"note": d["note"]} for d in warns[:6]],
            )
        )
    if infos:
        out.append(
            Finding(
                "INFO",
                "overhang",
                f"{len(infos)} small region(s) that normally print without support",
                [{"note": d["note"]} for d in infos[:4]],
            )
        )
    if not warns:
        out.insert(0, Finding("PASS", "overhang", "no overhangs that need support"))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stl", type=Path)
    ap.add_argument(
        "--bed", nargs="+", default=[DEFAULT_BED], help=f"XxYxZ mm (default {DEFAULT_BED}, Neptune 4 Max)"
    )
    ap.add_argument("--nozzle", type=float, default=DEFAULT_NOZZLE)
    ap.add_argument(
        "--min-wall", type=float, default=DEFAULT_MIN_WALL, help="target wall/feature thickness, mm"
    )
    ap.add_argument(
        "--min-gap", type=float, default=DEFAULT_MIN_GAP, help="narrowest slot inside one part, mm"
    )
    ap.add_argument("--max-overhang", type=float, default=DEFAULT_MAX_OVERHANG, help="degrees from vertical")
    ap.add_argument("--max-bridge", type=float, default=DEFAULT_MAX_BRIDGE, help="longest flat bridge, mm")
    ap.add_argument("--samples", type=int, help="surface samples for thickness/gap rays (default: by area)")
    ap.add_argument("--json", type=Path, help="also write the findings as JSON here")
    args = ap.parse_args()

    mesh = load_mesh(args.stl)
    count = args.samples or int(np.clip(mesh.area * SAMPLE_DENSITY, SAMPLES_MIN, SAMPLES_MAX))
    samples = sample_surface(mesh, count)
    radius = 3.0 * np.sqrt(samples.area_each)

    findings = check_health(mesh) + check_bed_fit(mesh, parse_bed(args.bed)) + check_contact(mesh)
    findings += check_walls(mesh, samples, args.nozzle, args.min_wall, radius)
    findings += check_gaps(mesh, samples, args.min_gap, radius)
    findings += check_overhangs(mesh, args.max_overhang, args.max_bridge)

    ext = mesh.extents
    summary = [
        (
            f"size {ext[0]:.1f} x {ext[1]:.1f} x {ext[2]:.1f} mm, volume {mesh.volume / 1000:.1f} cm3, "
            f"{len(mesh.faces)} triangles"
        ),
        (
            f"settings: nozzle {args.nozzle}, min wall {args.min_wall}, min gap {args.min_gap}, "
            f"overhang {args.max_overhang:g} deg, bridge {args.max_bridge:g} mm, {len(samples.points)} samples"
        ),
    ]
    mu.print_report(f"check_part: {args.stl}", summary, findings)
    mu.write_json(
        args.json,
        {
            "file": str(args.stl),
            "extents_mm": [round(float(e), 2) for e in ext],
            "volume_mm3": round(float(mesh.volume), 1),
        },
        findings,
    )
    return mu.exit_code(findings)


if __name__ == "__main__":
    sys.exit(main())
