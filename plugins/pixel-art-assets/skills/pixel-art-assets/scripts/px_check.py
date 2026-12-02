"""check: audit a sprite for palette, edge, scale, canvas and outline problems."""
from collections import Counter, deque

from px_common import (bbox_opaque, detect_scale, downscale_blocks,
                       euclid, is_pow2, load_image, pixels, to_hex, used_colors)
from px_palettes import load_palette

MAX_COORDS = 12
ERROR, WARN, INFO = "error", "warn", "info"


def _f(level, code, message, pixels_=None):
    return {"level": level, "code": code, "message": message,
            "pixels": [list(p) for p in (pixels_ or [])[:MAX_COORDS]],
            "pixel_count": len(pixels_ or [])}


def _coords(pts):
    shown = ", ".join("(%d,%d)" % tuple(p) for p in pts[:MAX_COORDS])
    return shown + (" ... +%d more" % (len(pts) - MAX_COORDS) if len(pts) > MAX_COORDS else "")


def native_view(img, force_scale=None):
    """Return (native image, info dict). Downscales if an integer upscale is found."""
    det = detect_scale(img)
    info = {"detected": [det["kx"], det["ky"]], "irregular": det["irregular"],
            "scale": [1, 1], "input_size": list(img.size)}
    if force_scale:
        kx = ky = force_scale
    elif det["kx"] > 1 or det["ky"] > 1:
        kx, ky = det["kx"], det["ky"]
    else:
        return img, info
    native, _ = downscale_blocks(img, kx, ky)
    info["scale"] = [kx, ky]
    return native, info


