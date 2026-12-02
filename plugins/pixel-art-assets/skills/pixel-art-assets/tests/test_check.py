from PIL import Image

from px_common import flat
from px_check import run_checks
from px_common import detect_scale, downscale_blocks, upscale

RED, BLUE, BLACK = (255, 0, 0, 255), (0, 0, 255, 255), (0, 0, 0, 255)


def codes(res, level=None):
    return {f["code"] for f in res["findings"] if level is None or f["level"] == level}


def test_clean_sprite_has_no_errors_or_warnings(gem_png):
    res = run_checks(gem_png, palette="sweetie-16", size=(8, 8), pow2=True)
    assert not codes(res, "error") | codes(res, "warn")
    assert "outline-consistent" in codes(res)


def test_off_palette_reports_coordinates(make_image):
    path = make_image("a.png", (4, 4), {(1, 2): (254, 1, 1, 255), (0, 0): BLACK})
    res = run_checks(path, palette="mono")
    bad = [f for f in res["findings"] if f["code"] == "off-palette"]
    assert bad and bad[0]["pixels"] == [[1, 2]]
    assert "#fe0101" in bad[0]["message"]


def test_palette_file_hex(tmp_path, make_image):
    pal = tmp_path / "p.hex"
    pal.write_text("000000\nff0000\n", encoding="utf-8")
    path = make_image("a.png", (2, 1), {(0, 0): BLACK, (1, 0): RED})
    assert "palette-ok" in codes(run_checks(path, palette=str(pal)))


def test_max_colors(make_image):
    path = make_image("a.png", (3, 1), {(0, 0): BLACK, (1, 0): RED, (2, 0): BLUE})
    assert "too-many-colors" in codes(run_checks(path, max_colors=2), "error")


def test_semi_transparent_pixels_flagged(make_image):
    path = make_image("a.png", (3, 3), {(1, 1): BLACK, (0, 1): (0, 0, 0, 100)})
    res = run_checks(path)
    f = [f for f in res["findings"] if f["code"] == "alpha-fringe"][0]
    assert f["pixels"] == [[0, 1]]


def test_near_duplicate_colors(make_image):
    path = make_image("a.png", (3, 1), {(0, 0): (100, 100, 100, 255), (1, 0): (100, 100, 100, 255),
                                         (2, 0): (104, 100, 100, 255)})
    f = [f for f in run_checks(path)["findings"] if f["code"] == "near-duplicate"]
    assert f and f[0]["pixels"] == [[2, 0]]


def test_distinct_colors_not_flagged_as_duplicates(gem_png):
    assert "near-duplicate" not in codes(run_checks(gem_png))


def test_detects_clean_upscale_and_checks_native(gem_png, tmp_path):
    big = tmp_path / "big.png"
    upscale(Image.open(gem_png).convert("RGBA"), 6).save(big)
    res = run_checks(big, size=(8, 8))
    assert res["scale"] == [6, 6] and res["native_size"] == [8, 8]
    assert "scale-detected" in codes(res) and "canvas-size" not in codes(res)


def test_irregular_scale_is_an_error(gem_png, tmp_path):
    img = Image.open(gem_png).convert("RGBA")
    w, h = img.size
    odd = img.resize((int(w * 3.5), int(h * 3.5)), Image.NEAREST)
    path = tmp_path / "odd.png"
    odd.save(path)
    assert "scale-irregular" in codes(run_checks(path), "error")


def test_nonsquare_pixels(gem_png, tmp_path):
    img = Image.open(gem_png).convert("RGBA")
    path = tmp_path / "wide.png"
    img.resize((img.width * 4, img.height * 2), Image.NEAREST).save(path)
    assert "scale-nonsquare" in codes(run_checks(path), "error")


def test_detect_scale_values(gem_png):
    img = Image.open(gem_png).convert("RGBA")
    assert detect_scale(img)["kx"] == 1
    assert detect_scale(upscale(img, 3))["kx"] == 3
    native, impure = downscale_blocks(upscale(img, 3), 3)
    assert list(flat(native)) == list(flat(img)) and impure == 0


def test_canvas_size_mismatch_and_pow2(make_image):
    path = make_image("a.png", (12, 10), {(5, 5): BLACK})
    res = run_checks(path, size=(16, 16), pow2=True)
    assert {"canvas-size", "canvas-pow2"} <= codes(res, "error")


def test_empty_image_is_error(make_image):
    assert "empty" in codes(run_checks(make_image("a.png", (4, 4))), "error")


def test_padding_warning(make_image):
    path = make_image("a.png", (4, 4), {(0, 0): BLACK, (1, 1): BLACK})
    assert "padding" in codes(run_checks(path, min_padding=1), "warn")


def test_orphan_pixel(make_image):
    px = {(x, y): BLACK for x in range(2, 5) for y in range(2, 5)}
    px[(8, 8)] = BLACK
    res = run_checks(make_image("a.png", (10, 10), px))
    f = [f for f in res["findings"] if f["code"] == "orphan-pixels"][0]
    assert f["pixels"] == [[8, 8]]


def test_diagonal_neighbours_are_not_orphans(make_image):
    path = make_image("a.png", (4, 4), {(0, 0): BLACK, (1, 1): BLACK, (2, 2): BLACK})
    assert "orphan-pixels" not in codes(run_checks(path))


def test_outline_gap_detected(make_image):
    px = {(x, y): RED for x in range(1, 7) for y in range(1, 7)}
    for x in range(1, 7):
        for y in range(1, 7):
            if x in (1, 6) or y in (1, 6):
                px[(x, y)] = BLACK
    px[(3, 1)] = RED  # one hole in the outline
    res = run_checks(make_image("a.png", (8, 8), px))
    f = [f for f in res["findings"] if f["code"] == "outline-gaps"][0]
    assert f["pixels"] == [[3, 1]]


def test_forced_scale(gem_png, tmp_path):
    big = tmp_path / "big.png"
    upscale(Image.open(gem_png).convert("RGBA"), 2).save(big)
    assert run_checks(big, force_scale=2)["native_size"] == [8, 8]
