# openscad-part-designer

A Claude skill that turns a plain-English part description into parametric OpenSCAD, then
checks that the part works before calling it done. It renders the part from six angles and
looks at the images, measures walls, gaps, overhangs and bed fit on the exported mesh, checks
mating parts for clearance, and exports print-ready STLs.

![Six-view contact sheet of the example sliding-lid box](examples/sliding-lid-box/preview/sliding_lid_box_sheet.png)

*The contact sheet `render_views.py` produces for the example part, which Claude reads after
every change. The colors are from the assembly view: box in blue, lid in orange, pulled 35 mm
out.*

## What it does

| Step | How |
|---|---|
| Describe → `.scad` | Every dimension is a named Customizer variable at the top. Unmeasured ones go in a `Measure these` group marked `PLACEHOLDER`. Asserts catch unprintable settings, and `echo` prints each part's print size. |
| Render and look | `render_views.py` makes 6 views (iso, front, right, top, back iso, under iso) plus a labelled contact sheet |
| Check printability | `check_part.py`: closed solid, bed fit (Neptune 4 Max by default), bed contact, wall/feature thickness, narrow gaps, overhangs and bridges, each with coordinates |
| Check fit | `check_fit.py`: overlap volume, touching faces and tight spots between mating parts exported in place |
| See inside | `section_view.py`: 2D cuts on a mm grid, with several parts overlaid |
| Slice | `slice_check.py`: slices with Cura's own engine and your Cura printer profile (nozzle, material, quality, your changes) for print time, grams, and where support really goes |
| Export | `export_stl.py`: one STL per entry in the file's `part` selector, in print orientation (or assembled, for fit checks) |

![Cross-section of box and lid through Y = 50](examples/sliding-lid-box/preview/box_lid_section_y50.png)

*`section_view.py` cutting the assembled box and lid. The dovetail groove, the even 0.3 mm
slide clearance and the debossed label are visible. `check_fit.py` reports the same thing as
numbers: "closest approach 0.30 mm, no overlap".*

## Setup

1. OpenSCAD 2021.01 or newer. The scripts look in `$OPENSCAD`, then PATH, then unzipped development
   snapshots in `%LOCALAPPDATA%\Programs\OpenSCAD-nightly\OpenSCAD-<date>-x86-64\` (newest first),
   then `C:\Program Files\OpenSCAD\openscad.com`. A snapshot from
   [files.openscad.org/snapshots](https://files.openscad.org/snapshots/) is worth it: its Manifold
   backend exports curved, boolean-heavy parts in seconds where 2021.01's CGAL takes minutes.
2. A venv for the mesh checks, kept outside any repo like the other CAD venvs:

   ```sh
   python -m venv ~/.venvs/openscad-part
   ~/.venvs/openscad-part/Scripts/python -m pip install -r scripts/requirements.txt
   ```

   That installs trimesh, numpy, scipy, rtree, manifold3d (boolean overlap volume), Pillow
   (contact sheets) and embreex (fast ray casting for thickness checks).
3. Optional, for `slice_check.py`: UltiMaker Cura with your printer added. The script finds the
   newest install in Program Files (or `$CURA_DIR`) and reads the active profile from
   `%APPDATA%\cura\<version>`. Cura's engine only reads fixed defaults from the command line, so
   `cura_profile.py` evaluates Cura's setting formulas the way Cura's app does and hands the
   engine one resolved value per setting.

## Using it

Ask for a part in Claude Code. The skill triggers on "design / model / make / print me a ..."
requests for brackets, mounts, clips, knobs, enclosures, adapters and the like, and on any
`.scad` file. For example:

> make me a wall bracket for my router, it's 180 x 120 x 35, two screws into drywall anchors

Claude writes `router_bracket.scad`, renders and inspects it, exports `stl/`, runs the checks,
fixes anything that fails, and ends with a short report: print sizes, orientation, check
results, the fits it used, and **which dimensions you still need to measure**.

The scripts also work on their own:

```sh
PY=~/.venvs/openscad-part/Scripts/python
$PY scripts/render_views.py part.scad --part lid
$PY scripts/export_stl.py part.scad
$PY scripts/check_part.py stl/lid.stl --nozzle 0.4 --min-wall 1.2 --bed 420x420x480
$PY scripts/export_stl.py part.scad --placement assembled
$PY scripts/check_fit.py stl/assembled/box.stl stl/assembled/lid.stl --min-gap 0.25
$PY scripts/section_view.py stl/assembled/box.stl stl/assembled/lid.stl --axis y --at 50
$PY scripts/slice_check.py stl/box.stl stl/lid.stl --printer "NEPTUNE 4 Max"
```

`check_part.py` exits 2 on any FAIL, so it can gate a script or CI job.

## The example part

`examples/sliding-lid-box/` is a parts box with dividers and a dovetail sliding lid. It follows
every convention the skill asks for: header with coordinate frame and print orientation,
Customizer groups, hidden process and fit constants, asserts, echoes, assembled-frame modules,
and the `part` / `placement` selectors. Its check results are in
[`checks.txt`](examples/sliding-lid-box/checks.txt): both parts PASS, and the fit check shows the
designed 0.30 mm slide clearance.

| Box | Lid |
|---|---|
| ![Box part](examples/sliding-lid-box/preview/sliding_lid_box_box_iso.png) | ![Lid part](examples/sliding-lid-box/preview/sliding_lid_box_lid_iso.png) |

Writing the example caught a real bug through the skill's own assert. A 2.4 mm lid minus two
0.3 mm fits minus a 0.6 mm deboss computes to 1.1999…, just under the 1.2 mm minimum, so OpenSCAD
refused to render. The lid is 2.6 mm now.

## Layout

```
SKILL.md                         workflow Claude follows
assets/part_template.scad        skeleton for new parts
references/openscad-conventions.md   house style + copy-in helpers (teardrop, countersink, keyhole, nut trap...)
references/printability.md       wall, fit, hole, overhang and hardware numbers
scripts/                         render_views, export_stl, check_part, check_fit, section_view, slice_check
                                 (+ oscad.py, meshutil.py, cura_profile.py)
examples/sliding-lid-box/        example part, renders, STLs, check report
evals/                           test cases (claude plugin eval layout)
tests/                           pytest: synthetic meshes, Cura setting resolution, G-code parsing,
                                 OpenSCAD and Cura end-to-end (skipped if not installed)
```

Run the tests with `~/.venvs/openscad-part/Scripts/python -m pytest tests -q` (needs `pytest`).

## Limits

- The thickness and gap checks sample ~2 points per mm² (8k-60k rays), so features much smaller
  than the sample spacing on very large parts can slip through. Use `--samples` to go denser.
- Flat undersides are classed by where walls hold them up: a bridge anchored on several sides
  (OK up to `--max-bridge`, 20 mm) or a cantilever anchored on one side (OK up to 1 mm). It's a
  heuristic on the mesh, not a slicer simulation, so the renders still matter.
- `slice_check.py` handles one-extruder printers and reproduces Cura's settings closely but not
  bit-for-bit (per-object settings and plugins aren't applied). The G-code it makes has no start
  or heat-up code and isn't for printing; slice in Cura for that.
- Clearance defaults are starting points for a tuned 0.4 mm FDM printer. Print a test coupon
  when a fit really matters.
