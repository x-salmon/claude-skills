"""Built-in palettes and palette file reading/writing (.hex, .gpl, .pal)."""
from collections import Counter
from pathlib import Path

from px_common import PixelError, flat, load_image, parse_color, to_hex

# Colour values are facts, not creative expression, but each entry still notes
# where it comes from. See references/palettes.md for sources and licensing.
BUILTIN = {
    "pico-8": {
        "source": "PICO-8 default 16 colours (Lexaloffle). Hex values only; not affiliated.",
        "colors": "000000 1d2b53 7e2553 008751 ab5236 5f574f c2c3c7 fff1e8 "
                  "ff004d ffa300 ffec27 00e436 29adff 83769c ff77a8 ffccaa",
    },
    "gameboy": {
        "source": "Classic four-shade green LCD look; generic values.",
        "colors": "0f380f 306230 8bac0f 9bbc0f",
    },
    "cga16": {
        "source": "Standard 16-colour RGBI text palette used by CGA/EGA/VGA.",
        "colors": "000000 0000aa 00aa00 00aaaa aa0000 aa00aa aa5500 aaaaaa "
                  "555555 5555ff 55ff55 55ffff ff5555 ff55ff ffff55 ffffff",
    },
    "sweetie-16": {
        "source": "Sweetie 16 by GrafxKid, CC0 (public domain).",
        "colors": "1a1c2c 5d275d b13e53 ef7d57 ffcd75 a7f070 38b764 257179 "
                  "29366f 3b5dc9 41a6f6 73eff7 f4f4f4 94b0c2 566c86 333c57",
    },
    "mono": {
        "source": "Generated here: black and white.",
        "colors": "000000 ffffff",
    },
    "gray4": {
        "source": "Generated here: four evenly spaced grays.",
        "colors": "000000 555555 aaaaaa ffffff",
    },
    "gray8": {
        "source": "Generated here: eight evenly spaced grays.",
        "colors": "000000 242424 484848 6d6d6d 929292 b6b6b6 dadada ffffff",
    },
    "rgb332": {
        "source": "Generated here: every 3-3-2 bit RGB combination (256 colours).",
        "colors": None,
    },
}


def _rgb332():
    out = []
    for r in range(8):
        for g in range(8):
            for b in range(4):
                out.append((round(r * 255 / 7), round(g * 255 / 7), round(b * 255 / 3)))
    return out


def builtin_names():
    return sorted(BUILTIN)


def builtin(name):
    key = name.lower()
    if key not in BUILTIN:
        raise PixelError("unknown palette %r (built-ins: %s)" % (name, ", ".join(builtin_names())))
    entry = BUILTIN[key]
    if entry["colors"] is None:
        return _rgb332()
    return [parse_color(c)[:3] for c in entry["colors"].split()]


def read_palette_file(path):
    p = Path(path)
    text = p.read_text(encoding="utf-8", errors="replace")
    ext = p.suffix.lower()
    colors = []
    lines = [ln.strip() for ln in text.splitlines()]
    if ext == ".pal" or (lines and lines[0].startswith("JASC-PAL")):
        body = [ln for ln in lines[3:] if ln]
        for ln in body:
            parts = ln.split()
            if len(parts) >= 3:
                colors.append(tuple(int(v) for v in parts[:3]))
    elif ext == ".gpl" or (lines and lines[0].startswith("GIMP Palette")):
        for ln in lines:
            if not ln or ln.startswith("#") or ":" in ln or ln.startswith("GIMP"):
                continue
            parts = ln.split()
            if len(parts) >= 3 and all(v.isdigit() for v in parts[:3]):
                colors.append(tuple(int(v) for v in parts[:3]))
    else:
        for ln in lines:
            if ln.startswith("# ") or ln == "#" or ln.startswith("//"):
                continue
            for tok in ln.replace(",", " ").split():
                colors.append(parse_color(tok)[:3])
    if any(not (0 <= v <= 255) for c in colors for v in c):
        raise PixelError("palette file %s has values outside 0..255" % path)
    if not colors:
        raise PixelError("no colors found in palette file %s" % path)
    return colors


def extract_palette(img, max_colors=None):
    """Opaque colors of an image, most frequent first."""
    cnt = Counter((r, g, b) for r, g, b, a in flat(img) if a > 0)
    colors = [c for c, _ in cnt.most_common()]
    return colors[:max_colors] if max_colors else colors


def load_palette(spec):
    """Built-in name, .hex/.gpl/.pal/.txt file, or image file -> list of RGB."""
    if spec.lower() in BUILTIN:
        return builtin(spec)
    p = Path(spec)
    if p.is_file():
        if p.suffix.lower() in (".png", ".gif", ".bmp", ".webp"):
            return extract_palette(load_image(p))
        return read_palette_file(p)
    raise PixelError("palette %r is neither a built-in name (%s) nor an existing file"
                     % (spec, ", ".join(builtin_names())))


def format_palette(colors, fmt, name="palette"):
    if fmt == "hex":
        return "\n".join(to_hex(c)[1:] for c in colors) + "\n"
    if fmt == "gpl":
        head = "GIMP Palette\nName: %s\nColumns: 8\n#\n" % name
        return head + "".join("%3d %3d %3d\t%s\n" % (c[0], c[1], c[2], to_hex(c))
                              for c in colors)
    if fmt == "pal":
        return "JASC-PAL\n0100\n%d\n" % len(colors) + "".join(
            "%d %d %d\n" % tuple(c[:3]) for c in colors)
    raise PixelError("unknown palette format %r (hex, gpl, pal)" % fmt)


def write_palette(colors, path, name="palette"):
    p = Path(path)
    fmt = p.suffix.lower().lstrip(".")
    if fmt not in ("hex", "gpl", "pal"):
        raise PixelError("palette output must end in .hex, .gpl or .pal")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(format_palette(colors, fmt, name), encoding="utf-8", newline="\n")
    return p
