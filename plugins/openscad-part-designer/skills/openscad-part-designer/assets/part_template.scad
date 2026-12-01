// <Part name>: <one line on what it is and what it attaches to>.
// Open in OpenSCAD -> Window -> Customizer to change the measurements.
//
// Coordinates (assembled):
//   X = <direction and where 0 is>
//   Y = <direction and where 0 is>
//   Z = <direction and where 0 is>
// Print orientation: <which face goes on the bed, and why (overhangs, layer strength)>
// Hardware: <bolts, nuts, inserts, magnets... or "none">

/* [Measure these] */
// <What it is and where to measure it> (mm). PLACEHOLDER until measured.
mating_w = 25;

/* [Size] */
// <What it controls> (mm)
body_l = 60;
// <What it controls> (mm)
body_h = 20;

/* [Output] */
part = "assembly"; // [assembly, body, cap]
// print = each part laid on the bed for slicing; assembled = where it sits in use (fit checks)
placement = "print"; // [print, assembled]

/* [Hidden] */
$fn = 64;
eps = 0.01;          // overlap for unions/differences, so faces never coincide

// Printer + process: Elegoo Neptune 4 Max, 0.4 mm nozzle
bed = [420, 420, 480];
nozzle = 0.4;
layer_h = 0.2;
min_wall = 3 * nozzle;   // three perimeters

// Fits, per side (mm). Measured on this printer, not universal; see references/printability.md
fit_press = 0.1;     // stays put without glue
fit_slide = 0.3;     // slides by hand
fit_free = 0.5;      // turns or drops in freely
elephant = 0.4;      // chamfer on bed edges that touch another part

// Hardware (nominal + fit)
m3_clear = 3.4;
m3_nut_af = 5.5 + 0.3;
m3_nut_t = 2.4 + 0.4;

// Walls
wall = 2.4;

// ---- Derived ----
body_w = mating_w + 2 * fit_slide + 2 * wall;

// ---- Checks ----
assert(wall >= min_wall, str("wall ", wall, " mm is under the ", min_wall, " mm minimum"));
assert(body_w <= bed[0] && body_l <= bed[1], str("Body is ", body_w, " x ", body_l, " mm: too big for the bed"));

echo(str("Body print size: ", body_w, " x ", body_l, " x ", body_h, " mm"));

// ---- Helpers ----
// Parts are modeled where they sit when assembled. With placement = "print", laid_out()
// turns and moves each one onto the bed in its print orientation.
module laid_out(rot = [0, 0, 0], move = [0, 0, 0]) {
    if (placement == "print") translate(move) rotate(rot) children();
    else children();
}

// ---- Parts (assembled frame) ----
module body() {
    difference() {
        cube([body_w, body_l, body_h]);
        translate([wall, wall, wall]) cube([body_w - 2 * wall, body_l - 2 * wall, body_h]);
    }
}

module cap() {
    translate([0, 0, body_h]) cube([body_w, body_l, wall]);
}

// ---- Assembly ----
module assembly() {
    color("steelblue") body();
    color("orange") cap();
    // Context ghost (the thing it mounts to), never exported
    color("black", 0.3) translate([wall + fit_slide, -10, wall]) cube([mating_w, body_l + 20, 5]);
}

// ---- Output ----
if (part == "assembly") assembly();
else if (part == "body") laid_out() body();
else if (part == "cap") laid_out([180, 0, 0], [0, body_l, body_h + wall]) cap();
