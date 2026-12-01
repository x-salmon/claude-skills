# OpenSCAD house style and snippets

Taken from the user's `desk-cabinet/desk_drawer.scad` (the rail-clamp drawer) and generalised.
`assets/part_template.scad` is the skeleton. This file explains it and holds helpers to copy in.
Parts stay **single-file**: copy the helpers you need into the part file rather than adding a
`use <>` library, so the user can open, share or customise one file.

## Contents
- File layout, top to bottom
- Naming
- The part selector and placement
- Asserts and echoes
- Snippets
- Robustness rules

## File layout, top to bottom

1. **Header comment**: what it is, "Open in OpenSCAD -> Window -> Customizer to change the
   measurements.", the coordinate frame (what X/Y/Z mean and where 0 is), the print orientation
   and why, and the hardware list (`2x M5x20 bolt + nut ...`).
2. **Customizer groups**, each `/* [Name] */`, user-facing variables only, every one with a
   `//` line above it saying what it is and the unit. Typical groups:
   - `/* [Measure these] */` for anything taken from the user's real object. Unconfirmed values
     say `PLACEHOLDER` in their comment.
   - `/* [Size] */`, `/* [Features] */`, and so on, for design choices.
   - `/* [Output] */` for `part`, `placement`, and preview-only knobs like `preview_open`.
3. `/* [Hidden] */`: `$fn`, `eps`, printer (`bed`, `nozzle`, `min_wall`), fits, hardware, wall
   thicknesses and other internals, each with a trailing `//` comment if it isn't obvious.
4. `// ---- Derived ----`: computed sizes and positions, named for what they mean
   (`z_deck_bot`, `strip_w`, `slot_back`).
5. `assert(...)`s, then `echo(str(...))` print sizes.
6. `// ---- Helpers ----`: small geometry helpers.
7. `// ---- <Part> ----`: one module per printable part, in the assembled frame.
8. `// ---- Assembly ----`: colours, the opened/exploded preview state, translucent context ghosts.
9. The output selector.

## Naming

- snake_case. Suffixes carry meaning: `_w` width, `_l` length, `_h` height, `_t` thickness,
  `_d` diameter or depth (say which in the comment), `_r` radius, `_clr`/`fit_` clearance,
  `_af` across flats.
- Positions are `x_`/`y_`/`z_` prefixed (`z_body_bot`, `x_center`).
- Hardware: `bolt_d`, `nut_af = 8.0 + 0.3; // across flats + fit`. Keep the nominal and the fit
  visible as two numbers.

## The part selector and placement

```openscad
/* [Output] */
part = "assembly"; // [assembly, shell, drawer, jaw, knob]
placement = "print"; // [print, assembled]

module laid_out(rot = [0, 0, 0], move = [0, 0, 0]) {
    if (placement == "print") translate(move) rotate(rot) children();
    else children();
}

if (part == "assembly") assembly();
else if (part == "shell") laid_out([-90, 0, 0], [0, 0, cab_len]) shell();
else if (part == "jaw") laid_out() jaw();
```

- `export_stl.py` reads the options of the `part = ...; // [..]` line and exports every one except
  `assembly`, `all` and `exploded`. Keep that line on one line, in that format.
- Model each part **where it sits in the assembly**. `laid_out()` is the only place a print
  transform lives. Then `--placement assembled` exports the parts in place, and `check_fit.py`
  can measure the real gaps between them.
- Every print-orientation part should end with its lowest point at z = 0 (`check_part.py`
  reports INFO when it doesn't).
- `desk_drawer.scad` predates `placement` (its parts sit in local frames and the assembly moves
  them). When editing that file, keep its approach.

## Asserts and echoes

```openscad
assert(wall - groove_d >= min_wall, str("Only ", wall - groove_d, " mm of wall behind the groove"));
assert(deck_w <= bed[0], str("Shell is ", deck_w, " mm wide: too big for the bed"));
echo(str("Shell print size: ", deck_w, " x ", h, " x ", l, " mm (on its back)"));
```

Assert the things that make the part unprintable or non-functional when someone drags a
Customizer slider: walls under `min_wall`, bed size, holes breaking out of a face, negative
clearances, a slide longer than its track. Messages name the variable to change.

## Snippets

```openscad
// 2D shape in the XZ plane, extruded along +Y (profile rails, grooves, clamps)
module extrude_y(len) { rotate([90, 0, 0]) mirror([0, 0, 1]) linear_extrude(len) children(); }

// 2D shape in the YZ plane, extruded along +X
module extrude_x(len) { rotate([90, 0, 90]) linear_extrude(len) children(); }

// Box with rounded vertical edges, sitting on z = 0
module rounded_block(w, l, h, r) {
    linear_extrude(h) offset(r = r) offset(delta = -r) square([w, l]);
}

// Box with 45° chamfered bottom edges (no elephant's foot, no bottom-edge overhang)
module chamfered_block(size, c) {
    hull() {
        translate([c, c, 0]) cube([size.x - 2 * c, size.y - 2 * c, eps]);
        translate([0, 0, c]) cube([size.x, size.y, size.z - c]);
    }
}

// Hex nut trap along Z, af across flats (already including fit)
module nut_trap(af, t) { cylinder(d = af / cos(30), h = t, $fn = 6); }

// Countersunk screw hole pointing down from z = 0 (the surface), 90° head
module countersink(shank_d, head_d, depth) {
    translate([0, 0, -depth]) cylinder(d = shank_d, h = depth + eps);
    translate([0, 0, -head_d / 2]) cylinder(d1 = 0, d2 = head_d, h = head_d / 2 + eps);
    cylinder(d = head_d, h = 10);  // clears anything above the surface
}

// Keyhole slot for hanging on a screw head: head_d hole, slot up toward +Y
module keyhole(head_d, shank_d, slot_l, depth) {
    cylinder(d = head_d, h = depth);
    translate([-shank_d / 2, 0, 0]) cube([shank_d, slot_l, depth]);
}

// Horizontal hole along X that prints without sagging
module teardrop_x(d, len) {
    rotate([0, 90, 0]) linear_extrude(len, center = true)
        rotate(90) union() { circle(d = d); rotate(45) square(d / 2); }
}
```

Keyholes in a part printed lying down need the head-clearance pocket behind the slot, which
makes a flat ceiling. Keep that bridge under ~10 mm, or print the part standing.

## Robustness rules

- Every `difference()` cutter extends at least `eps` past the faces it opens through, and every
  union overlaps by `eps`. Coincident faces make non-manifold STLs (`check_part.py` FAIL "not a
  closed solid") and flickering previews.
- Give asserts real margin. Decimal arithmetic isn't exact (`2.4 - 0.6 - 0.6 < 1.2`).
- `$fn = 48-64` globally. Use `$fn = 6` on purpose for nut hexagons, and `$fn = 96` for big
  visible arcs. Don't use `$fa`/`$fs` tricks unless the file already does.
- Fonts: `"Liberation Sans:style=Bold"` ships with OpenSCAD. Other fonts must be installed.
- `-D` overrides, from the scripts or a terminal, need quoted strings (`part="lid"`). The scripts
  add the quotes.
- Keep files 2021.01-compatible (the GUI install) even when the scripts run a newer snapshot: no
  `roof()`, `textmetrics()`, `object()` or other post-2021 features.
