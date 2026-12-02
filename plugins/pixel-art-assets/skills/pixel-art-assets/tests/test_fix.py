import pytest
from PIL import Image

from px_common import flat
from px_check import run_checks
from px_common import PixelError, upscale
from px_fix import binary_alpha, fix_image, merge_near_colors, quantize, resize_canvas, snap_to_native, trim
from px_palettes import builtin


def test_binary_alpha_thresholds():
    img = Image.new("RGBA", (3, 1))
    img.putdata([(10, 20, 30, 50), (10, 20, 30, 128), (10, 20, 30, 255)])
    out = binary_alpha(img, 128)
    assert list(flat(out)) == [(0, 0, 0, 0), (10, 20, 30, 255), (10, 20, 30, 255)]


def test_bad_threshold():
    with pytest.raises(PixelError):
        binary_alpha(Image.new("RGBA", (1, 1)), 0)


def test_quantize_snaps_to_palette_without_dither():
    img = Image.new("RGBA", (4, 1), (250, 80, 80, 255))
    out = quantize(img, builtin("cga16"))
    assert len(set(flat(out))) == 1
    assert out.getpixel((0, 0))[:3] == (255, 85, 85)


def test_quantize_keeps_transparency():
    img = Image.new("RGBA", (2, 1), (0, 0, 0, 0))
    assert quantize(img, builtin("mono")).getpixel((0, 0))[3] == 0


def test_fix_makes_check_pass(gem_png, tmp_path):
    img = Image.open(gem_png).convert("RGBA")
    px = img.load()
    px[3, 3] = (240, 244, 244, 255)       # almost-white, off palette
    px[0, 0] = (0, 0, 0, 90)              # fringe
    dirty = tmp_path / "dirty.png"
    upscale(img, 4).save(dirty)
    out, log = fix_image(Image.open(dirty).convert("RGBA"), downscale="auto",
                         alpha_threshold=128, palette=builtin("sweetie-16"))
    clean = tmp_path / "clean.png"
    out.save(clean)
    res = run_checks(clean, palette="sweetie-16")
    assert out.size == (8, 8)
    assert not [f for f in res["findings"] if f["level"] in ("error", "warn")]
    assert any("downscale" in line for line in log)


def test_snap_to_native_auto_noop_on_native(gem_png):
    img = Image.open(gem_png).convert("RGBA")
    out, factor, impure = snap_to_native(img)
    assert out.size == img.size and factor == (1, 1)


def test_snap_to_native_blurred_uses_majority():
    img = Image.new("RGBA", (4, 4), (255, 0, 0, 255))
    img.putpixel((0, 0), (0, 0, 255, 255))
    out, factor, impure = snap_to_native(img, 2)
    assert out.size == (2, 2) and out.getpixel((0, 0))[:3] == (255, 0, 0)
    assert impure == pytest.approx(0.25)


def test_merge_near_colors():
    img = Image.new("RGBA", (3, 1))
    img.putdata([(100, 100, 100, 255)] * 2 + [(103, 100, 100, 255)])
    out, n = merge_near_colors(img, 10)
    assert n == 1 and len(set(flat(out))) == 1


def test_trim_and_canvas(make_image):
    img = Image.open(make_image("a.png", (10, 10), {(4, 4): (0, 0, 0, 255), (5, 5): (0, 0, 0, 255)}))
    t = trim(img.convert("RGBA"))
    assert t.size == (2, 2)
    c = resize_canvas(t, (8, 8))
    assert c.size == (8, 8) and c.getpixel((3, 3))[3] == 255


def test_trim_empty_errors():
    with pytest.raises(PixelError):
        trim(Image.new("RGBA", (3, 3)))


def test_canvas_crops_when_smaller():
    img = Image.new("RGBA", (10, 10), (1, 2, 3, 255))
    assert resize_canvas(img, (4, 4)).size == (4, 4)


def test_bottom_anchor():
    img = Image.new("RGBA", (2, 2), (1, 2, 3, 255))
    out = resize_canvas(img, (6, 6), "bottom")
    assert out.getpixel((2, 5))[3] == 255 and out.getpixel((2, 0))[3] == 0


def test_pot_padding_and_upscale():
    img = Image.new("RGBA", (5, 3), (1, 2, 3, 255))
    out, _ = fix_image(img, pot=True)
    assert out.size == (8, 4)
    out, _ = fix_image(img, upscale_to=3)
    assert out.size == (15, 9)


def test_no_options_means_no_log():
    assert fix_image(Image.new("RGBA", (2, 2)))[1] == []
