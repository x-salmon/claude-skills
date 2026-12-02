import pytest
from PIL import Image

from conftest import TEXT_SPEC
from px_common import flat
from px_common import PixelError
from px_make import load_spec, make, parse_text_spec, render_frames


def test_text_spec_renders_expected_pixels():
    img = render_frames(parse_text_spec(TEXT_SPEC))[0]
    assert img.size == (8, 8)
    assert img.getpixel((2, 0)) == (0x1d, 0x2b, 0x53, 255)
    assert img.getpixel((0, 0))[3] == 0
    assert img.getpixel((3, 3)) == (0xff, 0xf1, 0xe8, 255)


def test_make_writes_native_and_upscales(tmp_path):
    paths = make(parse_text_spec(TEXT_SPEC), tmp_path)
    assert sorted(p.name for p in paths) == ["gem.png", "gem_x4.png"]
    assert Image.open(tmp_path / "gem_x4.png").size == (32, 32)


def test_upscale_is_nearest_neighbor(tmp_path):
    make(parse_text_spec(TEXT_SPEC), tmp_path, scales="8")
    big = Image.open(tmp_path / "gem_x8.png").convert("RGBA")
    assert len({big.getpixel((x, 16)) for x in range(16, 24)}) == 1
    assert len(set(flat(big))) == 5  # four colors plus transparent, no blending


def test_scales_override(tmp_path):
    paths = make(parse_text_spec(TEXT_SPEC), tmp_path, scales="2")
    assert [p.name for p in paths] == ["gem_x2.png"]


def test_ragged_row_reports_row_number():
    spec = parse_text_spec("o = #000000\noo\no\n")
    with pytest.raises(PixelError, match="row 1"):
        render_frames(spec)


def test_unknown_char_reports_coordinates():
    spec = parse_text_spec("o = #000000\noo\noz\n")
    with pytest.raises(PixelError, match=r"'z' at x=1 y=1"):
        render_frames(spec)


def test_whitespace_in_row_rejected():
    with pytest.raises(PixelError, match="whitespace"):
        parse_text_spec("o = #000000\no o\n")


def test_palette_index_legend():
    spec = parse_text_spec("palette: gameboy\nA = 0\nB = 3\nAB\n")
    img = render_frames(spec)[0]
    assert img.getpixel((0, 0))[:3] == (0x0f, 0x38, 0x0f)
    assert img.getpixel((1, 0))[:3] == (0x9b, 0xbc, 0x0f)


def test_named_palette_index_legend():
    img = render_frames(parse_text_spec("A = pico-8:8\nA\n"))[0]
    assert img.getpixel((0, 0))[:3] == (255, 0, 77)


def test_palette_index_out_of_range():
    with pytest.raises(PixelError, match="only 4 colors"):
        render_frames(parse_text_spec("palette: gameboy\nA = 9\nA\n"))


def test_frames_split_by_separator(tmp_path):
    spec = parse_text_spec("a = #ff0000\nb = #00ff00\naa\n---\nbb\n")
    paths = make(spec, tmp_path)
    assert [p.name for p in paths] == ["sprite_00.png", "sprite_01.png"]


def test_frame_size_mismatch():
    spec = parse_text_spec("a = #ff0000\naa\n---\naaa\n")
    with pytest.raises(PixelError, match="frame 1"):
        render_frames(spec)


def test_json_spec_with_grid_and_inline_palette(tmp_path):
    p = tmp_path / "s.json"
    p.write_text('{"name":"dot","palette":{"x":"#ff0000"},"grid":["x.",".x"]}', encoding="utf-8")
    img = render_frames(load_spec(p))[0]
    assert img.getpixel((0, 0)) == (255, 0, 0, 255)
    assert img.getpixel((1, 0))[3] == 0


def test_bad_json_is_a_clean_error(tmp_path):
    p = tmp_path / "s.json"
    p.write_text("{nope", encoding="utf-8")
    with pytest.raises(PixelError, match="bad JSON"):
        load_spec(p)


def test_bad_color_rejected():
    with pytest.raises(PixelError, match="bad color"):
        render_frames(parse_text_spec("a = #12\na\n"))


def test_alpha_hex_color():
    img = render_frames(parse_text_spec("a = #ff000080\na\n"))[0]
    assert img.getpixel((0, 0)) == (255, 0, 0, 128)
