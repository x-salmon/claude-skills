"""Shared helpers: colors, image IO, scale detection, nearest-neighbor resize."""
import math
import re
from collections import Counter
from pathlib import Path

from PIL import Image

MAX_SCALE = 64
TRANSPARENT = (0, 0, 0, 0)


class PixelError(Exception):
    """A user-facing error (bad spec, bad file, bad option)."""


def parse_color(text):
    """'#rgb', '#rrggbb', '#rrggbbaa' (the # is optional) -> (r, g, b, a)."""
    s = str(text).strip().lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]+", s) or len(s) not in (3, 6, 8):
        raise PixelError("bad color %r (use #rgb, #rrggbb or #rrggbbaa)" % text)
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    vals = [int(s[i:i + 2], 16) for i in range(0, len(s), 2)]
    if len(vals) == 3:
        vals.append(255)
    return tuple(vals)


def to_hex(color):
    return "#%02x%02x%02x" % tuple(color[:3])


def flat(img):
    """All pixels as a flat sequence (works across Pillow versions)."""
    getter = getattr(img, "get_flattened_data", None) or img.getdata
    return getter()


def load_image(path):
    p = Path(path)
    if not p.is_file():
        raise PixelError("no such image: %s" % path)
    try:
        with Image.open(p) as im:
            return im.convert("RGBA")
    except OSError as exc:
        raise PixelError("cannot read image %s: %s" % (path, exc))


def save_png(img, path):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    img.save(p, "PNG")
    return p


def upscale(img, k):
    if k < 1 or k > MAX_SCALE:
        raise PixelError("scale must be between 1 and %d" % MAX_SCALE)
    if k == 1:
        return img.copy()
    return img.resize((img.width * k, img.height * k), Image.NEAREST)


def parse_scales(text):
    try:
        vals = [int(v) for v in str(text).replace(" ", "").split(",") if v]
    except ValueError:
        raise PixelError("bad scales %r (use e.g. 1,4,8)" % text)
    if not vals or any(v < 1 or v > MAX_SCALE for v in vals):
        raise PixelError("scales must be integers 1..%d" % MAX_SCALE)
    return sorted(set(vals))


def parse_size(text):
    m = re.fullmatch(r"(\d+)\s*[xX,]\s*(\d+)", str(text).strip())
    if not m:
        raise PixelError("bad size %r (use WxH, e.g. 32x32)" % text)
    w, h = int(m.group(1)), int(m.group(2))
    if w < 1 or h < 1:
        raise PixelError("size must be positive")
    return w, h


def is_pow2(n):
    return n > 0 and (n & (n - 1)) == 0


def next_pow2(n):
    return 1 if n <= 1 else 1 << (n - 1).bit_length()


def pixels(img):
    """Row-major list of rows of RGBA tuples."""
    w, h = img.size
    data = list(flat(img))
    return [data[y * w:(y + 1) * w] for y in range(h)]


def image_from_rows(rows):
    h = len(rows)
    w = len(rows[0]) if h else 0
    img = Image.new("RGBA", (w, h), TRANSPARENT)
    img.putdata([p for row in rows for p in row])
    return img


def used_colors(img, opaque_only=True):
    """Counter of (r,g,b) over pixels (alpha > 0 when opaque_only)."""
    cnt = Counter()
    for r, g, b, a in flat(img):
        if a > 0 or not opaque_only:
            cnt[(r, g, b)] += 1
    return cnt


def color_distance(a, b):
    """Weighted RGB distance ('redmean'), roughly perceptual, 0..~765."""
    rm = (a[0] + b[0]) / 2.0
    dr, dg, db = a[0] - b[0], a[1] - b[1], a[2] - b[2]
    return math.sqrt((2 + rm / 256.0) * dr * dr + 4 * dg * dg
                     + (2 + (255 - rm) / 256.0) * db * db)


def euclid(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a[:3], b[:3])))


def _runs(seq):
    out, n = [], 1
    for i in range(1, len(seq)):
        if seq[i] == seq[i - 1]:
            n += 1
        else:
            out.append(n)
            n = 1
    out.append(n)
    return out


def _gcd_all(values):
    g = 0
    for v in values:
        g = math.gcd(g, v)
    return g


def detect_scale(img):
    """Detect a uniform integer upscale.

    Returns dict: kx, ky (largest block size per axis, 1 = native),
    clean (kx == ky), irregular (looks upscaled but runs are not an integer
    multiple, e.g. 3,4,3,4), run_counts (Counter of horizontal run lengths).
    """
    rows = pixels(img)
    w, h = img.size
    hruns, vruns = [], []
    for row in rows:
        hruns.extend(_runs(row))
    for x in range(w):
        vruns.extend(_runs([rows[y][x] for y in range(h)]))
    if len(set(p for row in rows for p in row)) <= 1:
        return {"kx": 1, "ky": 1, "clean": True, "irregular": False,
                "run_counts": Counter()}
    kx, ky = _gcd_all(hruns), _gcd_all(vruns)
    irregular = False
    for axis_k, runs in ((kx, hruns), (ky, vruns)):
        if axis_k == 1 and len(runs) > 8:
            ones = sum(1 for r in runs if r == 1) / float(len(runs))
            ordered = sorted(runs)
            median = ordered[len(ordered) // 2]
            if ones < 0.2 and median >= 3:
                irregular = True
    return {"kx": kx, "ky": ky, "clean": kx == ky, "irregular": irregular,
            "run_counts": Counter(hruns)}


def downscale_blocks(img, kx, ky=None):
    """Snap to a grid of kx-by-ky blocks, taking the most common pixel of each
    block. Trailing partial blocks are dropped. Returns (image, impure) where
    impure is the fraction of blocks that were not a single color."""
    ky = ky or kx
    w, h = img.size
    nw, nh = w // kx, h // ky
    if nw < 1 or nh < 1:
        raise PixelError("downscale factor %dx%d larger than the image" % (kx, ky))
    rows = pixels(img)
    out = Image.new("RGBA", (nw, nh), TRANSPARENT)
    px = out.load()
    impure = 0
    for by in range(nh):
        for bx in range(nw):
            cnt = Counter()
            for y in range(by * ky, by * ky + ky):
                for x in range(bx * kx, bx * kx + kx):
                    p = rows[y][x]
                    cnt[p if p[3] > 0 else TRANSPARENT] += 1
            if len(cnt) > 1:
                impure += 1
            px[bx, by] = cnt.most_common(1)[0][0]
    return out, impure / float(nw * nh)


def bbox_opaque(img):
    """(x0, y0, x1, y1) exclusive box of pixels with alpha > 0, or None."""
    return img.getchannel("A").point(lambda a: 255 if a > 0 else 0).getbbox()
