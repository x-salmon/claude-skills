"""Mesh helpers shared by check_part.py and check_fit.py (needs trimesh, numpy, scipy, rtree;
embreex makes ray casting much faster but is optional)."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

# OpenBLAS reserves a buffer per CPU thread when numpy loads; on a busy machine that fails with
# "Memory allocation still failed". The mesh checks barely use BLAS, so a few threads is plenty.
# Must be set before numpy is imported; child processes inherit it.
BLAS_THREADS = "4"
for _var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ.setdefault(_var, BLAS_THREADS)

try:
    import numpy as np
    import trimesh
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    from scipy.spatial import cKDTree
except ImportError as exc:  # pragma: no cover - environment problem, not a code path
    sys.exit(
        f"Missing package ({exc.name}). Run this script with the skill's venv:\n"
        "  ~/.venvs/openscad-part/Scripts/python (Windows) or ~/.venvs/openscad-part/bin/python\n"
        "Create it with: python -m venv ~/.venvs/openscad-part && "
        "<venv python> -m pip install -r <skill>/scripts/requirements.txt"
    )

Mesh = trimesh.Trimesh
Array = np.ndarray

RAY_EPS = 1e-3  # start rays this far off the surface so they don't hit their own face
FACING_DOT = -0.5  # a hit counts as "the opposite wall" if its normal faces back at us
LEVELS = ("FAIL", "WARN", "PASS", "INFO")


@dataclass
class Finding:
    level: str  # FAIL | WARN | PASS | INFO
    check: str
    message: str
    regions: list[dict] = field(default_factory=list)


@dataclass
class Samples:
    points: Array
    normals: Array
    area_each: float  # surface area one sample stands for (mm2)


def load_mesh(path: Path) -> Mesh:
    if not path.exists():
        sys.exit(f"No such file: {path}")
    mesh = trimesh.load(path, force="mesh", process=True)
    if not isinstance(mesh, trimesh.Trimesh) or mesh.faces.size == 0:
        sys.exit(f"{path} has no triangles (empty export?)")
    return mesh


def sample_surface(mesh: Mesh, count: int, seed: int = 7) -> Samples:
    points, face_idx = trimesh.sample.sample_surface_even(mesh, count, seed=seed)
    if len(points) == 0:
        points, face_idx = trimesh.sample.sample_surface(mesh, count, seed=seed)
    return Samples(points, mesh.face_normals[face_idx], float(mesh.area) / max(len(points), 1))


def first_hits(mesh: Mesh, origins: Array, directions: Array) -> tuple[Array, Array]:
    """Distance along each ray to the first triangle it hits (inf if none) and that
    triangle's normal (zeros if none)."""
    dist = np.full(len(origins), np.inf)
    hit_normals = np.zeros((len(origins), 3))
    if len(origins) == 0:
        return dist, hit_normals
    locations, ray_idx, tri_idx = mesh.ray.intersects_location(origins, directions, multiple_hits=False)
    if len(ray_idx):
        d = np.linalg.norm(locations - origins[ray_idx], axis=1)
        dist[ray_idx] = d
        hit_normals[ray_idx] = mesh.face_normals[tri_idx]
    return dist, hit_normals


def facing_distance(mesh: Mesh, samples: Samples, inward: bool) -> Array:
    """Inward: material thickness under each sample. Outward: width of the air gap in front of it.
    Hits whose surface does not face back at the sample (e.g. a perpendicular face clipped near
    an edge) are discarded as inf, so corners don't read as paper-thin walls."""
    sign = -1.0 if inward else 1.0
    directions = samples.normals * sign
    origins = samples.points + directions * RAY_EPS
    dist, hit_n = first_hits(mesh, origins, directions)
    facing = np.einsum("ij,ij->i", hit_n, samples.normals) < FACING_DOT
    dist = np.where(facing, dist + RAY_EPS, np.inf)
    return dist


def cluster(
    points: Array,
    mask: Array,
    radius: float,
    area_each: float,
    values: Array,
    limit: int = 6,
    normals: Array | None = None,
) -> list[dict]:
    """Group flagged sample points that lie within `radius` of each other, worst first.
    With `normals`, each region also gets mean_abs_nz (0 = vertical faces, 1 = flat faces)."""
    idx = np.flatnonzero(mask)
    if idx.size == 0:
        return []
    pts = points[idx]
    pairs = cKDTree(pts).query_pairs(radius, output_type="ndarray")
    n = len(pts)
    graph = (
        coo_matrix((np.ones(len(pairs)), (pairs[:, 0], pairs[:, 1])), shape=(n, n))
        if len(pairs)
        else coo_matrix((n, n))
    )
    _, labels = connected_components(graph, directed=False)
    regions = []
    for label in np.unique(labels):
        members = idx[labels == label]
        vals = values[members]
        lo, hi = points[members].min(axis=0), points[members].max(axis=0)
        regions.append(
            {
                "min": round(float(vals.min()), 2),
                "at": [round(float(c), 1) for c in points[members[np.argmin(vals)]]],
                "area_mm2": round(len(members) * area_each, 1),
                "bbox_min": [round(float(c), 1) for c in lo],
                "bbox_max": [round(float(c), 1) for c in hi],
            }
        )
        if normals is not None:
            regions[-1]["mean_abs_nz"] = round(float(np.abs(normals[members, 2]).mean()), 2)
    regions.sort(key=lambda r: (r["min"], -r["area_mm2"]))
    return regions[:limit]


def fmt_xyz(v: list[float]) -> str:
    return "(" + ", ".join(f"{c:g}" for c in v) + ")"


def print_report(title: str, summary: list[str], findings: list[Finding]) -> None:
    print(title)
    for line in summary:
        print(f"  {line}")
    for f in sorted(findings, key=lambda f: LEVELS.index(f.level)):
        print(f"{f.level:<5} {f.check:<10} {f.message}")
        for r in f.regions:
            if "note" in r:
                print(f"{'':16}- {r['note']}")
                continue
            extra = f", spans {fmt_xyz(r['bbox_min'])}..{fmt_xyz(r['bbox_max'])}" if r["area_mm2"] > 1 else ""
            print(f"{'':16}- {r['min']} mm at {fmt_xyz(r['at'])}, ~{r['area_mm2']} mm2{extra}")
    fails = sum(f.level == "FAIL" for f in findings)
    warns = sum(f.level == "WARN" for f in findings)
    print(f"RESULT {'FAIL' if fails else 'WARN' if warns else 'PASS'}: {fails} fail, {warns} warn")


def write_json(path: Path | None, payload: dict, findings: list[Finding]) -> None:
    if path:
        payload = {**payload, "findings": [asdict(f) for f in findings]}
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def exit_code(findings: list[Finding]) -> int:
    return 2 if any(f.level == "FAIL" for f in findings) else 0
