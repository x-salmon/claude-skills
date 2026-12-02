"""preview: contact sheet on checkerboard / light / dark backgrounds."""
from PIL import Image, ImageDraw, ImageFont

from px_common import PixelError, load_image, save_png, upscale
from px_check import native_view

LIGHT = (232, 232, 232, 255)
DARK = (28, 28, 34, 255)
CHECK_A = (200, 200, 200, 255)
CHECK_B = (150, 150, 150, 255)
PAGE = (60, 60, 66, 255)
TEXT = (240, 240, 240, 255)
GRID = (255, 0, 255, 55)
MAX_AUTO_SCALE = 32


def _font():
    try:
        return ImageFont.load_default(size=12)
    except TypeError:  # older Pillow
        return ImageFont.load_default()


def checkerboard(w, h, cell=8):
    img = Image.new("RGBA", (w, h), CHECK_A)
    d = ImageDraw.Draw(img)
    for y in range(0, h, cell):
        for x in range(0, w, cell):
            if (x // cell + y // cell) % 2:
                d.rectangle([x, y, x + cell - 1, y + cell - 1], fill=CHECK_B)
    return img


def _tile(sprite, bg, tile_w, tile_h, grid_step=0):
    if bg == "checker":
        tile = checkerboard(tile_w, tile_h)
    else:
        tile = Image.new("RGBA", (tile_w, tile_h), bg)
    ox, oy = (tile_w - sprite.width) // 2, (tile_h - sprite.height) // 2
    tile.alpha_composite(sprite, (ox, oy))
    if grid_step:
        ov = Image.new("RGBA", tile.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        for gx in range(0, sprite.width + 1, grid_step):
            d.line([(ox + gx, oy), (ox + gx, oy + sprite.height)], fill=GRID)
        for gy in range(0, sprite.height + 1, grid_step):
            d.line([(ox, oy + gy), (ox + sprite.width, oy + gy)], fill=GRID)
        tile.alpha_composite(ov)
    return tile


def auto_scale(native, target):
    return max(1, min(MAX_AUTO_SCALE, target // max(native.width, native.height)))


def render(paths, scale=None, target=160, grid=False, cols=1, pad=8):
    """Contact sheet: one cell per image with big checker/light/dark tiles and
    two 1x tiles (actual size on light and dark) to judge readability."""
    if not paths:
        raise PixelError("no images to preview")
    font = _font()
    cells = []
    for path in paths:
        native, info = native_view(load_image(path))
        k = scale or auto_scale(native, target)
        big = upscale(native, k)
        tile_w = max(big.width, 48) + 2 * pad
        tile_h = max(big.height, 48) + 2 * pad
        tiles = [_tile(big, "checker", tile_w, tile_h, k if grid and k > 1 else 0),
                 _tile(big, LIGHT, tile_w, tile_h), _tile(big, DARK, tile_w, tile_h)]
        small_w = max(native.width, 24) + 2 * pad
        small_h = max(native.height, 24) + 2 * pad
        small = [_tile(native, LIGHT, small_w, small_h), _tile(native, DARK, small_w, small_h)]
        label = "%s  %dx%d native, shown %dx" % (path.name if hasattr(path, "name") else path,
                                                 native.width, native.height, k)
        if info["scale"] != [1, 1]:
            label += "  (source was %dx upscale)" % info["scale"][0]
        width = sum(t.width for t in tiles) + sum(t.width for t in small) + pad * 6
        height = max(tile_h, small_h * 2 + pad) + 24 + pad
        cell = Image.new("RGBA", (width, height), PAGE)
        ImageDraw.Draw(cell).text((pad, 4), label, fill=TEXT, font=font)
        x = pad
        for t in tiles:
            cell.paste(t, (x, 24))
            x += t.width + pad
        y = 24
        for t in small:
            cell.paste(t, (x, y))
            y += t.height + pad
        cells.append(cell)
    cols = max(1, min(cols, len(cells)))
    rows = [cells[i:i + cols] for i in range(0, len(cells), cols)]
    row_w = [sum(c.width for c in r) + pad * (len(r) + 1) for r in rows]
    W = max(row_w)
    H = sum(max(c.height for c in r) + pad for r in rows) + pad
    page = Image.new("RGBA", (W, H), PAGE)
    y = pad
    for r in rows:
        x = pad
        for c in r:
            page.paste(c, (x, y))
            x += c.width + pad
        y += max(c.height for c in r) + pad
    return page


def write_preview(paths, out, **kwargs):
    from pathlib import Path
    return save_png(render([Path(p) for p in paths], **kwargs), out)
