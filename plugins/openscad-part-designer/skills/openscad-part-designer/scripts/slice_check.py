#!/usr/bin/env python
"""Slice STLs with Cura's own engine and your Cura printer profile, then report what a real slicer
does with them: print time, filament, and where it adds support.

  python slice_check.py stl/bracket.stl                       # profile "NEPTUNE 4 Max"
  python slice_check.py stl/*.stl --printer "Ender 3 Pro"
  python slice_check.py stl/lid.stl -s support_enable=False   # override any Cura setting
  python slice_check.py stl/lid.stl --keep-gcode              # write <stem>.analysis.gcode

The profile is the one Cura's app has active for that printer (nozzle, material, quality, your
own changes), resolved by cura_profile.py. Each STL is slid to the bed centre, kept in its exported
orientation. Support islands are reported in the STL's own coordinates, so they line up with the
.scad.

The G-code has no heat-up or start code; it's for analysis, not for printing.
Exits 2 on any FAIL.
"""

from __future__ import annotations

import argparse
import math
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cura_profile as cp
import meshutil as mu
from meshutil import Finding

SUPPORT_WARN_SHARE = 0.10  # support over this share of the filament -> WARN: reorient or add chamfers
ISLAND_CELL_MM = 5.0  # support moves within this grid spacing belong to one island
MAX_ISLANDS = 6
ENGINE_TIMEOUT_S = 900
SUPPORT_PREFIX = "SUPPORT"
FEATURE_NAMES = {
    "WALL-OUTER": "outer wall",
    "WALL-INNER": "inner walls",
    "SKIN": "top/bottom",
    "FILL": "infill",
    "SKIRT": "brim/skirt",
    "SUPPORT": "support",
    "SUPPORT-INTERFACE": "support",
    "PRIME-TOWER": "prime tower",
}
MOVE = re.compile(r"^G[01]\s")
TYPE_TAG, ELAPSED_TAG, LAYERS_TAG = ";TYPE:", ";TIME_ELAPSED:", ";LAYER_COUNT:"
DEFAULT_FILAMENT_MM = 1.75
MM_PER_M = 1000
MM3_PER_CM3 = 1000
# Flavors whose E values are mm3 of plastic rather than mm of filament.
VOLUMETRIC_FLAVORS = ("RepRap (Volumetric)", "UltiGCode")
AXIS = re.compile(r"([XYZE])(-?\d*\.?\d+)")


@dataclass
class GcodeStats:
    seconds: float = 0.0
    layers: int = 0
    extruded: dict[str, float] = field(default_factory=dict)  # feature type -> E units (mm or mm3)
    support_cells: dict[tuple[int, int], list[float]] = field(default_factory=dict)  # cell -> [zmin, zmax]

    @property
    def total(self) -> float:
        return sum(self.extruded.values())

    @property
    def support(self) -> float:
        return sum(v for k, v in self.extruded.items() if k.startswith(SUPPORT_PREFIX))


def parse_gcode(path: Path) -> GcodeStats:
    """Filament per ;TYPE: feature and the XY cells support is printed in. Only moves that travel in
    XY count as extrusion, so retract/unretract pairs cancel out."""
    stats = GcodeStats()
    kind, relative = "", False
    pos = {"X": 0.0, "Y": 0.0, "Z": 0.0, "E": 0.0}
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if line.startswith(";"):
                if line.startswith(TYPE_TAG):
                    kind = line.removeprefix(TYPE_TAG).strip()
                elif line.startswith(ELAPSED_TAG):  # the ;TIME: header is left for Cura's app to fill
                    stats.seconds = float(line.removeprefix(ELAPSED_TAG))
                elif line.startswith(LAYERS_TAG):
                    stats.layers = int(line.removeprefix(LAYERS_TAG))
                continue
            if line.startswith(("M82", "M83")):
                relative = line.startswith("M83")
            elif line.startswith("G92"):
                given = {a: float(v) for a, v in AXIS.findall(line.split(";")[0])}
                pos.update(given or dict.fromkeys(pos, 0.0))  # bare G92 zeroes every axis
            elif MOVE.match(line):
                _apply_move(stats, kind, relative, pos, dict(AXIS.findall(line.split(";")[0])))
    return stats


def _apply_move(
    stats: GcodeStats, kind: str, relative: bool, pos: dict[str, float], axes: dict[str, str]
) -> None:
    moved_xy = "X" in axes or "Y" in axes
    start = (pos["X"], pos["Y"])
    for axis in "XYZ":
        if axis in axes:
            pos[axis] = float(axes[axis])
    if "E" not in axes:
        return
    e = float(axes["E"])
    delta = e if relative else e - pos["E"]
    pos["E"] = pos["E"] + e if relative else e
    if moved_xy and delta > 0 and kind:
        stats.extruded[kind] = stats.extruded.get(kind, 0.0) + delta
        if kind.startswith(SUPPORT_PREFIX):
            _mark_support(stats, start, (pos["X"], pos["Y"]), pos["Z"])


