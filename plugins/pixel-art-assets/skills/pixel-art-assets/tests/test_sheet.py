import pytest
from PIL import Image

from px_common import flat
from px_common import PixelError
from px_sheet import load_atlas, pack, save_animation, save_atlas, unpack


def frames(n=5, size=(8, 8)):
    out = []
    for i in range(n):
        im = Image.new("RGBA", size, (0, 0, 0, 0))
        im.putpixel((i % size[0], 0), (255, 0, 0, 255))
        im.putpixel((1, 1 + i % 3), (0, 255, 0, 255))
        out.append(im)
    return out


def test_grid_pack_layout_and_atlas():
    sheet, atlas = pack(frames(5), cols=3)
    assert sheet.size == (24, 16)
    f = atlas["frames"][4]
    assert (f["x"], f["y"], f["w"], f["h"]) == (8, 8, 8, 8)
    assert atlas["frames"][0]["duration"] == 100


def test_roundtrip_grid_with_atlas():
    src = frames(5)
    sheet, atlas = pack(src, cols=3, padding=1)
    back = unpack(sheet, atlas)
    assert [list(flat(i)) for _, i, _ in back] == [list(flat(i)) for i in src]


def test_roundtrip_by_cell_size():
    src = frames(4)
    sheet, _ = pack(src, cols=2)
    back = unpack(sheet, cell=(8, 8))
    assert len(back) == 4
    assert list(flat(back[3][1])) == list(flat(src[3]))


def test_unpack_bad_cell():
    with pytest.raises(PixelError, match="multiple"):
        unpack(Image.new("RGBA", (10, 10)), cell=(4, 4))


def test_tight_pack_no_overlap_and_trim_roundtrip():
    src = []
    for w, h in [(8, 8), (5, 3), (7, 9), (2, 2)]:
        im = Image.new("RGBA", (10, 10))
        for x in range(2, 2 + w - 1):
            for y in range(1, 1 + h - 1):
                im.putpixel((x, y), (9, 9, 9, 255))
        src.append(im)
    sheet, atlas = pack(src, mode="tight", trim=True, padding=1)
    rects = [(f["x"], f["y"], f["x"] + f["w"], f["y"] + f["h"]) for f in atlas["frames"]]
    for i, a in enumerate(rects):
        for b in rects[i + 1:]:
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
        assert a[2] <= sheet.width and a[3] <= sheet.height
    back = unpack(sheet, atlas)
    assert [list(flat(i)) for _, i, _ in back] == [list(flat(i)) for i in src]


def test_pot_sheet():
    sheet, _ = pack(frames(3), cols=3, pot=True)
    assert sheet.size == (32, 8)


def test_durations_in_atlas(tmp_path):
    _, atlas = pack(frames(2), durations=[80, 120])
    p = save_atlas(atlas, tmp_path / "a.json")
    assert [f["duration"] for f in load_atlas(p)["frames"]] == [80, 120]


def test_bad_atlas(tmp_path):
    p = tmp_path / "a.json"
    p.write_text("[1]", encoding="utf-8")
    with pytest.raises(PixelError):
        load_atlas(p)


def test_gif_animation(tmp_path):
    p = save_animation(frames(3), tmp_path / "a.gif", durations=[50, 60, 70], scale=4)
    with Image.open(p) as gif:
        assert gif.size == (32, 32) and gif.n_frames == 3
        assert gif.info.get("transparency") is not None
        gif.seek(1)
        assert gif.info["duration"] == 60
        assert gif.convert("RGBA").getpixel((1 * 4, 1 * 4 + 4))[:3] == (0, 255, 0)


def test_apng_animation(tmp_path):
    p = save_animation(frames(3), tmp_path / "a.png", scale=2)
    with Image.open(p) as im:
        assert getattr(im, "n_frames", 1) == 3 and im.size == (16, 16)


def test_animation_rejects_mixed_sizes(tmp_path):
    with pytest.raises(PixelError, match="same size"):
        save_animation([Image.new("RGBA", (2, 2)), Image.new("RGBA", (3, 3))], tmp_path / "a.gif")


def test_animation_bad_extension(tmp_path):
    with pytest.raises(PixelError):
        save_animation(frames(1), tmp_path / "a.jpg")
