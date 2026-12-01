import json
import shutil
import subprocess

import pytest

import pt_scaffold


def scaffold(fixtures, name):
    return pt_scaffold.scaffold(fixtures / name)


def test_bepinex_mod_is_detected(fixtures):
    facts = scaffold(fixtures, "lantern_mod")
    assert (facts["kind"], facts["loader"]) == ("mod", "bepinex")
    assert facts["template"] == "PLAYTEST-mod.md"
    manifest = next(m for m in facts["manifests"] if m["kind"] == "bepinex")
    assert manifest["data"]["version"] == "1.2.0"
    assert manifest["data"]["dependencies"] == ["com.example.corelib"]


def test_debug_buttons_are_quoted_exactly(fixtures):
    labels = [d["command"] for d in scaffold(fixtures, "lantern_mod")["debug_commands"]]
    assert labels == ["Lantern: spawn lantern at feet", "Lantern: refill all oil"]


def test_config_keys_from_code_and_cfg_file(fixtures):
    entries = scaffold(fixtures, "lantern_mod")["config_keys"]
    defaults = {(c["file"], c["key"]): c["default"] for c in entries}
    assert defaults[("src/Plugin.cs", "Lantern/GlowRadius")] == "6.5f"
    assert defaults[("com.example.lanternmod.cfg", "Lantern/Flicker")] == "true"


def test_log_lines_come_from_source_with_locations(fixtures):
    facts = scaffold(fixtures, "lantern_mod")
    texts = {c["text"] for c in facts["log_calls"]}
    assert "LanternMod 1.2.0 loaded, 2 patches applied" in texts
    loaded = [c for c in facts["load_line_candidates"] if "loaded" in c["text"]]
    assert loaded and loaded[0]["file"] == "src/Plugin.cs" and loaded[0]["line"] > 0


def test_ui_strings_exclude_log_lines_and_include_localization(fixtures):
    facts = scaffold(fixtures, "lantern_mod")
    texts = {s["text"] for s in facts["user_visible_strings"]}
    assert "Lantern placed. Oil lasts 10 minutes." in texts
    assert "Oil Lantern" in texts
    assert "Spawned lantern at player position" not in texts


def test_features_come_from_readme_feature_section(fixtures):
    items = [f["text"] for f in scaffold(fixtures, "lantern_mod")["features_from_docs"]]
    assert "Lanterns burn oil for 10 minutes, then go dark" in items
    assert not any("Copy LanternMod.dll" in i for i in items)


def test_godot_game(fixtures):
    facts = scaffold(fixtures, "ember_trail")
    assert (facts["kind"], facts["loader"]) == ("game", "godot")
    cmds = {d["command"] for d in facts["debug_commands"]}
    assert "debug_skip_level" in cmds
    keys = {c["key"] for c in facts["config_keys"]}
    assert "audio/master_volume" in keys
    texts = {c["text"] for c in facts["log_calls"]}
    assert "Player hit with no shield" in texts
    assert "You were scorched! Find water." in {s["text"] for s in facts["user_visible_strings"]}


def test_plain_app(fixtures):
    facts = scaffold(fixtures, "notekeeper")
    assert (facts["kind"], facts["loader"]) == ("app", "none")
    texts = {c["text"] for c in facts["log_calls"]}
    assert {"Saved note to disk", "Could not open notes folder"} <= texts
    assert any("Export all notes" in f["text"] for f in facts["features_from_docs"])


def test_existing_playtest_is_flagged(fixtures):
    assert scaffold(fixtures, "lantern_mod")["existing_playtest"] is True
    assert scaffold(fixtures, "notekeeper")["existing_playtest"] is False


def test_no_commits_without_git_folder(fixtures):
    assert scaffold(fixtures, "notekeeper")["recent_commits"] == []


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_recent_commits_read_from_git(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    env = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
    for cmd in (["init", "-q"], ["add", "."], [*env, "commit", "-q", "-m", "feat: add lantern"]):
        subprocess.run(["git", "-C", str(tmp_path), *cmd], check=True, capture_output=True)
    commits = pt_scaffold.scaffold(tmp_path)["recent_commits"]
    assert commits[0]["subject"] == "feat: add lantern"


def test_fabric_and_rimworld_manifests(tmp_path):
    (tmp_path / "fabric.mod.json").write_text(json.dumps({"id": "demo", "name": "Demo", "version": "0.1.0"}))
    facts = pt_scaffold.scaffold(tmp_path)
    assert facts["loader"] == "fabric"
    rim = tmp_path / "rim" / "About"
    rim.mkdir(parents=True)
    (rim / "About.xml").write_text("<ModMetaData><name>Demo</name><packageId>ex.demo</packageId></ModMetaData>")
    assert pt_scaffold.scaffold(tmp_path / "rim")["loader"] == "rimworld"


def test_xml_with_entities_is_ignored(tmp_path):
    about = tmp_path / "About"
    about.mkdir()
    (about / "About.xml").write_text('<!DOCTYPE x [<!ENTITY a "b">]><ModMetaData><name>&a;</name></ModMetaData>')
    assert pt_scaffold.scaffold(tmp_path)["manifests"] == []


def test_not_a_folder_raises(tmp_path):
    with pytest.raises(ValueError):
        pt_scaffold.scaffold(tmp_path / "missing")


def test_markdown_rendering_lists_facts(fixtures):
    md = pt_scaffold.render_markdown(scaffold(fixtures, "lantern_mod"))
    assert "Lantern: spawn lantern at feet" in md and "PLAYTEST-mod.md" in md


def test_walk_skips_links_outside_project(tmp_path):
    import os
    import pytest
    import pt_scaffold
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("private")
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "ok.txt").write_text("fine")
    try:
        os.symlink(outside / "secret.txt", proj / "link.txt")
        os.symlink(outside, proj / "linkdir", target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks not permitted here")
    names = {p.name for p in pt_scaffold.walk(proj)}
    assert names == {"ok.txt"}