def _mark_support(stats: GcodeStats, start: tuple[float, float], end: tuple[float, float], z: float) -> None:
    """Record every grid cell along a support line, not just its ends, so one long line can't
    split an island in two."""
    steps = max(1, math.ceil(math.dist(start, end) / (ISLAND_CELL_MM / 2)))
    for i in range(steps + 1):
        x = start[0] + (end[0] - start[0]) * i / steps
        y = start[1] + (end[1] - start[1]) * i / steps
        zr = stats.support_cells.setdefault((int(x // ISLAND_CELL_MM), int(y // ISLAND_CELL_MM)), [z, z])
        zr[0], zr[1] = min(zr[0], z), max(zr[1], z)


def support_islands(cells: dict[tuple[int, int], list[float]], shift: list[float]) -> list[dict]:
    """Group support cells that touch (8-neighbour flood fill) and give each island's box in part
    coordinates. `shift` is how far the part was moved to centre it on the bed."""
    todo, islands = set(cells), []
    while todo:
        stack, group = [todo.pop()], []
        while stack:
            cx, cy = stack.pop()
            group.append((cx, cy))
            near = {(cx + dx, cy + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)} & todo
            todo -= near
            stack.extend(near)
        xs = [c[0] * ISLAND_CELL_MM - shift[0] for c in group]
        ys = [c[1] * ISLAND_CELL_MM - shift[1] for c in group]
        z0 = min(cells[c][0] for c in group) - shift[2]
        z1 = max(cells[c][1] for c in group) - shift[2]
        islands.append(
            {
                "cells": len(group),
                "note": f"support x {min(xs):.0f}..{max(xs) + ISLAND_CELL_MM:.0f}, "
                f"y {min(ys):.0f}..{max(ys) + ISLAND_CELL_MM:.0f}, z {z0:.1f}..{z1:.1f} "
                f"(holds up whatever is just above z {z1:.1f})",
            }
        )
    return sorted(islands, key=lambda i: -i["cells"])[:MAX_ISLANDS]


def filament_mm(e_units: float, profile: cp.Profile) -> float:
    """G-code E as millimetres of filament; volumetric flavors count E in mm3 of plastic."""
    flavor = str(profile.global_settings.get("machine_gcode_flavor", ""))
    return e_units / filament_area(profile) if flavor in VOLUMETRIC_FLAVORS else e_units


def filament_area(profile: cp.Profile) -> float:
    diameter = float(profile.extruder_settings.get("material_diameter") or DEFAULT_FILAMENT_MM)
    return math.pi * (diameter / 2) ** 2


def grams(e_units: float, profile: cp.Profile) -> float:
    return filament_mm(e_units, profile) * filament_area(profile) / MM3_PER_CM3 * profile.density


def slice_one(
    stl: Path, profile: cp.Profile, work: Path, timeout: int
) -> tuple[GcodeStats, list[float], str]:
    if not stl.is_file():
        return GcodeStats(), [0.0, 0.0, 0.0], f"no such file: {stl}"
    try:
        mesh = mu.load_mesh(stl)
    except (ValueError, OSError) as err:
        return GcodeStats(), [0.0, 0.0, 0.0], f"can't read {stl.name} as a mesh: {err}"
    g = profile.global_settings
    # CuraEngine takes meshes centred on (0, 0), as Cura's app sends them, and itself adds half the bed
    # unless the printer's origin is its centre. `shift` is the total move from STL to G-code coords.
    to_origin = [-mesh.bounds[:, 0].mean(), -mesh.bounds[:, 1].mean(), -mesh.bounds[0, 2]]
    bed_offset = (
        [0.0, 0.0] if g.get("machine_center_is_zero") else [g["machine_width"] / 2, g["machine_depth"] / 2]
    )
    shift = [to_origin[0] + bed_offset[0], to_origin[1] + bed_offset[1], to_origin[2]]
    placed = work / f"{stl.stem}.placed.stl"
    mesh.copy().apply_translation(to_origin).export(placed)
    gdef, edef, gcode = work / "global.def.json", work / "extruder.def.json", work / f"{stl.stem}.gcode"
    gdef.write_text(cp.engine_json(profile.global_settings), encoding="utf-8")
    edef.write_text(cp.engine_json(profile.extruder_settings), encoding="utf-8")
    cmd = [str(profile.install.engine), "slice", "-j", str(gdef), "-e0", "-j", str(edef)]
    cmd += ["-l", str(placed), "-o", str(gcode)]
    try:
        run = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired:
        return GcodeStats(), shift, f"CuraEngine timed out after {timeout}s"
    if run.returncode != 0 or not gcode.exists():
        tail = "\n".join((run.stdout + run.stderr).strip().splitlines()[-5:])
        return GcodeStats(), shift, f"CuraEngine exited {run.returncode}: {tail}"
    return parse_gcode(gcode), shift, ""


def findings_for(stats: GcodeStats, shift: list[float], profile: cp.Profile, error: str) -> list[Finding]:
    if error:
        return [Finding("FAIL", "slice", error)]
    if stats.total <= 0:
        return [
            Finding("FAIL", "slice", "nothing was extruded: the part is too thin to print or off the bed")
        ]
    e = profile.extruder_settings
    found = [Finding("PASS", "slice", f"{stats.layers} layers at {e['layer_height']} mm")]
    share = stats.support / stats.total
    if not e.get("support_enable"):
        found.append(
            Finding("INFO", "support", "support is off in this profile; overhangs print unsupported")
        )
    elif share == 0:
        found.append(Finding("PASS", "support", "Cura adds no support"))
    else:
        level = "WARN" if share > SUPPORT_WARN_SHARE else "INFO"
        hint = (
            ": try another orientation, or a 45 deg face/teardrop on what sits on it; keep the support"
            " rather than give up a feature that does a job"
            if level == "WARN"
            else ""
        )
        found.append(
            Finding(
                level,
                "support",
                f"{share:.0%} of the filament is {e.get('support_structure', '')} support{hint}",
                support_islands(stats.support_cells, shift),
            )
        )
    return found


def summary_lines(stats: GcodeStats, profile: cp.Profile) -> list[str]:
    by_name: dict[str, float] = {}
    for kind, units in stats.extruded.items():
        name = FEATURE_NAMES.get(kind, kind.lower())
        by_name[name] = by_name.get(name, 0.0) + units
    ranked = sorted(by_name.items(), key=lambda i: -i[1])
    split = ", ".join(f"{name} {grams(units, profile):.1f}" for name, units in ranked)
    hours, minutes = divmod(round(stats.seconds / 60), 60)
    metres = filament_mm(stats.total, profile) / MM_PER_M
    return [
        f"time {hours}h{minutes:02d}m, filament {metres:.2f} m = {grams(stats.total, profile):.1f} g",
        f"grams by feature: {split}",
    ]


def parse_overrides(pairs: list[str] | None) -> dict[str, str]:
    out = {}
    for pair in pairs or []:
        key, sep, value = pair.partition("=")
        if not sep or not key.strip():
            sys.exit(f"Bad -s {pair!r}: expected key=value, e.g. -s support_enable=False")
        out[key.strip()] = value.strip()
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stls", type=Path, nargs="+")
    ap.add_argument("--printer", default=cp.DEFAULT_PRINTER, help="part of the printer's name in Cura")
    ap.add_argument(
        "-s", "--set", action="append", help="override a Cura setting, e.g. -s infill_sparse_density=30"
    )
    ap.add_argument("--keep-gcode", action="store_true", help="write <stem>.analysis.gcode beside each STL")
    ap.add_argument("--timeout", type=int, default=ENGINE_TIMEOUT_S)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()

    profile = cp.load_profile(args.printer, parse_overrides(args.set))
    e = profile.extruder_settings
    print(
        f"Cura {profile.install.version}, printer {profile.printer}: nozzle {e['machine_nozzle_size']} mm, "
        f"layer {e['layer_height']} mm, {e['wall_line_count']} walls, infill {e['infill_sparse_density']}%, "
        f"support {e['support_structure'] if e['support_enable'] else 'off'}, adhesion {e['adhesion_type']}"
    )
    if profile.fallbacks:
        print(
            f"  ({len(profile.fallbacks)} settings fell back to Cura defaults: {', '.join(profile.fallbacks)})"
        )

    everything: list[Finding] = []
    payload: dict[str, dict] = {}
    with tempfile.TemporaryDirectory(prefix="slice_check_") as tmp:
        for stl in args.stls:
            stats, shift, error = slice_one(stl, profile, Path(tmp), args.timeout)
            found = findings_for(stats, shift, profile, error)
            summary = summary_lines(stats, profile) if not error else []
            mu.print_report(f"slice_check: {stl}", summary, found)
            if args.keep_gcode and not error:
                kept = stl.with_suffix(".analysis.gcode")
                kept.write_bytes((Path(tmp) / f"{stl.stem}.gcode").read_bytes())
                print(f"  G-code kept at {kept} (analysis only: no heat-up/start code)")
            everything += found
            payload[str(stl)] = {
                "seconds": stats.seconds,
                "extruded_mm": stats.extruded,
                "layers": stats.layers,
            }
    mu.write_json(args.json, {"printer": profile.printer, "parts": payload}, everything)
    return mu.exit_code(everything)


if __name__ == "__main__":
    sys.exit(main())
