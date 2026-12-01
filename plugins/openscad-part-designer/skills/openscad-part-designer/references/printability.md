# FDM printability: numbers and fixes

Defaults assume a 0.4 mm nozzle, 0.2 mm layers, PLA or PETG, on a reasonably tuned printer
(the user's Elegoo Neptune 4 Max). Every clearance here is a **starting point**. When the user
has a measured value (their files use 0.6 mm for a long drawer slide and +0.3 on nut flats),
use theirs.

## Contents
- Walls and minimum features
- Fits and clearances
- Holes
- Overhangs and bridges
- Orientation and strength
- Bed contact and elephant's foot
- Hardware table

## Walls and minimum features

| Feature | Minimum | Comfortable | Why |
|---|---|---|---|
| Wall (vertical) | 0.8 (2 perimeters) | 1.2-2.4 | Below 2 line widths the slicer drops it or leaves a gap |
| Structural wall (clamps, hooks, brackets) | 2.4 | 3-5 | Layers delaminate under load before plastic yields |
| Floor / roof (horizontal) | 0.6 (3 layers) | 1.2-2.0 | Fewer top layers show infill through ("pillowing") |
| Pin / post diameter | 2 | 3+ | Thin posts snap at a layer line |
| Rib / fin | 0.8 thick | 1.2 thick, height ≤ 10× thickness | Tall thin fins wobble while printing |
| Embossed / debossed text | 6 mm tall, 0.6 deep | bold sans, 8 mm+ | Strokes under ~0.8 mm vanish |
| Gap inside one part (slots, print-in-place) | 0.3 | 0.4-0.5 | Narrower gaps fuse shut |

`check_part.py` measures walls with rays and flags anything under `--min-wall` (default 1.2), and
FAILs anything under 2 × nozzle. Thin spots in shallow relief (text, grip grooves ≤ 1 mm tall on
near-vertical faces) are reported as INFO, because they're cosmetic.

## Fits and clearances

Clearance is **per side** (gap between the two surfaces), unless it says diameter.

| Fit | Per side | Use |
|---|---|---|
| Press / interference | 0.0-0.1 | Pins, bearings, magnets that must stay put without glue |
| Snug | 0.15-0.2 | Lids that shouldn't rattle, parts pushed together by hand once |
| Slide | 0.25-0.35 | Sliding lids, drawers, dovetails, telescoping tubes |
| Free | 0.4-0.5 | Hinges, rotating parts, things dropped in |
| Print-in-place moving | 0.4-0.6 | Hinges or chains printed assembled |

- Long sliding parts need more: errors add up over the length, and warping bows long walls. The
  user's 330 mm drawer uses 0.6 per side.
- Shafts: a D-shaft or round-shaft press fit is 0.05-0.1 per side on diameter. A set-screw fit
  is 0.15-0.2.
- Magnets: hole = magnet diameter + 0.1-0.2 for a press fit. Deeper by 0.2 than the magnet.
- Check mating parts with `check_fit.py --min-gap <the fit you chose minus a little>`.

## Holes

- Vertical holes (axis along Z) print round but **undersized** by ~0.1-0.3 mm in diameter.
  Clearance holes use the hardware table below, and `$fn >= 32`.
- Horizontal holes sag at the top. Under ~8 mm it usually doesn't matter. Above that, or for
  precise bores, use a teardrop (a 45° point at the top) or a flat top (a bridge).
- Nut traps: hexagon `cylinder(d = af / cos(30), $fn = 6)`, with af + 0.3 and thickness + 0.4 (the
  user's values). Orient the trap so the nut drops in from above or slides in from the side.
- Heat-set inserts: size the hole from the insert's datasheet (common M3 inserts want 4.0-4.2 mm).
  Add a 0.5 mm × 45° lead-in chamfer and depth = insert length + 1.
- Countersinks for wood screws: 90° cone, head diameter + 0.5.

```openscad
// Horizontal hole along X that prints without sagging: a 45° point on top
module teardrop_x(d, len) {
    rotate([0, 90, 0]) linear_extrude(len, center = true)
        rotate(90) union() {
            circle(d = d);
            rotate(45) square(d / 2);
        }
}
```

## Overhangs and bridges

`check_part.py` flags faces leaning more than `--max-overhang` (45°) from vertical, and flat
ceilings over air:

| Situation | Fix (best first) |
|---|---|
| Sloped overhang > 45° | Reorient the part; chamfer it to 45°; split the part; support (last resort) |
| Flat ceiling, span ≤ ~20 mm | A bridge: fine, as long as both ends are anchored |
| Flat ceiling, longer span or a cantilever | Chamfer or arch it, add a 45° gusset, or reorient |
| Top of a horizontal hole | Teardrop or flat top if it's over ~8 mm or must be precise |
| Counterbore facing down | Add a 1-layer sacrificial bridge over the bolt hole and drill it out, or flip the part |
| Fillet on a bottom edge | Use a 45° chamfer instead: a fillet starts at 90° overhang |

## Orientation and strength

- Layer bonds are the weak axis (roughly 50-70 % of in-plane strength). A hook or bracket arm
  loaded in bending should have its layers running along the arm. That usually means printing
  it on its side.
- Snap-fit arms: flex in XY, length at least 5× thickness, with a root fillet.
- Screw bosses: a vertical screw axis gives the strongest threads into plastic.
- Big flat parts warp at the corners. Round the outer corners (3+ mm) and add mouse ears or a
  brim in PETG and ABS.

## Bed contact and elephant's foot

- The first layer squashes out 0.2-0.4 mm. Any bed edge that slides against or fits into
  another part needs a 0.4 × 45° chamfer, or the fit comes out tight at the bottom.
- A part needs a real flat face on the bed. `check_part.py` FAILs when there's none, and WARNs
  when contact is under 10 % of the footprint.

## Hardware table (ISO metric, mm)

| Size | Clearance hole (normal) | Tap / self-tap into plastic | Hex nut AF × thick | Socket head Ø × h | Countersunk head Ø |
|---|---|---|---|---|---|
| M2 | 2.4 | 1.8 | 4.0 × 1.6 | 3.8 × 2 | 4.4 |
| M2.5 | 2.9 | 2.2 | 5.0 × 2.0 | 4.5 × 2.5 | 5.5 |
| M3 | 3.4 | 2.7 | 5.5 × 2.4 | 5.5 × 3 | 6.7 |
| M4 | 4.5 | 3.6 | 7.0 × 3.2 | 7.0 × 4 | 9.0 |
| M5 | 5.5 | 4.5 | 8.0 × 4.0 | 8.5 × 5 | 11.2 |
| M6 | 6.6 | 5.4 | 10.0 × 5.0 | 10.0 × 6 | 13.4 |

Add the fit to nut flats (+0.3) and nut thickness (+0.4) as the user does. A counterbore for a
socket head = head Ø + 0.5 and head height + 0.5.

Wood screws (US): #6 = 3.5 mm shank, 7 mm head; #8 = 4.2 mm shank, 8.2 mm head; #10 = 4.8 mm
shank, 9.5 mm head. Clearance hole = shank + 0.5. Pilot holes are drilled into the wall, not
printed. Drywall anchors usually take a #6-#8 screw.

Raspberry Pi mounting: M2.5 holes, 2.75 mm diameter on the board. Pi 4/5: 58 × 49 mm pattern,
3.5 mm in from the edges, board 85 × 56. Pi Zero / Zero 2 W: 58 × 23 mm pattern, 3.5 mm in from
the edges, board 65 × 30 × 1.6.