def check_scale(det_info):
    out = []
    kx, ky = det_info["detected"]
    w, h = det_info["input_size"]
    if det_info["irregular"]:
        out.append(_f(ERROR, "scale-irregular",
                      "Looks upscaled but not by a whole number (runs of equal pixels "
                      "have no common factor, e.g. 3,4,3,4). Re-export from the native "
                      "grid or run `fix --downscale N`."))
    elif kx != ky:
        out.append(_f(ERROR, "scale-nonsquare",
                      "Pixels are %dx%d, not square. Mixed horizontal/vertical scale."
                      % (kx, ky)))
    elif kx > 1:
        out.append(_f(INFO, "scale-detected",
                      "Clean %dx upscale of a %dx%d native sprite (image is %dx%d)."
                      % (kx, w // kx, h // ky, w, h)))
    else:
        out.append(_f(INFO, "scale-native", "Native scale (1 image pixel = 1 art pixel)."))
    return out


def check_colors(native, max_colors=None):
    cnt = used_colors(native)
    out = [_f(INFO, "color-count", "%d distinct opaque colors." % len(cnt))]
    if max_colors and len(cnt) > max_colors:
        out.append(_f(ERROR, "too-many-colors",
                      "%d colors, limit is %d." % (len(cnt), max_colors)))
    return out


def check_palette(native, palette_spec):
    palette = {tuple(c[:3]) for c in load_palette(palette_spec)}
    bad = {}
    for y, row in enumerate(pixels(native)):
        for x, (r, g, b, a) in enumerate(row):
            if a > 0 and (r, g, b) not in palette:
                bad.setdefault((r, g, b), []).append((x, y))
    if not bad:
        return [_f(INFO, "palette-ok", "All opaque pixels are in palette %s (%d colors)."
                   % (palette_spec, len(palette)))]
    out = []
    for color, pts in sorted(bad.items(), key=lambda kv: -len(kv[1])):
        nearest = min(palette, key=lambda p: euclid(p, color))
        out.append(_f(ERROR, "off-palette",
                      "%s x%d is not in the palette (nearest %s) at %s"
                      % (to_hex(color), len(pts), to_hex(nearest), _coords(pts)), pts))
    return out


def check_alpha(native):
    semi = [(x, y) for y, row in enumerate(pixels(native))
            for x, p in enumerate(row) if 0 < p[3] < 255]
    if not semi:
        return [_f(INFO, "alpha-binary", "Alpha is binary (no semi-transparent pixels).")]
    return [_f(WARN, "alpha-fringe",
               "%d semi-transparent pixels (anti-aliased or blurred edge) at %s. "
               "Fix with `fix --alpha-threshold`." % (len(semi), _coords(semi)), semi)]


def check_near_duplicates(native, near_dist=16):
    cnt = used_colors(native)
    colors = sorted(cnt, key=lambda c: -cnt[c])
    rows = pixels(native)
    out, seen = [], 0
    for i, a in enumerate(colors):
        for b in colors[i + 1:]:
            d = euclid(a, b)
            if 0 < d <= near_dist:
                seen += 1
                if seen > 20:
                    break
                pts = [(x, y) for y, row in enumerate(rows) for x, p in enumerate(row)
                       if p[3] > 0 and p[:3] == b]
                out.append(_f(WARN, "near-duplicate",
                              "%s (x%d) and %s (x%d) differ by only %.0f; probably one "
                              "color drawn twice. Rarer one at %s"
                              % (to_hex(a), cnt[a], to_hex(b), cnt[b], d, _coords(pts)), pts))
    return out


def check_canvas(img, native, size=None, pow2=False, square=False):
    out = []
    w, h = native.size
    if size and (w, h) != tuple(size):
        out.append(_f(ERROR, "canvas-size", "Native canvas is %dx%d, expected %dx%d."
                      % (w, h, size[0], size[1])))
    if pow2 and not (is_pow2(w) and is_pow2(h)):
        out.append(_f(ERROR, "canvas-pow2", "Native canvas %dx%d is not a power of two." % (w, h)))
    elif not (is_pow2(w) and is_pow2(h)):
        out.append(_f(INFO, "canvas-npot", "Native canvas %dx%d is not a power of two "
                      "(fine for most engines, matters for some mobile/atlas targets)." % (w, h)))
    if square and w != h:
        out.append(_f(ERROR, "canvas-square", "Native canvas %dx%d is not square." % (w, h)))
    if not out:
        out.append(_f(INFO, "canvas-ok", "Native canvas %dx%d." % (w, h)))
    return out


def check_bounds(native, min_padding=0):
    box = bbox_opaque(native)
    w, h = native.size
    if box is None:
        return [_f(ERROR, "empty", "Image is fully transparent.")]
    x0, y0, x1, y1 = box
    pad = {"left": x0, "top": y0, "right": w - x1, "bottom": h - y1}
    out = [_f(INFO, "bounds", "Sprite box x=%d..%d y=%d..%d (%dx%d); padding L%d T%d R%d B%d."
              % (x0, x1 - 1, y0, y1 - 1, x1 - x0, y1 - y0, pad["left"], pad["top"],
                 pad["right"], pad["bottom"]))]
    tight = [side for side, v in pad.items() if v < min_padding]
    if tight:
        out.append(_f(WARN, "padding", "Padding below %d px on: %s." % (min_padding, ", ".join(tight))))
    if (x1 - x0) * (y1 - y0) * 4 < w * h:
        out.append(_f(WARN, "mostly-empty", "Sprite covers under 25%% of the canvas "
                      "(%dx%d of %dx%d). Consider `fix --trim` or a smaller canvas."
                      % (x1 - x0, y1 - y0, w, h)))
    return out


def _components(native):
    rows = pixels(native)
    h, w = len(rows), len(rows[0])
    seen, comps = set(), []
    for y in range(h):
        for x in range(w):
            if rows[y][x][3] == 0 or (x, y) in seen:
                continue
            comp, q = [], deque([(x, y)])
            seen.add((x, y))
            while q:
                cx, cy = q.popleft()
                comp.append((cx, cy))
                for dy in (-1, 0, 1):
                    for dx in (-1, 0, 1):
                        nx, ny = cx + dx, cy + dy
                        if (0 <= nx < w and 0 <= ny < h and (nx, ny) not in seen
                                and rows[ny][nx][3] > 0):
                            seen.add((nx, ny))
                            q.append((nx, ny))
            comps.append(comp)
    return comps


def check_orphans(native, orphan_size=1):
    comps = _components(native)
    if len(comps) < 2:
        return []
    biggest = max(len(c) for c in comps)
    orphans = [p for c in comps if len(c) <= orphan_size and len(c) < biggest for p in c]
    if not orphans:
        return []
    return [_f(WARN, "orphan-pixels", "%d stray pixel(s) detached from the sprite (8-neighbour "
               "connectivity, groups of <=%d px) at %s. Delete them or connect them."
               % (len(orphans), orphan_size, _coords(orphans)), orphans)]


def check_outline(native):
    rows = pixels(native)
    h, w = len(rows), len(rows[0])
    boundary = []
    for y in range(h):
        for x in range(w):
            if rows[y][x][3] == 0:
                continue
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                nx, ny = x + dx, y + dy
                if 0 <= nx < w and 0 <= ny < h and rows[ny][nx][3] == 0:
                    boundary.append((x, y))
                    break
    if not boundary:
        return []
    cnt = Counter(rows[y][x][:3] for x, y in boundary)
    color, n = cnt.most_common(1)[0]
    frac = n / float(len(boundary))
    if frac == 1.0:
        return [_f(INFO, "outline-consistent", "Silhouette edge is one color (%s): consistent outline."
                   % to_hex(color))]
    if frac >= 0.6:
        gaps = [p for p in boundary if rows[p[1]][p[0]][:3] != color]
        return [_f(WARN, "outline-gaps", "%.0f%% of edge pixels use outline color %s; %d edge pixel(s) "
                   "differ at %s. Close the outline or make the break deliberate."
                   % (frac * 100, to_hex(color), len(gaps), _coords(gaps)), gaps)]
    return [_f(INFO, "outline-none", "No single outline color on the silhouette (selective or "
               "colored outlines, or none). Most common edge color %s at %.0f%%." % (to_hex(color), frac * 100))]


def run_checks(path, palette=None, max_colors=None, size=None, pow2=False, square=False,
               min_padding=0, near_dist=16, orphan_size=1, force_scale=None):
    img = load_image(path)
    native, info = native_view(img, force_scale)
    findings = check_scale(info) if not force_scale else []
    findings += check_canvas(img, native, size, pow2, square)
    findings += check_bounds(native, min_padding)
    findings += check_colors(native, max_colors)
    if palette:
        findings += check_palette(native, palette)
    findings += check_alpha(native)
    findings += check_near_duplicates(native, near_dist)
    findings += check_orphans(native, orphan_size)
    findings += check_outline(native)
    return {"file": str(path), "input_size": list(img.size), "native_size": list(native.size),
            "scale": info["scale"], "findings": findings}


def format_report(result):
    lines = ["%s  (%dx%d, native %dx%d)" % (result["file"], *result["input_size"], *result["native_size"])]
    order = {ERROR: 0, WARN: 1, INFO: 2}
    for f in sorted(result["findings"], key=lambda f: order[f["level"]]):
        lines.append("  [%s] %s: %s" % (f["level"].upper(), f["code"], f["message"]))
    errs = sum(f["level"] == ERROR for f in result["findings"])
    warns = sum(f["level"] == WARN for f in result["findings"])
    lines.append("  => %d error(s), %d warning(s)" % (errs, warns))
    return "\n".join(lines)
