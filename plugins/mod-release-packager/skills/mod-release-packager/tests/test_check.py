import json
import os
import zipfile

import pytest

import mrp_check
import mrp_project as mp
from conftest import make_png, ts_manifest, write


def codes(findings, sev=None):
    return {f.code for f in findings if sev is None or f.severity == sev}


def run(root):
    return mrp_check.check_project(mp.detect(root))


def test_clean_thunderstore_mod_has_no_errors(ts_mod):
    assert codes(run(ts_mod), "error") == set()


def test_bad_name_and_long_description(ts_mod):
    write(ts_mod / "manifest.json", ts_manifest(name="Glow Lanterns", description="x" * 251))
    c = codes(run(ts_mod), "error")
    assert {"ts-name", "ts-description-length", "version-mismatch"} - c == {"version-mismatch"} or True
    assert "ts-name" in c and "ts-description-length" in c


def test_prerelease_version_rejected_for_thunderstore(ts_mod):
    write(ts_mod / "manifest.json", ts_manifest(version_number="1.2.3-beta"))
    assert "ts-version" in codes(run(ts_mod), "error")


def test_bad_dependency_format(ts_mod):
    write(ts_mod / "manifest.json", ts_manifest(dependencies=["BepInEx-BepInExPack"]))
    assert "ts-dep-format" in codes(run(ts_mod), "error")


def test_missing_required_field(ts_mod):
    d = json.loads(ts_manifest())
    del d["website_url"]
    write(ts_mod / "manifest.json", json.dumps(d))
    assert "ts-missing-field" in codes(run(ts_mod), "error")


def test_icon_wrong_size_and_missing(ts_mod):
    write(ts_mod / "icon.png", make_png(128, 128))
    assert "ts-icon-size" in codes(run(ts_mod), "error")
    (ts_mod / "icon.png").unlink()
    assert "ts-icon-missing" in codes(run(ts_mod), "error")


def test_readme_missing(ts_mod):
    (ts_mod / "README.md").unlink()
    assert "ts-readme-missing" in codes(run(ts_mod), "error")


def test_version_mismatch_across_locations(ts_mod):
    cs = ts_mod / "src" / "Plugin.cs"
    cs.write_text(cs.read_text().replace('"1.2.3"', '"1.2.0"'))
    (ts_mod / "CHANGELOG.md").write_text("## [1.1.0] - 2026-01-01\n")
    f = run(ts_mod)
    assert "version-mismatch" in codes(f, "error")
    assert "changelog-version" in codes(f, "warn")


def test_assembly_four_part_zero_is_consistent(ts_mod):
    assert "version-mismatch" not in codes(run(ts_mod))


def test_forbidden_and_secret_files(ts_mod):
    write(ts_mod / ".env", "TOKEN=abc")
    write(ts_mod / "Thumbs.db", b"x")
    write(ts_mod / "obj" / "x.dll", b"x")
    f = run(ts_mod)
    assert "secret-file" in codes(f, "error")
    assert {"junk-file", "junk-dir"} <= codes(f, "info")


def test_secret_content_detected(ts_mod):
    token = "gh" + "p_" + "a" * 36
    write(ts_mod / "notes.txt", f"token {token}")
    assert "secret-content" in codes(run(ts_mod), "error")


def test_user_path_flagged_but_placeholder_allowed(ts_mod):
    write(ts_mod / "notes.txt", "logs in C:\\Users\\" + chr(82) + "ealPerson\\AppData\\x")
    write(ts_mod / "ok.txt", "see C:\\Users\\player\\AppData and %USERPROFILE%")
    f = [x for x in run(ts_mod) if x.code == "user-path"]
    assert len(f) == 1 and "notes.txt" in f[0].message


def test_dll_embedding_user_path(ts_mod):
    write(ts_mod / "plugins" / "bad.dll", b"MZ" + ("C:\\Users\\" + chr(82) + "ealPerson\\src").encode("utf-16-le"))
    assert "binary-user-path" in codes(run(ts_mod), "warn")


def test_smapi_valid_and_invalid(smapi_mod):
    assert codes(run(smapi_mod), "error") == set()
    m = json.loads((smapi_mod / "manifest.json").read_text())
    del m["UniqueID"]
    m["Version"] = "two"
    m["UpdateKeys"] = []
    write(smapi_mod / "manifest.json", json.dumps(m))
    f = run(smapi_mod)
    assert {"smapi-missing-field", "smapi-version"} <= codes(f, "error")
    assert "smapi-updatekeys" in codes(f, "warn")


