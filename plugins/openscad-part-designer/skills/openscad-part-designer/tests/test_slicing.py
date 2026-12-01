"""Tests for cura_profile.py (Cura setting resolution) and slice_check.py (G-code analysis).
Run with the skill's venv:  ~/.venvs/openscad-part/Scripts/python -m pytest tests -q
The end-to-end slice tests are skipped when Cura isn't installed.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import trimesh

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))

import cura_formula
import cura_profile as cp
import slice_check as sc

# ---- resolver ----------------------------------------------------------------------

DEFS = {
    "speed_print": {"type": "float", "default_value": 60},
    "speed_wall": {"type": "float", "default_value": 30, "value": "speed_print / 2"},
    "layer_height": {"type": "float", "default_value": 0.2, "settable_per_extruder": False},
    "bed_temp": {
        "type": "float",
        "default_value": 50,
        "settable_per_extruder": False,
        "resolve": "max(extruderValues('bed_temp'))",
    },
    "broken": {"type": "float", "default_value": 7, "value": "no_such_setting * 2"},
    "plain_number_value": {"type": "float", "default_value": 1, "value": 2.85},
}


def resolver(global_inst: dict | None = None, extruder_inst: dict | None = None) -> cp.Resolver:
    definition = cp.definition_layer("printer", DEFS)
    return cp.Resolver(
        DEFS,
        [cp.Layer("global_user", global_inst or {}), definition],
        [cp.Layer("extruder_user", extruder_inst or {})],
    )


def test_formula_uses_values_from_higher_layers() -> None:
    r = resolver(global_inst={"speed_print": 200.0})
    assert r.value("speed_wall", "extruder") == 100.0


def test_inst_cfg_formula_overrides_definition_formula() -> None:
    r = resolver(extruder_inst={"speed_wall": cp.Formula("math.ceil(speed_print * 35 / 70)")})
    assert r.value("speed_wall", "extruder") == 30


def test_machine_wide_setting_in_extruder_reads_global() -> None:
    r = resolver(global_inst={"layer_height": 0.15}, extruder_inst={"layer_height": 0.3})
    assert r.value("layer_height", "extruder") == 0.15


def test_resolve_pulls_material_value_from_extruder() -> None:
    """Bed temperature is machine-wide, but Cura computes it from the extruders' materials."""
    r = resolver(extruder_inst={"bed_temp": 60.0})
    assert r.value("bed_temp", "global") == 60.0
    assert not r.fallbacks


def test_bad_formula_falls_back_to_default_and_is_reported() -> None:
    r = resolver()
    assert r.value("broken", "global") == 7
    assert "broken" in r.fallbacks


def test_non_string_value_is_a_literal() -> None:
    assert resolver().value("plain_number_value", "global") == 2.85


@pytest.mark.parametrize(
    ("raw", "kind", "expected"),
    [
        ("0.15", "float", 0.15),
        ("3", "int", 3),
        ("True", "bool", True),
        ("false", "bool", False),
        ("tree", "enum", "tree"),
    ],
)
def test_typed_converts_cfg_literals(raw: str, kind: str, expected: object) -> None:
    assert cp.typed(raw, kind) == expected


def test_typed_marks_formulas() -> None:
    assert cp.typed("=speed_print * 2", "float") == cp.Formula("speed_print * 2")


def test_load_definition_merges_inherited_overrides(tmp_path: Path) -> None:
    (tmp_path / "base.def.json").write_text(
        '{"settings": {"machine": {"type": "category", "children": {"w": {"type": "float", "default_value": 100}}}}}'
    )
    (tmp_path / "child.def.json").write_text(
        '{"inherits": "base", "overrides": {"w": {"default_value": 420}}}'
    )
    defs = cp.load_definition("child", cp._index([tmp_path], ".def.json"))
    assert defs["w"] == {"type": "float", "default_value": 420}


@pytest.mark.parametrize(
    "expr",
    [
        "().__class__.__base__.__subclasses__()",
        "__import__('os').system('echo hi')",
        "(lambda: 1)()",
        "open('x')",
        "math.__dict__",
        "[c for c in ().__class__.__mro__]",
        "9**9**9",
        "2 ** speed_print",
        "'a' * 10000000000",
        "extruderValues('x') * 100000000000",
        "[0] * 3 * 10000000000",
        "math.factorial(100000000)",
    ],
)
def test_formula_whitelist_rejects_escapes(expr: str) -> None:
    with pytest.raises(cura_formula.UnsafeFormula):
        cura_formula.checked(expr, frozenset({"max", "extruderValues"}))


def test_formula_whitelist_allows_cura_style_expressions() -> None:
    expr = "max(extruderValues('x')) if math.ceil(a * 35 / 70) > 2 else [v for v in extruderValues('y')][0] + (b / 2)**2"
    cura_formula.checked(expr, frozenset({"max", "extruderValues"}))


def test_rejected_formula_falls_back_instead_of_running() -> None:
    defs = {"evil": {"type": "str", "default_value": "safe", "value": "().__class__.__name__"}}
    r = cp.Resolver(defs, [cp.definition_layer("d", defs)], [])
    assert r.value("evil", "global") == "safe"
    assert "UnsafeFormula" in r.fallbacks["evil"]


