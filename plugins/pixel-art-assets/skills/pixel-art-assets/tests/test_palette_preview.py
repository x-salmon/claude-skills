import pytest
from PIL import Image

from px_common import PixelError
from px_palettes import (BUILTIN, builtin, builtin_names, extract_palette, format_palette,
                         load_palette, read_palette_file, write_palette)
from px_preview import auto_scale, checkerboard, render, write_preview


def test_builtin_sizes():
    assert len(builtin("pico-8")) == 16
    assert len(builtin("gameboy")) == 4
    assert len(builtin("sweetie-16")) == 16
    assert len(builtin("rgb332")) == 256


def test_all_builtins_valid_and_documented(skill_dir):
    doc = (skill_dir / "references" / "palettes.md").read_text(encoding="utf-8")
    for name in builtin_names():
        colors = builtin(name)
        assert len(colors) == len(set(colors)), name
        assert all(0 <= v <= 255 for c in colors for v in c)
        assert name in doc, "%s missing from references/palettes.md" % name
        assert BUILTIN[name]["source"]


def test_unknown_palette():
    with pytest.raises(PixelError, match="built-in name"):
        load_palette("nope")


@pytest.mark.parametrize("ext", ["hex", "gpl", "pal"])
def test_palette_file_roundtrip(tmp_path, ext):
    colors = builtin("pico-8")
    p = write_palette(colors, tmp_path / ("p." + ext), "demo")
    assert read_palette_file(p) == colors
    assert load_palette(str(p)) == colors


def test_hex_file_accepts_hash_and_comments(tmp_path):
    p = tmp_path / "p.hex"
    p.write_text("# my palette\n#ff0000\n00ff00, 0000ff\n", encoding="utf-8")
    assert read_palette_file(p) == [(255, 0, 0), (0, 255, 0), (0, 0, 255)]


def test_empty_palette_file(tmp_path):
    p = tmp_path / "p.hex"
    p.write_text("\n", encoding="utf-8")
    with pytest.raises(PixelError):
        read_palette_file(p)


def test_extract_orders_by_frequency():
    img = Image.new("RGBA", (4, 1), (1, 1, 1, 255))
    img.putpixel((0, 0), (9, 9, 9, 255))
    img.putpixel((1, 0), (0, 0, 0, 0))
    assert extract_palette(img) == [(1, 1, 1), (9, 9, 9)]
    assert extract_palette(img, 1) == [(1, 1, 1)]


def test_extract_from_image_as_palette(tmp_path, gem_png):
    assert len(load_palette(str(gem_png))) == 4


def test_gpl_format_header():
    assert format_palette([(1, 2, 3)], "gpl", "x").startswith("GIMP Palette\nName: x")


def test_bad_output_extension(tmp_path):
    with pytest.raises(PixelError):
        write_palette([(0, 0, 0)], tmp_path / "p.txt")


def test_checkerboard_alternates():
    img = checkerboard(16, 8, 8)
    assert img.getpixel((0, 0)) != img.getpixel((8, 0))


def test_auto_scale_bounds():
    assert auto_scale(Image.new("RGBA", (16, 16)), 160) == 10
    assert auto_scale(Image.new("RGBA", (400, 400)), 160) == 1
    assert auto_scale(Image.new("RGBA", (1, 1)), 160) == 32


def test_preview_renders_png(gem_png, tmp_path):
    out = write_preview([gem_png, gem_png], tmp_path / "p.png", cols=2, grid=True)
    with Image.open(out) as im:
        assert im.width > 300 and im.height > 100


def test_preview_shows_transparent_sprite_on_each_background(gem_png):
    page = render([gem_png], scale=10)
    colors = {c for _, c in page.getcolors(maxcolors=100000)}
    assert (232, 232, 232, 255) in colors and (28, 28, 34, 255) in colors


def test_preview_needs_images():
    with pytest.raises(PixelError):
        render([])
