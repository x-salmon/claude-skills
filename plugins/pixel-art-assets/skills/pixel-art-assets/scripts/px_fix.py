"""fix: normalise a sprite (downscale to native grid, alpha, palette, trim, canvas)."""
from collections import Counter

from PIL import Image

from px_common import (PixelError, flat, TRANSPARENT, bbox_opaque, color_distance, detect_scale,
                       downscale_blocks, euclid, is_pow2, load_image, next_pow2, upscale)
from px_palettes import load_palette


def binary_alpha(img, threshold=128):
    """Alpha >= threshold becomes opaque, everything else fully transparent."""
    if not 1 <= threshold <= 255:
        raise PixelError("alpha threshold must be 1..255")
    out = img.copy()
    px = out.load()
    for y in range(out.height):
        for x in range(out.width):
            r, g, b, a = px[x, y]
            px[x, y] = (r, g, b, 255) if a >= threshold else TRANSPARENT
    return out


def quantize(img, palette):
    """Snap every opaque pixel to the nearest palette color (no dithering)."""
    pal = [tuple(c[:3]) for c in palette]
    cache = {}
    out = img.copy()
    px = out.load()
    for y in range(out.height):
        for x in range(out.width):
            r, g, b, a = px[x, y]
            if a == 0:
                continue
            key = (r, g, b)
            if key not in cache:
                cache[key] = min(pal, key=lambda p: color_distance(p, key))
            px[x, y] = cache[key] + (a,)
    return out


def merge_near_colors(img, near_dist):
    """Replace colors within near_dist of a more frequent color by that color."""
    cnt = Counter((r, g, b) for r, g, b, a in flat(img) if a > 0)
    keep, mapping = [], {}
    for color, _ in cnt.most_common():
        target = next((k for k in keep if euclid(k, color) <= near_dist), None)
        if target is None:
            keep.append(color)
        else:
            mapping[color] = target
    out = img.copy()
    px = out.load()
    for y in range(out.height):
        for x in range(out.width):
            r, g, b, a = px[x, y]
            if a > 0 and (r, g, b) in mapping:
                px[x, y] = mapping[(r, g, b)] + (a,)
    return out, len(mapping)


def trim(img):
    box = bbox_opaque(img)
    if box is None:
        raise PixelError("cannot trim a fully transparent image")
    return img.crop(box)


def resize_canvas(img, size, anchor="center"):
    """Pad with transparency or crop to exactly size (w, h).
    anchor: center, bottom (centered horizontally, feet on the floor) or topleft."""
    w, h = size
    if anchor == "topleft":
        ox, oy = 0, 0
    elif anchor == "bottom":
        ox, oy = (w - img.width) // 2, h - img.height
    elif anchor == "center":
        ox, oy = (w - img.width) // 2, (h - img.height) // 2
    else:
        raise PixelError("anchor must be center, bottom or topleft")
    out = Image.new("RGBA", (w, h), TRANSPARENT)
    out.paste(img, (ox, oy))
    return out


def pad(img, amount):
    return resize_canvas(img, (img.width + 2 * amount, img.height + 2 * amount), "center")


def snap_to_native(img, scale="auto"):
    """Downscale to the native pixel grid. Returns (image, factor_used, impure_fraction)."""
    if scale == "auto":
        det = detect_scale(img)
        kx, ky = det["kx"], det["ky"]
        if kx == 1 and ky == 1:
            return img, (1, 1), 0.0
    else:
        kx = ky = int(scale)
        if kx < 1:
            raise PixelError("downscale factor must be >= 1")
    out, impure = downscale_blocks(img, kx, ky)
    return out, (kx, ky), impure


def fix_image(img, downscale=None, alpha_threshold=None, palette=None, merge_near=None,
              do_trim=False, canvas=None, pot=False, pad_px=0, upscale_to=1,
              anchor="center"):
    """Apply fixes in a fixed order. Returns (image, list of log lines)."""
    log = []
    if downscale:
        img, (kx, ky), impure = snap_to_native(img, downscale)
        log.append("downscale %dx%d -> image %dx%d%s" % (
            kx, ky, img.width, img.height,
            " (%.0f%% of blocks were not a single color: source was blurred or irregular)"
            % (impure * 100) if impure > 0 else ""))
    if alpha_threshold:
        before = sum(1 for p in flat(img) if 0 < p[3] < 255)
        img = binary_alpha(img, alpha_threshold)
        log.append("alpha threshold %d (%d semi-transparent pixels resolved)" % (alpha_threshold, before))
    if merge_near:
        img, n = merge_near_colors(img, merge_near)
        log.append("merged %d near-duplicate color(s)" % n)
    if palette:
        before = len({p[:3] for p in flat(img) if p[3] > 0})
        img = quantize(img, palette)
        after = len({p[:3] for p in flat(img) if p[3] > 0})
        log.append("quantized to palette (%d -> %d colors)" % (before, after))
    if do_trim:
        img = trim(img)
        log.append("trimmed to %dx%d" % img.size)
    if pad_px:
        img = pad(img, pad_px)
        log.append("padded %d px" % pad_px)
    if canvas:
        img = resize_canvas(img, canvas, anchor)
        log.append("canvas %dx%d (%s)" % (canvas[0], canvas[1], anchor))
    if pot and not (is_pow2(img.width) and is_pow2(img.height)):
        img = resize_canvas(img, (next_pow2(img.width), next_pow2(img.height)), anchor)
        log.append("padded to power of two %dx%d" % img.size)
    if upscale_to and upscale_to > 1:
        img = upscale(img, upscale_to)
        log.append("upscaled %dx -> %dx%d" % (upscale_to, img.width, img.height))
    return img, log


def fix_file(src, dst, **kwargs):
    img = load_image(src)
    if kwargs.get("palette") and isinstance(kwargs["palette"], str):
        kwargs["palette"] = load_palette(kwargs["palette"])
    out, log = fix_image(img, **kwargs)
    return out, log
