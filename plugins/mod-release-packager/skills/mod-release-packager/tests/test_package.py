import hashlib
import json
import zipfile

import mrp
import mrp_check
import mrp_notes
import mrp_package
import mrp_project as mp
from conftest import make_png, write


def names(z):
    with zipfile.ZipFile(z) as zf:
        return sorted(zf.namelist())


def test_thunderstore_package_layout(ts_mod, tmp_path):
    out = tmp_path / "out"
    assert mrp.main(["package", str(ts_mod), "--target", "thunderstore", "--out", str(out)]) == 0
    z = out / "GlowLanterns-1.2.3-thunderstore.zip"
    n = names(z)
    assert {"manifest.json", "icon.png", "README.md", "CHANGELOG.md", "plugins/GlowLanterns.dll"} <= set(n)
    assert not any(x.startswith(("src/", "obj/")) or x.endswith((".cs", ".csproj")) for x in n)
    assert codes(mrp_check.check_zip(z), "error") == set()
    assert (out / "GlowLanterns-1.2.3-thunderstore-release-notes.md").read_text().count("First lantern") == 1


def codes(f, sev):
    return {x.code for x in f if x.severity == sev}


def test_zip_is_deterministic_and_sha_matches(ts_mod, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    mrp.main(["package", str(ts_mod), "--target", "thunderstore", "--out", str(a)])
    import os, time
    os.utime(ts_mod / "manifest.json", (time.time() + 5000, time.time() + 5000))
    mrp.main(["package", str(ts_mod), "--target", "thunderstore", "--out", str(b)])
    za, zb = a / "GlowLanterns-1.2.3-thunderstore.zip", b / "GlowLanterns-1.2.3-thunderstore.zip"
    assert za.read_bytes() == zb.read_bytes()
    digest = hashlib.sha256(za.read_bytes()).hexdigest()
    assert (a / (za.name + ".sha256")).read_text() == f"{digest}  {za.name}\n"


def test_epoch_timestamp(ts_mod, tmp_path):
    mrp.main(["package", str(ts_mod), "--target", "thunderstore", "--out", str(tmp_path), "--epoch", "1700000000"])
    with zipfile.ZipFile(tmp_path / "GlowLanterns-1.2.3-thunderstore.zip") as zf:
        assert zf.infolist()[0].date_time[0] == 2023


def test_secrets_and_pdb_excluded(ts_mod, tmp_path):
    write(ts_mod / "plugins" / "GlowLanterns.pdb", b"pdb")
    write(ts_mod / "config.json.bak", "x")
    write(ts_mod / "id_rsa", "key")
    out = tmp_path / "o"
    code = mrp.main(["package", str(ts_mod), "--target", "thunderstore", "--out", str(out)])
    assert code == 1  # secret-like file is a check error
    mrp.main(["package", str(ts_mod), "--target", "thunderstore", "--out", str(out), "--force"])
    n = names(out / "GlowLanterns-1.2.3-thunderstore.zip")
    assert "id_rsa" not in n and "plugins/GlowLanterns.pdb" not in n and "config.json.bak" not in n
    mrp.main(["package", str(ts_mod), "--target", "thunderstore", "--out", str(out), "--force", "--include-pdb"])
    assert "plugins/GlowLanterns.pdb" in names(out / "GlowLanterns-1.2.3-thunderstore.zip")


def test_package_blocked_by_errors(ts_mod, tmp_path, capsys):
    write(ts_mod / "icon.png", make_png(100, 100))
    assert mrp.main(["package", str(ts_mod), "--out", str(tmp_path / "o")]) == 1
    assert not (tmp_path / "o").exists() or not list((tmp_path / "o").glob("*.zip"))
    assert "256x256" in capsys.readouterr().err


def test_out_dir_inside_project_not_repackaged(ts_mod):
    mrp.main(["package", str(ts_mod), "--target", "thunderstore", "--out", str(ts_mod / "release")])
    mrp.main(["package", str(ts_mod), "--target", "thunderstore", "--out", str(ts_mod / "release")])
    assert not any(n.startswith("release/") for n in names(ts_mod / "release" / "GlowLanterns-1.2.3-thunderstore.zip"))


def test_generated_readme_when_missing(ts_mod, tmp_path):
    (ts_mod / "README.md").unlink()
    mrp.main(["package", str(ts_mod), "--target", "thunderstore", "--out", str(tmp_path), "--force"])
    with zipfile.ZipFile(tmp_path / "GlowLanterns-1.2.3-thunderstore.zip") as zf:
        assert "Lanterns that glow." in zf.read("README.md").decode()


def test_built_dll_picked_up(ts_mod, tmp_path):
    (ts_mod / "plugins" / "GlowLanterns.dll").unlink()
    write(ts_mod / "bin/Release/net48/GlowLanterns.dll", b"MZ\x00built")
    mrp.main(["package", str(ts_mod), "--target", "thunderstore", "--out", str(tmp_path)])
    assert "plugins/GlowLanterns.dll" in names(tmp_path / "GlowLanterns-1.2.3-thunderstore.zip")


def test_smapi_package_has_single_folder(smapi_mod, tmp_path):
    assert mrp.main(["package", str(smapi_mod), "--out", str(tmp_path)]) == 0
    z = tmp_path / "Glow_Lanterns-2.0.0-smapi.zip"
    n = names(z)
    assert "Glow_Lanterns/manifest.json" in n and all(x.startswith("Glow_Lanterns/") for x in n)
    assert codes(mrp_check.check_zip(z), "error") == set()


def test_nexus_wraps_bepinex_and_drops_thunderstore_files(ts_mod, tmp_path):
    assert mrp.main(["package", str(ts_mod), "--target", "nexus", "--out", str(tmp_path)]) == 0
    n = names(tmp_path / "GlowLanterns-1.2.3-nexus.zip")
    assert "BepInEx/plugins/GlowLanterns/plugins/GlowLanterns.dll" in n
    assert not any(x.endswith(("manifest.json", "icon.png")) for x in n)
    bb = (tmp_path / "GlowLanterns-1.2.3-nexus-description.bbcode").read_text()
    assert "[size=6][b]GlowLanterns[/b][/size]" in bb and "[list]" in bb


def test_workshop_stage_and_text(tmp_path):
    r = tmp_path / "w"
    write(r / "preview.png", make_png(512, 512))
    write(r / "workshop.json", json.dumps({"title": "Glow", "description": "# Glow\n\n**Bold** and `code`\n\n- one\n- two"}))
    write(r / "content/data.txt", "x")
    write(r / "content/.env", "SECRET=1")
    out = tmp_path / "o"
    assert mrp.main(["package", str(r), "--target", "workshop", "--out", str(out), "--appid", "123"]) == 1  # secret
    assert mrp.main(["package", str(r), "--target", "workshop", "--out", str(out), "--appid", "123", "--force"]) == 0
    stage = next(p for p in out.iterdir() if p.is_dir())
    files = sorted(p.relative_to(stage).as_posix() for p in stage.rglob("*") if p.is_file())
    assert files == ["content/data.txt"]
    desc = next(out.glob("*-description.txt")).read_text()
    assert "[h1]Glow[/h1]" in desc and "[b]Bold[/b]" in desc and "[list]" in desc
    vdf = next(out.glob("*workshop_item.vdf")).read_text()
    assert '"appid"\t"123"' in vdf and '"title"\t"Glow"' in vdf


def test_minecraft_jar(tmp_path):
    r = tmp_path / "m"
    write(r / "fabric.mod.json", json.dumps({"schemaVersion": 1, "id": "glowlanterns", "version": "1.0.0", "name": "G"}))
    jar = r / "build/libs/glowlanterns-1.0.0.jar"
    jar.parent.mkdir(parents=True)
    with zipfile.ZipFile(jar, "w") as zf:
        zf.writestr("fabric.mod.json", "{}")
    with zipfile.ZipFile(r / "build/libs/glowlanterns-1.0.0-sources.jar", "w") as zf:
        zf.writestr("a.java", "x")
    assert mrp.main(["package", str(r), "--out", str(tmp_path / "o")]) == 0
    assert (tmp_path / "o" / "G-1.0.0.jar").is_file() or list((tmp_path / "o").glob("*.jar"))
    assert len(list((tmp_path / "o").glob("*.jar"))) == 1


def test_minecraft_without_jar_fails(tmp_path):
    r = tmp_path / "m"
    write(r / "fabric.mod.json", json.dumps({"schemaVersion": 1, "id": "glowlanterns", "version": "1.0.0", "name": "G"}))
    assert mrp.main(["package", str(r), "--out", str(tmp_path / "o")]) == 1


def test_detect_cli_json(ts_mod, capsys):
    assert mrp.main(["detect", str(ts_mod), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["primary"] == "thunderstore" and data["package"] == "thunderstore"


def test_check_cli_exit_codes(ts_mod, capsys):
    assert mrp.main(["check", str(ts_mod)]) == 0
    write(ts_mod / "note.txt", "C:\\Users\\" + chr(82) + "ealPerson\\x")
    assert mrp.main(["check", str(ts_mod)]) == 0
    assert mrp.main(["check", str(ts_mod), "--strict"]) == 2
    write(ts_mod / "icon.png", make_png(10, 10))
    assert mrp.main(["check", str(ts_mod)]) == 1


# ---------------- markdown conversion

def test_bbcode_nexus():
    out = mrp_notes.md_to_bbcode("## Title\n\nText with *em* and [site](https://example.invalid).\n\n1. a\n2. b\n\n```\ncode\n```\n---\n", "nexus")
    assert "[size=5][b]Title[/b][/size]" in out and "[i]em[/i]" in out
    assert "[url=https://example.invalid]site[/url]" in out
    assert "[list]\n[*] a\n[*] b\n[/list]" in out and "[code]code[/code]" in out and "[line]" in out


def test_bbcode_inline_code_is_not_formatted():
    out = mrp_notes.md_to_bbcode("use `**x**` now", "steam")
    assert "[code]**x**[/code]" in out