# ---- G-code analysis ----------------------------------------------------------------

GCODE = """;LAYER_COUNT:2
M82 ;absolute extrusion
G92 E0
;TYPE:WALL-OUTER
G1 X10 Y10 E1.0
G1 E0.5
G1 E1.0
G1 X20 Y10 E2.0
;TYPE:SUPPORT
G1 X30 Y30 Z0.2 E2.5
G1 X100 Y100 E3.0
;TIME_ELAPSED:12.5
M83
;TYPE:FILL
G1 X40 Y40 E0.25
;TIME_ELAPSED:42
"""


def test_parse_gcode_counts_extrusion_per_feature_and_ignores_retracts(tmp_path: Path) -> None:
    path = tmp_path / "t.gcode"
    path.write_text(GCODE)
    stats = sc.parse_gcode(path)
    assert stats.layers == 2
    assert stats.seconds == 42
    assert stats.extruded == pytest.approx({"WALL-OUTER": 2.0, "SUPPORT": 1.0, "FILL": 0.25})
    assert stats.support / stats.total == pytest.approx(1.0 / 3.25)


def test_support_islands_split_far_apart_cells_and_undo_the_shift() -> None:
    cells = {(6, 6): [0.2, 5.0], (7, 6): [0.2, 9.0], (20, 20): [0.2, 3.0]}
    islands = sc.support_islands(cells, shift=[10.0, 10.0, 0.0])
    assert len(islands) == 2
    assert islands[0]["note"].startswith("support x 20..30, y 20..25, z 0.2..9.0")


def test_bare_g92_zeroes_extruder_position(tmp_path: Path) -> None:
    path = tmp_path / "t.gcode"
    path.write_text(";TYPE:FILL\nG1 X1 Y1 E5\nG92\nG1 X2 Y2 E1\n")
    assert sc.parse_gcode(path).extruded["FILL"] == pytest.approx(6.0)


def test_long_support_line_stays_one_island(tmp_path: Path) -> None:
    path = tmp_path / "t.gcode"
    path.write_text(";TYPE:SUPPORT\nG0 X0 Y0 Z0.2\nG1 X100 Y0 E5\n")
    cells = sc.parse_gcode(path).support_cells
    assert len(sc.support_islands(cells, [0.0, 0.0, 0.0])) == 1
    assert len(cells) >= 20


def test_missing_stl_is_a_fail_not_a_crash(tmp_path: Path) -> None:
    stats, _, error = sc.slice_one(tmp_path / "nope.stl", None, tmp_path, 10)  # type: ignore[arg-type]
    assert "no such file" in error
    assert sc.findings_for(stats, [0, 0, 0], None, error)[0].level == "FAIL"  # type: ignore[arg-type]


def test_bad_override_exits() -> None:
    with pytest.raises(SystemExit):
        sc.parse_overrides(["support_enable"])


# ---- end to end with Cura ------------------------------------------------------------


def cura_installed() -> bool:
    try:
        cp.find_cura()
    except SystemExit:
        return False
    return True


needs_cura = pytest.mark.skipif(not cura_installed(), reason="Cura not installed")


def box(size: tuple[float, float, float], corner: tuple[float, float, float] = (0, 0, 0)) -> trimesh.Trimesh:
    mesh = trimesh.creation.box(extents=size)
    mesh.apply_translation(np.array(corner) + np.array(size) / 2)
    return mesh


def run_slice(tmp_path: Path, mesh: trimesh.Trimesh) -> subprocess.CompletedProcess[str]:
    stl = tmp_path / "part.stl"
    mesh.export(stl)
    return subprocess.run(
        [sys.executable, str(SCRIPTS / "slice_check.py"), str(stl)],
        capture_output=True,
        text=True,
        check=False,
    )


@needs_cura
def test_cura_profile_resolves_without_fallbacks() -> None:
    profile = cp.load_profile()
    assert profile.extruder_settings["layer_height"] > 0
    assert profile.global_settings["infill_line_distance"] > 0
    assert not profile.fallbacks


@needs_cura
def test_block_slices_without_support(tmp_path: Path) -> None:
    run = run_slice(tmp_path, box((20, 20, 10)))
    assert run.returncode == 0, run.stdout + run.stderr
    assert "Cura adds no support" in run.stdout


@needs_cura
def test_cantilever_gets_support_where_the_shelf_is(tmp_path: Path) -> None:
    shelf = trimesh.boolean.union([box((10, 10, 30)), box((40, 10, 3), corner=(0, 0, 30))], engine="manifold")
    run = run_slice(tmp_path, shelf)
    assert "WARN  support" in run.stdout, run.stdout
    note = next(line for line in run.stdout.splitlines() if "support x" in line)
    x0, x1 = (int(v) for v in note.split("support x ")[1].split(",")[0].split(".."))
    assert 5 <= x0 and x1 <= 45  # under the shelf (x 10..40), not under the post (x 0..10)


@needs_cura
def test_unknown_setting_override_exits() -> None:
    with pytest.raises(SystemExit, match="suport_enable"):
        cp.load_profile(overrides={"suport_enable": "False"})
