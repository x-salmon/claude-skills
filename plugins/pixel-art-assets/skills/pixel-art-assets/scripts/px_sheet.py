"""sheet: pack frames into a sprite sheet + JSON atlas, unpack, animated previews."""
import json
import math
from pathlib import Path

from PIL import Image

from px_common import (PixelError, flat, TRANSPARENT, bbox_opaque, load_image, next_pow2, save_png,
                       upscale)

DEFAULT_DURATION = 100


def _place_grid(sizes, cols, padding):
    cw = max(w for w, h in sizes) + padding
    ch = max(h for w, h in sizes) + padding
    rects = [((i % cols) * cw + padding, (i // cols) * ch + padding) for i in range(len(sizes))]
    rows = math.ceil(len(sizes) / cols)
    return rects, cols * cw + padding, rows * ch + padding


def _place_tight(sizes, max_width, padding):
    x = y = padding
    row_h = 0
    rects, used_w = [], 0
    for w, h in sizes:
        if x + w + padding > max_width and x > padding:
            x, y, row_h = padding, y + row_h + padding, 0
        rects.append((x, y))
        x += w + padding
        used_w = max(used_w, x)
        row_h = max(row_h, h)
    return rects, used_w, y + row_h + padding


def pack(frames, names=None, durations=None, mode="grid", cols=None, padding=0,
         trim=False, pot=False, max_width=None, sheet_name="sheet.png"):
    """frames: list of RGBA images. Returns (sheet image, atlas dict)."""
    if not frames:
        raise PixelError("no frames to pack")
    n = len(frames)
    names = names or ["frame_%02d" % i for i in range(n)]
    durations = durations or [DEFAULT_DURATION] * n
    if len(durations) != n or len(names) != n:
        raise PixelError("names/durations must match the number of frames")
    offsets, src_sizes, imgs = [], [], []
    for im in frames:
        src_sizes.append(im.size)
        if trim and bbox_opaque(im):
            box = bbox_opaque(im)
            offsets.append((box[0], box[1]))
            imgs.append(im.crop(box))
        else:
            offsets.append((0, 0))
            imgs.append(im)
    sizes = [im.size for im in imgs]
    if mode == "grid":
        c = cols or math.ceil(math.sqrt(n))
        rects, W, H = _place_grid(sizes, max(1, min(c, n)), padding)
    elif mode == "tight":
        total = sum((w + padding) * (h + padding) for w, h in sizes)
        width = max_width or max(max(w for w, h in sizes) + 2 * padding,
                                 int(math.sqrt(total) * 1.2) + 1)
        rects, W, H = _place_tight(sizes, width, padding)
    else:
        raise PixelError("mode must be grid or tight")
    if pot:
        W, H = next_pow2(W), next_pow2(H)
    sheet = Image.new("RGBA", (W, H), TRANSPARENT)
    atlas_frames = []
    for im, (x, y), name, dur, off, src in zip(imgs, rects, names, durations, offsets, src_sizes):
        sheet.paste(im, (x, y))
        atlas_frames.append({"name": name, "x": x, "y": y, "w": im.width, "h": im.height,
                             "duration": dur, "trimmed": bool(trim),
                             "offset": {"x": off[0], "y": off[1]},
                             "source_size": {"w": src[0], "h": src[1]}})
    atlas = {"image": sheet_name, "size": {"w": W, "h": H}, "layout": mode,
             "padding": padding, "frames": atlas_frames}
    return sheet, atlas


def unpack(sheet, atlas=None, cell=None, restore_size=True):
    """Return list of (name, image, duration). Use an atlas dict or cell=(w, h)."""
    if atlas:
        out = []
        for f in atlas["frames"]:
            crop = sheet.crop((f["x"], f["y"], f["x"] + f["w"], f["y"] + f["h"]))
            src = f.get("source_size")
            if restore_size and f.get("trimmed") and src:
                canvas = Image.new("RGBA", (src["w"], src["h"]), TRANSPARENT)
                canvas.paste(crop, (f["offset"]["x"], f["offset"]["y"]))
                crop = canvas
            out.append((f["name"], crop, f.get("duration", DEFAULT_DURATION)))
        return out
    if not cell:
        raise PixelError("unpack needs an atlas or a cell size (WxH)")
    cw, ch = cell
    if sheet.width % cw or sheet.height % ch:
        raise PixelError("sheet %dx%d is not a multiple of cell %dx%d"
                         % (sheet.width, sheet.height, cw, ch))
    out = []
    for r in range(sheet.height // ch):
        for c in range(sheet.width // cw):
            out.append(("frame_%02d" % len(out),
                        sheet.crop((c * cw, r * ch, (c + 1) * cw, (r + 1) * ch)), DEFAULT_DURATION))
    return out


def save_atlas(atlas, path):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(atlas, indent=2) + "\n", encoding="utf-8", newline="\n")
    return p


def load_atlas(path):
    p = Path(path)
    if not p.is_file():
        raise PixelError("no such atlas: %s" % path)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        data["frames"]
    except (ValueError, KeyError, TypeError):
        raise PixelError("%s is not a valid atlas (needs a 'frames' list)" % path)
    return data


def _gif_frame(img, colors, transparent_index=255):
    pal_index = {c: i for i, c in enumerate(colors)}
    out = Image.new("P", img.size, transparent_index)
    out.putdata([pal_index[p[:3]] if p[3] >= 128 else transparent_index for p in flat(img)])
    rgb = []
    for c in colors:
        rgb.extend(c)
    rgb.extend([0] * (768 - len(rgb)))
    out.putpalette(rgb)
    return out


def save_animation(frames, path, durations=None, scale=1, loop=0):
    """Write an animated GIF or APNG (by extension) with nearest-neighbor upscale."""
    if not frames:
        raise PixelError("no frames")
    p = Path(path)
    ext = p.suffix.lower()
    if ext not in (".gif", ".png", ".apng"):
        raise PixelError("animation output must end in .gif or .png/.apng")
    durations = durations or [DEFAULT_DURATION] * len(frames)
    if len({f.size for f in frames}) != 1:
        raise PixelError("all frames must be the same size to animate")
    ups = [upscale(f, scale) for f in frames]
    p.parent.mkdir(parents=True, exist_ok=True)
    if ext == ".gif":
        colors = sorted({px[:3] for f in ups for px in flat(f) if px[3] >= 128})
        if len(colors) > 255:
            raise PixelError("GIF supports 255 colors + transparency; got %d. "
                             "Use .png (APNG) or quantize first." % len(colors))
        gifs = [_gif_frame(f, colors) for f in ups]
        gifs[0].save(p, "GIF", save_all=True, append_images=gifs[1:], duration=durations,
                     loop=loop, transparency=255, disposal=2, optimize=False)
    else:
        ups[0].save(p, "PNG", save_all=True, append_images=ups[1:], duration=durations,
                    loop=loop, disposal=1)
    return p
