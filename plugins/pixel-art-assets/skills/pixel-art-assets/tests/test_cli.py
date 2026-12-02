import json
import subprocess
import sys

from PIL import Image

from conftest import TEXT_SPEC

import pixelart


def run(skill_dir, *args, stdin=None):
    return subprocess.run([sys.executable, str(skill_dir / "scripts" / "pixelart.py"), *map(str, args)],
                          input=stdin, capture_output=True, text=True)


def test_make_check_preview_flow(skill_dir, tmp_path):
    spec = tmp_path / "gem.txt"
    spec.write_text(TEXT_SPEC, encoding="utf-8")
    r = run(skill_dir, "make", spec, "--out", tmp_path / "out")
    assert r.returncode == 0, r.stderr
    r = run(skill_dir, "check", tmp_path / "out" / "gem_x4.png", "--palette", "sweetie-16", "--json")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["native_size"] == [8, 8]
    r = run(skill_dir, "preview", tmp_path / "out" / "gem.png", "--out", tmp_path / "p.png")
    assert r.returncode == 0 and (tmp_path / "p.png").is_file()


def test_make_from_stdin(skill_dir, tmp_path):
    r = run(skill_dir, "make", "-", "--out", tmp_path, stdin="name: dot\na = #ff0000\naa\n")
    assert r.returncode == 0 and (tmp_path / "dot.png").is_file()


def test_check_exit_code_on_error(skill_dir, make_image):
    path = make_image("a.png", (3, 3), {(1, 1): (255, 0, 0, 255)})
    assert run(skill_dir, "check", path, "--palette", "mono").returncode == 1
    assert run(skill_dir, "check", path).returncode == 0


def test_strict_turns_warnings_into_failure(skill_dir, make_image):
    path = make_image("a.png", (3, 3), {(1, 1): (255, 0, 0, 100)})
    assert run(skill_dir, "check", path).returncode == 0
    assert run(skill_dir, "check", path, "--strict").returncode == 1


def test_fix_cli(skill_dir, tmp_path, gem_png):
    big = tmp_path / "big.png"
    Image.open(gem_png).convert("RGBA").resize((32, 32), Image.NEAREST).save(big)
    r = run(skill_dir, "fix", big, "--out", tmp_path / "f.png", "--downscale", "auto", "--canvas", "16x16")
    assert r.returncode == 0, r.stderr
    assert Image.open(tmp_path / "f.png").size == (16, 16)


def test_fix_without_options_is_usage_error(skill_dir, gem_png, tmp_path):
    assert run(skill_dir, "fix", gem_png, "--out", tmp_path / "f.png").returncode == 2


def test_sheet_pack_unpack_anim_cli(skill_dir, tmp_path, gem_png):
    frames = []
    for i in range(3):
        im = Image.open(gem_png).convert("RGBA")
        im.putpixel((i, 7), (255, 0, 0, 255))
        p = tmp_path / ("f%d.png" % i)
        im.save(p)
        frames.append(p)
    r = run(skill_dir, "sheet", "pack", *frames, "--out", tmp_path / "s.png", "--cols", "2")
    assert r.returncode == 0, r.stderr
    atlas = json.loads((tmp_path / "s.json").read_text(encoding="utf-8"))
    assert [f["name"] for f in atlas["frames"]] == ["f0", "f1", "f2"]
    r = run(skill_dir, "sheet", "unpack", tmp_path / "s.png", "--atlas", tmp_path / "s.json",
            "--out", tmp_path / "un")
    assert r.returncode == 0 and (tmp_path / "un" / "f2.png").is_file()
    r = run(skill_dir, "anim", "--sheet", tmp_path / "s.png", "--atlas", tmp_path / "s.json",
            "--out", tmp_path / "a.gif", "--scale", "2")
    assert r.returncode == 0, r.stderr
    assert Image.open(tmp_path / "a.gif").n_frames == 3


def test_palette_cli(skill_dir, tmp_path, gem_png):
    assert "pico-8" in run(skill_dir, "palette", "list").stdout
    r = run(skill_dir, "palette", "extract", gem_png, "--out", tmp_path / "g.gpl")
    assert r.returncode == 0 and "GIMP Palette" in (tmp_path / "g.gpl").read_text(encoding="utf-8")
    assert len(run(skill_dir, "palette", "export", "gameboy").stdout.split()) == 4


def test_errors_are_clean_messages(skill_dir, tmp_path):
    r = run(skill_dir, "check", tmp_path / "missing.png")
    assert r.returncode == 2 and "Traceback" not in r.stderr and "no such image" in r.stderr


def test_main_returns_int(gem_png, capsys):
    assert pixelart.main(["check", str(gem_png)]) == 0
