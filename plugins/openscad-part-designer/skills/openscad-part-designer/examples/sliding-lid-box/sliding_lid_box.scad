// Sliding-lid parts box: a tray with optional dividers and a lid that slides in from the
// front along dovetail grooves, so it can't lift off when closed.
// Open in OpenSCAD -> Window -> Customizer to change the measurements.
//
// Coordinates (assembled):
//   X = across the box, 0 at the outer left wall
//   Y = along the lid's travel, 0 at the front (the open end the lid enters), + toward the back
//   Z = up, 0 on the bed
// Print orientation: both parts print the way they sit. The groove's ceiling leans 25 deg from
// vertical and the lid's edges lean inward going up, so neither needs support.
// Hardware: none

/* [Inside size] */
// Usable inside width, across the box (mm)
inner_w = 50;
// Usable inside length, along the lid's travel (mm)
inner_l = 80;
// Usable inside height, floor to the underside of the lid (mm)
inner_h = 30;
// Number of dividers across the length (0 for one open compartment)
dividers = 2;

/* [Lid] */
// Text debossed into the lid ("" for none)
label = "M3";
// Label height (mm)
label_size = 9;

/* [Output] */
part = "assembly"; // [assembly, box, lid]
// print = each part laid on the bed for slicing; assembled = where it sits in use (fit checks)
placement = "print"; // [print, assembled]
// How far the lid is pulled out in the assembly view (mm)
preview_open = 35;

/* [Hidden] */
$fn = 64;
eps = 0.01;

// Printer + process: Elegoo Neptune 4 Max, 0.4 mm nozzle
bed = [420, 420, 480];
nozzle = 0.4;
min_wall = 3 * nozzle;

// Fits, per side (mm)
fit_slide = 0.3;

// Box
wall = 3;              // side walls: rail_d of groove + at least min_wall behind it
floor_t = 2;
corner_r = 3;          // outside vertical corners
divider_t = 1.6;
divider_drop = 2;      // dividers stop this far below the lid, so it slides freely

// Lid and groove
lid_t = 2.6;           // groove height; the lid is this minus 2 x fit_slide
rail_d = 1.2;          // how far the groove cuts into each wall at its widest (bottom)
grip_n = 3;            // finger grooves across the lid near the front
grip_w = 1.6;
grip_d = 0.5;
grip_pitch = 4;
label_d = 0.6;         // deboss depth

// ---- Derived ----
outer_w = inner_w + 2 * wall;
outer_l = inner_l + 2 * wall;
z_lid_bot = floor_t + inner_h;
outer_h = z_lid_bot + lid_t;
slot_back = outer_l - wall + rail_d;           // the groove runs into the back wall too
lid_len = slot_back - fit_slide;
lid_thick = lid_t - 2 * fit_slide;
groove_lean = atan(rail_d / lid_t);             // degrees from vertical

assert(wall - rail_d >= min_wall, str("Only ", wall - rail_d, " mm of wall behind the groove; raise wall or lower rail_d"));
assert(lid_thick - max(grip_d, label_d) >= min_wall, "Lid too thin under the grips or the label");
assert(groove_lean <= 45, str("Groove ceiling leans ", groove_lean, " deg: steeper than 45 needs support"));
assert(outer_w <= bed[0] && outer_l <= bed[1] && outer_h <= bed[2], "Box does not fit the bed");
assert(dividers >= 0 && dividers == floor(dividers), "dividers must be a whole number");

echo(str("Box print size: ", outer_w, " x ", outer_l, " x ", outer_h, " mm"));
echo(str("Lid print size: ", outer_w - 2 * wall + 2 * rail_d - 2 * fit_slide, " x ", lid_len, " x ", lid_thick, " mm"));
echo(str("Groove ceiling leans ", groove_lean, " deg from vertical"));

// ---- Helpers ----
module laid_out(rot = [0, 0, 0], move = [0, 0, 0]) {
    if (placement == "print") translate(move) rotate(rot) children();
    else children();
}

// 2D shape in the XZ plane, extruded along +Y
module extrude_y(len) {
    rotate([90, 0, 0]) mirror([0, 0, 1]) linear_extrude(len) children();
}

// Cross-section of the dovetail groove (XZ): widest at the bottom, so the lid can't lift
module groove_profile() {
    polygon([
        [wall - rail_d, z_lid_bot], [outer_w - wall + rail_d, z_lid_bot],
        [outer_w - wall, outer_h], [wall, outer_h]
    ]);
}

module rounded_block(w, l, h, r) {
    linear_extrude(h) offset(r = r) offset(delta = -r) square([w, l]);
}

// ---- Parts (assembled frame) ----
module box() {
    difference() {
        rounded_block(outer_w, outer_l, outer_h, corner_r);
        translate([wall, wall, floor_t]) cube([inner_w, inner_l, inner_h + eps]);
        // Groove, open at the front: it also cuts the front wall down to the lid's
        // underside so the lid slides in over it. The strip above clears the lid's path.
        translate([0, -eps, 0]) extrude_y(slot_back + eps) {
            groove_profile();
            translate([wall, outer_h - eps]) square([inner_w, 1]);
        }
    }
    divider_pitch = inner_l / (dividers + 1);
    for (i = [1 : 1 : dividers])
        translate([wall - eps, wall + i * divider_pitch - divider_t / 2, floor_t - eps])
            cube([inner_w + 2 * eps, divider_t, inner_h - divider_drop + eps]);
}

module lid() {
    difference() {
        extrude_y(lid_len) offset(delta = -fit_slide) groove_profile();
        for (i = [0 : grip_n - 1])
            translate([wall, 4 + i * grip_pitch, outer_h - fit_slide - grip_d])
                cube([inner_w, grip_w, grip_d + 1]);
        if (label != "")
            translate([outer_w / 2, lid_len * 0.58, outer_h - fit_slide - label_d])
                linear_extrude(label_d + 1)
                    text(label, size = label_size, halign = "center", valign = "center",
                         font = "Liberation Sans:style=Bold");
    }
}

// ---- Assembly ----
module assembly() {
    color("steelblue") box();
    color("orange") translate([0, -preview_open, 0]) lid();
}

// ---- Output ----
if (part == "assembly") assembly();
else if (part == "box") laid_out() box();
else if (part == "lid") laid_out(move = [0, 0, -(z_lid_bot + fit_slide)]) lid();
