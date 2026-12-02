import json

import mrp_images
import mrp_project as mp
from conftest import make_jpeg, make_png, write


def test_png_dimensions(tmp_path):
    p = write(tmp_path / "a.png", make_png(256, 128))
    assert mrp_images.image_info(p) == ("png", 256, 128)


def test_jpeg_dimensions(tmp_path):
    p = write(tmp_path / "a.jpg", make_jpeg(640, 480))
    assert mrp_images.image_info(p) == ("jpeg", 640, 480)


def test_non_image_returns_none(tmp_path):
    p = write(tmp_path / "a.png", b"not an image at all, just text")
    assert mrp_images.image_info(p) is None
    assert mrp_images.image_info(tmp_path / "missing.png") is None


def test_detects_thunderstore_and_bepinex(ts_mod):
    proj = mp.detect(ts_mod)
    kinds = [t.kind for t in proj.targets]
    assert "thunderstore" in kinds and "bepinex" in kinds and kinds[-1] == "nexus"
    assert proj.primary.kind == "thunderstore"
    assert proj.primary.version == "1.2.3"


def test_detects_smapi_by_uniqueid(smapi_mod):
    proj = mp.detect(smapi_mod)
    assert proj.primary.kind == "smapi"
    assert proj.primary.name == "Glow Lanterns"


def test_detects_fabric_and_forge(tmp_path):
    f = tmp_path / "fab"
    write(f / "src/main/resources/fabric.mod.json", json.dumps({"schemaVersion": 1, "id": "glowlanterns", "version": "1.0.0"}))
    assert mp.detect(f).primary.kind == "fabric"
    g = tmp_path / "forge"
    write(g / "src/main/resources/META-INF/mods.toml",
          'modLoader="javafml"\nloaderVersion="[47,)"\nlicense="MIT"\n[[mods]]\nmodId="glowlanterns"\nversion="1.0.0"\ndisplayName="Glow"\n')
    t = mp.detect(g).primary
    assert t.kind == "forge" and t.version == "1.0.0"


def test_detects_melonloader_and_generic(tmp_path):
    m = tmp_path / "mel"
    write(m / "Mod.cs", '[assembly: MelonInfo(typeof(Glow), "Glow", "1.0.0", "ExampleAuthor")]')
    assert mp.detect(m).primary.kind == "melonloader"
    g = tmp_path / "gen"
    write(g / "readme.txt", "hi")
    assert [t.kind for t in mp.detect(g).targets] == ["nexus", "generic"]


def test_detects_workshop_preview(tmp_path):
    w = tmp_path / "w"
    write(w / "preview.png", make_png(512, 512))
    write(w / "content/a.txt", "x")
    assert mp.detect(w).target("workshop") is not None


def test_imod_manifest(tmp_path):
    r = tmp_path / "im"
    write(r / "manifest.json", json.dumps({"name": "Glow", "version": "0.1.0"}))
    assert mp.detect(r).primary.kind == "imod"


def test_invalid_json_manifest_reports_parse_error(tmp_path):
    r = tmp_path / "bad"
    write(r / "manifest.json", '{"version_number": "1.0.0", ')
    assert mp.detect(r).primary.parse_error


def test_lenient_json_accepts_comments_and_trailing_commas():
    data, note = mp.load_json_lenient('{\n // c\n "a": "x//y", /* b */\n "b": [1,],\n}')
    assert data == {"a": "x//y", "b": [1]} and note