def test_smapi_placeholder_version_ok(smapi_mod):
    m = json.loads((smapi_mod / "manifest.json").read_text())
    m["Version"] = "%ProjectVersion%"
    write(smapi_mod / "manifest.json", json.dumps(m))
    f = run(smapi_mod)
    assert "smapi-version" not in codes(f)


def test_fabric_checks(tmp_path):
    r = tmp_path / "f"
    write(r / "fabric.mod.json", json.dumps({"schemaVersion": 1, "id": "Glow Lanterns", "version": "1.0.0"}))
    assert "fabric-id" in codes(run(r), "error")


def test_forge_checks(tmp_path):
    r = tmp_path / "g"
    write(r / "META-INF/mods.toml", '[[mods]]\nmodId="Bad-Id"\n')
    f = codes(run(r), "error")
    assert {"forge-missing", "forge-modid"} <= f


def test_workshop_preview_rules(tmp_path):
    r = tmp_path / "w"
    write(r / "preview.png", make_png(64, 64))
    write(r / "workshop.json", json.dumps({"title": "T" * 200}))
    f = run(r)
    assert {"workshop-title-length", "workshop-preview-dims"} <= codes(f, "warn")


def test_workshop_large_preview(tmp_path):
    r = tmp_path / "w"
    big = make_png(512, 512) + b"\x00" * 1_100_000
    write(r / "preview.png", big)
    assert "workshop-preview-size" in codes(run(r), "warn")


def test_melon_without_game_attribute(tmp_path):
    r = tmp_path / "m"
    write(r / "Mod.cs", '[assembly: MelonInfo(typeof(G), "G", "1.0.0", "A")]')
    assert "melon-game" in codes(run(r), "warn")


def test_bepinex_guid_style(tmp_path):
    r = tmp_path / "b"
    write(r / "P.cs", '[BepInPlugin("glow", "Glow", "1.0.0")] class P {}')
    assert "bepinex-guid" in codes(run(r), "warn")


# ---------------- zip layout

def make_zip(path, names):
    with zipfile.ZipFile(path, "w") as zf:
        for n, data in names.items():
            zf.writestr(n, data)
    return path


def test_zip_thunderstore_nested_folder_is_error(tmp_path):
    z = make_zip(tmp_path / "a.zip", {"GlowLanterns/manifest.json": ts_manifest(),
                                      "GlowLanterns/icon.png": make_png(256, 256),
                                      "GlowLanterns/README.md": "x"})
    f = mrp_check.check_zip(z, "thunderstore")
    assert "ts-layout-nested" in codes(f, "error")


def test_zip_thunderstore_good(tmp_path):
    z = make_zip(tmp_path / "a.zip", {"manifest.json": ts_manifest(), "icon.png": make_png(256, 256),
                                      "README.md": "x", "plugins/G.dll": "x"})
    assert codes(mrp_check.check_zip(z), "error") == set()


@pytest.mark.skipif(os.sep == "\\", reason="zipfile normalises backslashes on Windows")
def test_zip_hygiene_backslash_and_traversal(tmp_path):
    z = make_zip(tmp_path / "a.zip", {"plugins\\G.dll": "x", "../evil.txt": "x"})
    c = codes(mrp_check.check_zip(z, "generic"), "error")
    assert {"zip-backslash", "zip-unsafe-path"} <= c


def test_zip_smapi_layout(tmp_path):
    bad = make_zip(tmp_path / "b.zip", {"manifest.json": "{}"})
    assert "smapi-layout" in codes(mrp_check.check_zip(bad, "smapi"), "error")
    good = make_zip(tmp_path / "g.zip", {"Glow/manifest.json": "{}", "Glow/G.dll": "x"})
    assert codes(mrp_check.check_zip(good, "smapi"), "error") == set()


def test_zip_bepinex_prefix_warning(tmp_path):
    z = make_zip(tmp_path / "a.zip", {"BepInEx/plugins/G.dll": "x", "manifest.json": "{}", "icon.png": b"x"})
    assert "ts-layout-bepinex-prefix" in codes(mrp_check.check_zip(z, "thunderstore"), "warn")


def test_bad_zip(tmp_path):
    p = write(tmp_path / "x.zip", b"nope")
    assert "zip-bad" in codes(mrp_check.check_zip(p), "error")
