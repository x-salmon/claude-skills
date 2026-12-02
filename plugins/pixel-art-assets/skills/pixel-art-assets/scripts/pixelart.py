#!/usr/bin/env python3
"""pixelart: make and check pixel art sprites. See SKILL.md for the workflow.

  make     text grid / JSON spec -> PNG at native size + upscales
  check    audit palette, alpha, scale, canvas, bounds, orphans, outline
  fix      downscale to native grid, binary alpha, quantize, trim, canvas
  sheet    pack frames -> sheet + atlas; unpack; anim (GIF/APNG)
  preview  contact sheet on checker/light/dark backgrounds
  palette  list / show / extract / export palettes
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from px_common import PixelError, load_image, parse_size, save_png, to_hex  # noqa: E402
import px_check  # noqa: E402
import px_fix  # noqa: E402
import px_make  # noqa: E402
import px_palettes  # noqa: E402
import px_preview  # noqa: E402
import px_sheet  # noqa: E402


def cmd_make(a):
    if a.spec == "-":
        spec = px_make.load_spec(sys.stdin.read(), from_text=True)
    else:
        spec = px_make.load_spec(a.spec)
    for p in px_make.make(spec, a.out, scales=a.scales, name=a.name):
        print(p)
    return 0


def cmd_check(a):
    size = parse_size(a.size) if a.size else None
    failed, results = False, []
    for path in a.images:
        res = px_check.run_checks(
            path, palette=a.palette, max_colors=a.max_colors, size=size, pow2=a.pow2,
            square=a.square, min_padding=a.min_padding, near_dist=a.near_dist,
            orphan_size=a.orphan_size, force_scale=a.scale)
        results.append(res)
        levels = {f["level"] for f in res["findings"]}
        failed = failed or "error" in levels or (a.strict and "warn" in levels)
    if a.json:
        print(json.dumps(results if len(results) > 1 else results[0], indent=2))
    else:
        print("\n\n".join(px_check.format_report(r) for r in results))
    return 1 if failed else 0


def cmd_fix(a):
    img = load_image(a.image)
    canvas = parse_size(a.canvas) if a.canvas else None
    downscale = None
    if a.downscale:
        downscale = "auto" if a.downscale == "auto" else int(a.downscale)
    palette = px_palettes.load_palette(a.palette) if a.palette else None
    out, log = px_fix.fix_image(
        img, downscale=downscale, alpha_threshold=a.alpha_threshold, palette=palette,
        merge_near=a.merge_near, do_trim=a.trim, canvas=canvas, pot=a.pot, pad_px=a.pad,
        upscale_to=a.upscale, anchor=a.anchor)
    if not log:
        print("nothing to do: pass at least one fix option (see --help)", file=sys.stderr)
        return 2
    save_png(out, a.out)
    for line in log:
        print("  " + line)
    print("wrote %s (%dx%d)" % (a.out, out.width, out.height))
    return 0


def cmd_sheet(a):
    if a.action == "pack":
        frames = [load_image(p) for p in a.inputs]
        names = [Path(p).stem for p in a.inputs]
        durations = [a.duration] * len(frames)
        sheet, atlas = px_sheet.pack(
            frames, names, durations, mode="tight" if a.tight else "grid", cols=a.cols,
            padding=a.padding, trim=a.trim, pot=a.pot, max_width=a.max_width,
            sheet_name=Path(a.out).name)
        save_png(sheet, a.out)
        atlas_path = a.atlas or str(Path(a.out).with_suffix(".json"))
        px_sheet.save_atlas(atlas, atlas_path)
        print("wrote %s (%dx%d, %d frames) and %s" % (a.out, sheet.width, sheet.height,
                                                     len(frames), atlas_path))
        return 0
    sheet = load_image(a.inputs[0])
    atlas = px_sheet.load_atlas(a.atlas) if a.atlas else None
    cell = parse_size(a.cell) if a.cell else None
    for name, img, _dur in px_sheet.unpack(sheet, atlas, cell):
        print(save_png(img, Path(a.out) / (name + ".png")))
    return 0


def cmd_anim(a):
    if a.sheet:
        atlas = px_sheet.load_atlas(a.atlas) if a.atlas else None
        cell = parse_size(a.cell) if a.cell else None
        parts = px_sheet.unpack(load_image(a.sheet), atlas, cell)
        frames = [p[1] for p in parts]
        durations = [p[2] for p in parts] if atlas else None
    else:
        frames = [load_image(p) for p in a.inputs]
        durations = None
    if a.duration:
        durations = [a.duration] * len(frames)
    print(px_sheet.save_animation(frames, a.out, durations, scale=a.scale, loop=a.loop))
    return 0


def cmd_preview(a):
    out = px_preview.write_preview(a.images, a.out, scale=a.scale, target=a.target,
                                   grid=a.grid, cols=a.cols)
    print(out)
    return 0


def cmd_palette(a):
    if a.action == "list":
        for name in px_palettes.builtin_names():
            print("%-12s %3d colors  %s" % (name, len(px_palettes.builtin(name)),
                                             px_palettes.BUILTIN[name]["source"]))
        return 0
    if a.action == "show":
        colors = px_palettes.load_palette(a.source)
        for i, c in enumerate(colors):
            print("%3d %s" % (i, to_hex(c)))
        return 0
    if a.action == "extract":
        colors = px_palettes.extract_palette(load_image(a.source), a.max)
    else:  # export
        colors = px_palettes.load_palette(a.source)
    if a.out:
        print(px_palettes.write_palette(colors, a.out, Path(a.out).stem))
    else:
        print(px_palettes.format_palette(colors, a.format), end="")
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="pixelart", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    m = sub.add_parser("make", help="draw a sprite from a text grid or JSON spec")
    m.add_argument("spec", help="spec file (.txt or .json), or - for stdin")
    m.add_argument("--out", required=True, help="output folder")
    m.add_argument("--scales", help="e.g. 1,4,8 (overrides the spec)")
    m.add_argument("--name", help="output base name (overrides the spec)")
    m.set_defaults(fn=cmd_make)

    c = sub.add_parser("check", help="audit one or more sprites (exit 1 on errors)")
    c.add_argument("images", nargs="+")
    c.add_argument("--palette", help="built-in name or .hex/.gpl/.pal/.png file")
    c.add_argument("--max-colors", type=int)
    c.add_argument("--size", help="expected native size, e.g. 32x32")
    c.add_argument("--pow2", action="store_true", help="require power-of-two native size")
    c.add_argument("--square", action="store_true")
    c.add_argument("--min-padding", type=int, default=0)
    c.add_argument("--near-dist", type=float, default=16, help="near-duplicate distance (default 16)")
    c.add_argument("--orphan-size", type=int, default=1, help="max pixels in an orphan group")
    c.add_argument("--scale", type=int, help="force this upscale factor instead of detecting")
    c.add_argument("--strict", action="store_true", help="exit 1 on warnings too")
    c.add_argument("--json", action="store_true")
    c.set_defaults(fn=cmd_check)

    f = sub.add_parser("fix", help="repair common problems; writes a new file")
    f.add_argument("image")
    f.add_argument("--out", required=True)
    f.add_argument("--downscale", help="'auto' (detect) or an integer factor")
    f.add_argument("--alpha-threshold", type=int, help="1..255; alpha >= T becomes opaque")
    f.add_argument("--merge-near", type=float, help="merge colors within this distance")
    f.add_argument("--palette", help="quantize to this palette (nearest color, no dithering)")
    f.add_argument("--trim", action="store_true", help="crop transparent margins")
    f.add_argument("--pad", type=int, default=0, help="transparent padding on every side")
    f.add_argument("--canvas", help="pad/crop to WxH")
    f.add_argument("--pot", action="store_true", help="pad up to power-of-two size")
    f.add_argument("--anchor", default="center", choices=["center", "bottom", "topleft"])
    f.add_argument("--upscale", type=int, default=1, help="final integer upscale")
    f.set_defaults(fn=cmd_fix)

    s = sub.add_parser("sheet", help="pack frames into a sheet + atlas, or unpack one")
    s.add_argument("action", choices=["pack", "unpack"])
    s.add_argument("inputs", nargs="+", help="frames (pack) or the sheet (unpack)")
    s.add_argument("--out", required=True, help="sheet file (pack) or folder (unpack)")
    s.add_argument("--atlas", help="atlas JSON path (pack: output, default next to sheet)")
    s.add_argument("--tight", action="store_true", help="shelf-pack instead of fixed grid")
    s.add_argument("--cols", type=int)
    s.add_argument("--padding", type=int, default=0)
    s.add_argument("--trim", action="store_true", help="trim transparent margins (tight packing)")
    s.add_argument("--pot", action="store_true")
    s.add_argument("--max-width", type=int)
    s.add_argument("--duration", type=int, default=px_sheet.DEFAULT_DURATION, help="ms per frame")
    s.add_argument("--cell", help="cell WxH when unpacking without an atlas")
    s.set_defaults(fn=cmd_sheet)

    n = sub.add_parser("anim", help="animated GIF or APNG preview from frames")
    n.add_argument("inputs", nargs="*", help="frame images in order")
    n.add_argument("--out", required=True, help=".gif or .png (APNG)")
    n.add_argument("--sheet", help="use a sheet instead of frame files")
    n.add_argument("--atlas")
    n.add_argument("--cell")
    n.add_argument("--duration", type=int, help="ms per frame (default 100 or atlas)")
    n.add_argument("--scale", type=int, default=4)
    n.add_argument("--loop", type=int, default=0, help="0 = forever")
    n.set_defaults(fn=cmd_anim)

    v = sub.add_parser("preview", help="contact sheet to view with the image Read tool")
    v.add_argument("images", nargs="+")
    v.add_argument("--out", required=True)
    v.add_argument("--scale", type=int, help="fixed upscale (default: fit --target)")
    v.add_argument("--target", type=int, default=160, help="target big-tile size in px")
    v.add_argument("--grid", action="store_true", help="draw pixel grid lines")
    v.add_argument("--cols", type=int, default=1, help="images per row")
    v.set_defaults(fn=cmd_preview)

    pl = sub.add_parser("palette", help="list, show, extract or export palettes")
    pl.add_argument("action", choices=["list", "show", "extract", "export"])
    pl.add_argument("source", nargs="?", help="palette name/file (show, export) or image (extract)")
    pl.add_argument("--max", type=int, help="extract: keep the N most used colors")
    pl.add_argument("--out", help="write .hex/.gpl/.pal (default: print)")
    pl.add_argument("--format", default="hex", choices=["hex", "gpl", "pal"])
    pl.set_defaults(fn=cmd_palette)
    return p


def main(argv=None):
    a = build_parser().parse_args(argv)
    if a.cmd in ("palette",) and a.action != "list" and not a.source:
        print("error: palette %s needs a source" % a.action, file=sys.stderr)
        return 2
    if a.cmd == "anim" and not (a.inputs or a.sheet):
        print("error: give frame images or --sheet", file=sys.stderr)
        return 2
    try:
        return a.fn(a)
    except PixelError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
