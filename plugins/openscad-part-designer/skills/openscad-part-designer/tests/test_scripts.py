"""Tests for the skill's scripts. Run with the skill's venv:
    ~/.venvs/openscad-part/Scripts/python -m pytest tests -q
Mesh tests use synthetic shapes whose right answer is known; the OpenSCAD tests are skipped
when OpenSCAD isn't installed.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import trimesh

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))

import check_fit
import check_part
import oscad
import section_view
from meshutil import Finding, sample_surface

EXAMPLE = SKILL / "examples" / "sliding-lid-box" / "sliding_lid_box.scad"


def box(size: tuple[float, float, float], corner: tuple[float, float, float] = (0, 0, 0)) -> trimesh.Trimesh:
    mesh = trimesh.creation.box(extents=size)
    mesh.apply_translation(np.array(corner) + np.array(size) / 2)
    return mesh


def levels(findings: list[Finding], check: str) -> set[str]:
    return {f.level for f in findings if f.check == check}


def run_walls(mesh: trimesh.Trimesh, min_wall: float = 1.2) -> list[Finding]:
    samples = sample_surface(mesh, 6000)
    return check_part.check_walls(mesh, samples, 0.4, min_wall, 3 * np.sqrt(samples.area_each))


# ---- oscad.py -------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("3", "3"), ("-2.5", "-2.5"), ("true", "true"), ("[1,2]", "[1,2]"), ("lid", '"lid"'), ('"x"', '"x"')],
)
def test_scad_literal_quotes_only_bare_strings(raw: str, expected: str) -> None:
    assert oscad.scad_literal(raw) == expected


def test_define_args_builds_d_flags() -> None:
    assert oscad.define_args(["part=lid", "wall=2"]) == ["-D", 'part="lid"', "-D", "wall=2"]


def test_list_parts_reads_selector_and_skips_views(tmp_path: Path) -> None:
    scad = tmp_path / "p.scad"
    scad.write_text('part = "assembly"; // [assembly, body:Main body, lid]\nplacement = "print";\n')
    assert oscad.list_parts(scad) == ["assembly", "body", "lid"]
    assert oscad.printable_parts(scad) == ["body", "lid"]
    assert oscad.has_variable(scad, "placement")
    assert not oscad.has_variable(scad, "wall")


def test_parse_log_sorts_echo_warning_error() -> None:
    log = 'ECHO: "size 10"\nWARNING: Ignoring unknown variable x\nEXPORT-WARNING: not manifold\nERROR: Assertion failed'
    echoes, warnings, errors = oscad.parse_log(log)
    assert echoes == ['"size 10"']
    assert warnings == ["Ignoring unknown variable x", "not manifold"]
    assert errors == ["Assertion failed"]


def test_snapshot_candidates_newest_first_and_skip_empty_folders(tmp_path: Path) -> None:
    for name in ("OpenSCAD-2026.11.20-x86-64", "OpenSCAD-2026.11.26-x86-64", "OpenSCAD-2025.01.02-x86-64"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "openscad.com").write_text("")
    (tmp_path / "OpenSCAD-2027.01.01-x86-64").mkdir()  # half-extracted: no executable yet
    found = [Path(p).parent.name for p in oscad.snapshot_candidates(tmp_path)]
    assert found == ["OpenSCAD-2026.11.26-x86-64", "OpenSCAD-2026.11.20-x86-64", "OpenSCAD-2025.01.02-x86-64"]


# ---- check_part.py --------------------------------------------------------


def test_solid_block_passes_walls_and_contact() -> None:
    mesh = box((20, 20, 10))
    assert levels(run_walls(mesh), "wall") == {"PASS"}
    assert levels(check_part.check_contact(mesh), "contact") == {"PASS"}
    assert levels(check_part.check_health(mesh), "mesh") == {"PASS"}


def test_thin_plate_fails_wall_check() -> None:
    plate = box((30, 30, 0.5))
    findings = run_walls(plate)
    assert levels(findings, "wall") == {"FAIL"}
    worst = next(f for f in findings if f.check == "wall").regions[0]["min"]
    assert worst == pytest.approx(0.5, abs=0.05)


def test_wall_between_target_and_two_perimeters_warns() -> None:
    assert levels(run_walls(box((30, 30, 1.0))), "wall") == {"WARN"}


def test_shallow_relief_is_info_not_fail() -> None:
    base = box((30, 30, 3))
    rib = box((0.4, 20, 0.6), corner=(15, 5, 3))  # thin, short rib sitting on the base
    mesh = trimesh.boolean.union([base, rib], engine="manifold")
    findings = run_walls(mesh)
    assert "FAIL" not in levels(findings, "wall")
    assert levels(findings, "relief") == {"INFO"}


def test_cantilever_shelf_is_flagged_as_overhang() -> None:
    post = box((10, 10, 30))
    shelf = box((40, 10, 3), corner=(0, 0, 30))  # 30 mm sticking out with nothing under it
    mesh = trimesh.boolean.union([post, shelf], engine="manifold")
    findings = check_part.check_overhangs(mesh, 45, 20)
    assert "WARN" in levels(findings, "overhang")


def gate(span: float) -> trimesh.Trimesh:
    """Two 10 mm posts joined at the top by a flat 3 mm beam spanning `span` mm."""
    posts = [box((10, 10, 20)), box((10, 10, 20), corner=(10 + span, 0, 0))]
    beam = box((20 + span, 10, 3), corner=(0, 0, 20))
    return trimesh.boolean.union([*posts, beam], engine="manifold")


def test_short_bridge_between_posts_passes() -> None:
    assert levels(check_part.check_overhangs(gate(15), 45, 20), "overhang") <= {"PASS", "INFO"}


def test_bridge_longer_than_limit_warns() -> None:
    assert "WARN" in levels(check_part.check_overhangs(gate(40), 45, 20), "overhang")


def test_vertical_walls_have_no_overhang() -> None:
    assert levels(check_part.check_overhangs(box((20, 20, 20)), 45, 20), "overhang") == {"PASS"}


def test_bed_fit_fail_and_rotation_warn() -> None:
    bed = np.array([220.0, 220.0, 250.0])
    assert levels(check_part.check_bed_fit(box((300, 10, 10)), bed), "bed") == {"FAIL"}
    assert levels(check_part.check_bed_fit(box((10, 10, 240)), np.array([250.0, 250.0, 100.0])), "bed") == {
        "WARN"
    }
    assert levels(check_part.check_bed_fit(box((100, 100, 100)), bed), "bed") == {"PASS"}


@pytest.mark.parametrize("raw", [["420x420x480"], ["420,420,480"], ["420", "420", "480"], ["420X420X480"]])
def test_parse_bed_accepts_common_spellings(raw: list[str]) -> None:
    assert check_part.parse_bed(raw).tolist() == [420.0, 420.0, 480.0]


def test_parse_bed_rejects_two_numbers() -> None:
    with pytest.raises(SystemExit):
        check_part.parse_bed(["420x420"])


def test_floating_second_body_warns() -> None:
    mesh = trimesh.util.concatenate([box((10, 10, 10)), box((5, 5, 5), corner=(30, 0, 20))])
    assert levels(check_part.check_health(mesh), "bodies") == {"WARN"}


def test_narrow_internal_slot_is_flagged() -> None:
    left = box((10, 20, 10))
    right = box((10, 20, 10), corner=(10.2, 0, 0))
    floor = box((20.2, 20, 2))
    mesh = trimesh.boolean.union([left, right, floor], engine="manifold")
    samples = sample_surface(mesh, 8000)
    findings = check_part.check_gaps(mesh, samples, 0.3, 3 * np.sqrt(samples.area_each))
    assert levels(findings, "gap") & {"WARN", "FAIL"}


# ---- section_view.py ------------------------------------------------------


def test_section_through_hollow_box_gives_outer_and_inner_loop() -> None:
    hollow = trimesh.boolean.difference(
        [box((20, 20, 10)), box((16, 16, 6), corner=(2, 2, 2))], engine="manifold"
    )
    loops = section_view.section_loops(hollow, "y", 10)
    assert len(loops) == 2
    widths = sorted(float(np.ptp(loop[:, 0])) for loop in loops)
    assert widths == pytest.approx([16, 20], abs=0.01)


def test_section_missing_the_part_is_empty() -> None:
    assert section_view.section_loops(box((10, 10, 10)), "z", 50) == []


def test_section_draw_writes_png(tmp_path: Path) -> None:
    out = tmp_path / "cut.png"
    section_view.draw_section(
        [("block", section_view.section_loops(box((10, 10, 10)), "x", 5))], "x = 5", out
    )
    assert out.stat().st_size > 0


def test_section_default_out_climbs_out_of_stl_folders(tmp_path: Path) -> None:
    stl = tmp_path / "proj" / "stl" / "assembled" / "a.stl"
    assert section_view.default_out(stl) == (tmp_path / "proj" / "preview").resolve()


# ---- check_fit.py ---------------------------------------------------------


def fit_levels(a: trimesh.Trimesh, b: trimesh.Trimesh, min_gap: float = 0.2) -> set[str]:
    return {f.level for f in check_fit.pair_findings("a", a, "b", b, min_gap, 4000)}


def test_overlapping_parts_fail_fit() -> None:
    assert "FAIL" in fit_levels(box((10, 10, 10)), box((10, 10, 10), corner=(8, 0, 0)))


def test_tight_gap_warns_and_open_gap_passes() -> None:
    assert "WARN" in fit_levels(box((10, 10, 10)), box((10, 10, 10), corner=(10.1, 0, 0)))
    assert fit_levels(box((10, 10, 10)), box((10, 10, 10), corner=(11, 0, 0))) == {"PASS"}


# ---- OpenSCAD integration -------------------------------------------------

needs_openscad = pytest.mark.skipif(
    shutil.which("openscad") is None and not any(Path(p).exists() for p in oscad.WINDOWS_CANDIDATES),
    reason="OpenSCAD not installed",
)


@needs_openscad
def test_example_exports_and_passes_checks(tmp_path: Path) -> None:
    py = sys.executable
    run = subprocess.run(
        [py, str(SCRIPTS / "export_stl.py"), str(EXAMPLE), "--parts", "lid", "--out", str(tmp_path)],
        capture_output=True,
        check=False,
        text=True,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    stl = tmp_path / "lid.stl"
    check = subprocess.run(
        [py, str(SCRIPTS / "check_part.py"), str(stl)], capture_output=True, text=True, check=False
    )
    assert check.returncode == 0, check.stdout
    assert "RESULT PASS" in check.stdout


@needs_openscad
def test_failed_assert_makes_render_fail(tmp_path: Path) -> None:
    scad = tmp_path / "bad.scad"
    scad.write_text('wall = 0.5;\nassert(wall >= 1.2, "wall too thin");\ncube(10);\n')
    run = subprocess.run(
        [
            sys.executable,
            str(SCRIPTS / "render_views.py"),
            str(scad),
            "--views",
            "iso",
            "--out",
            str(tmp_path),
        ],
        capture_output=True,
        check=False,
        text=True,
    )
    assert run.returncode == 1
    assert "wall too thin" in run.stdout
