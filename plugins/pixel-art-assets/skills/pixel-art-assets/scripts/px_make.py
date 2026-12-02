"""make: draw sprites from a text grid or JSON spec."""
import json
import re
from pathlib import Path

from PIL import Image

from px_common import (PixelError, TRANSPARENT, parse_color,
                       parse_scales, save_png, upscale)
from px_palettes import load_palette

HEADER_RE = re.compile(r"^(name|palette|scales?|duration)\s*:\s*(.+)$", re.I)
LEGEND_RE = re.compile(r"^(\S)\s*=\s*(\S+)$")
MAX_DIM = 1024


def _legend_color(value, palette):
    v = value.strip()
    if v.isdigit() and palette:
        v = "%s:%s" % (palette, v)
    if v.lower() in ("transparent", "none", "clear"):
        return TRANSPARENT
    if ":" in v and not v.startswith("#"):
        pal_name, idx = v.rsplit(":", 1)
        if not idx.isdigit():
            raise PixelError("bad legend value %r (use #hex, transparent or palette:index)" % value)
        colors = load_palette(pal_name)
        if int(idx) >= len(colors):
            raise PixelError("palette %s has only %d colors (index %s)" % (pal_name, len(colors), idx))
        return tuple(colors[int(idx)]) + (255,)
    return parse_color(v)


def parse_text_spec(text):
    """Text format -> spec dict. See SKILL.md for the format."""
    spec = {"legend": {}, "frames": [[]]}
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("//"):
            continue
        if line.strip() == "---":
            if spec["frames"][-1]:
                spec["frames"].append([])
            continue
        m = HEADER_RE.match(line.strip())
        if m:
            key = m.group(1).lower()
            spec["scales" if key == "scale" else key] = m.group(2).strip()
            continue
        m = LEGEND_RE.match(line.strip())
        if m:
            spec["legend"][m.group(1)] = m.group(2)
            continue
        if re.search(r"\s", line):
            raise PixelError("line %d: whitespace inside a grid row (use '.' for "
                             "transparent): %r" % (n, line))
        spec["frames"][-1].append(line)
    if not spec["frames"][-1]:
        spec["frames"].pop()
    return spec


def load_spec(path_or_text, from_text=False):
    if from_text:
        text, is_json = path_or_text, path_or_text.lstrip().startswith("{")
    else:
        p = Path(path_or_text)
        if not p.is_file():
            raise PixelError("no such spec file: %s" % path_or_text)
        text = p.read_text(encoding="utf-8")
        is_json = p.suffix.lower() == ".json"
    if is_json:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise PixelError("bad JSON spec: %s" % exc)
        if not isinstance(data, dict):
            raise PixelError("JSON spec must be an object")
        if "grid" in data:
            data["frames"] = [data.pop("grid")]
        pal = data.get("palette")
        if isinstance(pal, dict):
            data["legend"] = dict(pal, **data.get("legend", {}))
            data.pop("palette")
        return data
    return parse_text_spec(text)


def render_frames(spec):
    """spec -> list of RGBA images (one per frame)."""
    frames = spec.get("frames") or []
    if not frames or not any(frames):
        raise PixelError("spec has no grid rows")
    legend = {k: _legend_color(str(v), spec.get("palette")) for k, v in spec.get("legend", {}).items()}
    legend.setdefault(".", TRANSPARENT)
    images, size = [], None
    for fi, rows in enumerate(frames):
        if isinstance(rows, str):
            rows = rows.split("\n")
        width = len(rows[0])
        if width == 0 or len(rows) > MAX_DIM or width > MAX_DIM:
            raise PixelError("frame %d: bad size" % fi)
        img = Image.new("RGBA", (width, len(rows)), TRANSPARENT)
        px = img.load()
        for y, row in enumerate(rows):
            if len(row) != width:
                raise PixelError("frame %d row %d has %d chars, expected %d: %r"
                                 % (fi, y, len(row), width, row))
            for x, ch in enumerate(row):
                if ch not in legend:
                    raise PixelError("frame %d: character %r at x=%d y=%d is not in the "
                                     "legend (add '%s = #rrggbb')" % (fi, ch, x, y, ch))
                px[x, y] = legend[ch]
        if size and img.size != size:
            raise PixelError("frame %d is %dx%d but frame 0 is %dx%d"
                             % (fi, img.width, img.height, size[0], size[1]))
        size = img.size
        images.append(img)
    return images


def make(spec, out_dir, scales=None, name=None):
    """Render spec and write PNGs. Returns list of written paths."""
    images = render_frames(spec)
    base = re.sub(r"[^A-Za-z0-9_.-]", "_", str(name or spec.get("name") or "sprite"))
    scale_list = parse_scales(scales) if scales else parse_scales(spec.get("scales", "1"))
    out = Path(out_dir)
    written = []
    for i, img in enumerate(images):
        stem = base if len(images) == 1 else "%s_%02d" % (base, i)
        for k in scale_list:
            fname = "%s.png" % stem if k == 1 else "%s_x%d.png" % (stem, k)
            written.append(save_png(upscale(img, k), out / fname))
    return written
