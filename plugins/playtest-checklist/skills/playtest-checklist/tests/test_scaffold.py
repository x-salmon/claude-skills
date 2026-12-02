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


# ---- custom mod loader (interface entry point, XML manifest) ----

def test_interface_loader_mod_is_detected_from_manifest_and_source(fixtures):
    facts = scaffold(fixtures, "glow_mod")
    assert (facts["kind"], facts["loader"]) == ("mod", "imod")
    manifest = next(m for m in facts["manifests"] if m["file"] == "mod/manifest.xml")
    assert manifest["data"]["version"] == "2.0.1"
    assert manifest["data"]["id"] == "glowmod"
    assert manifest["also_in"] == ["package/Glow/manifest.xml"]  # copies are folded in


def test_debug_label_is_found_when_the_id_is_not_a_literal(fixtures):
    labels = [d["command"] for d in scaffold(fixtures, "glow_mod")["debug_commands"]]
    assert labels == ["Glow: lamp now", "Glow: dim all"]


def test_config_define_gets_its_on_screen_label(fixtures):
    config = {c["key"]: c for c in scaffold(fixtures, "glow_mod")["config_keys"]}
    assert config["radius"]["default"] == "100"
    assert config["radius"]["label"] == "Glow radius (%)"
    assert config["hush"]["label"] == "Quiet glow"


def test_joined_log_text_marks_variables(fixtures):
    texts = {c["text"] for c in scaffold(fixtures, "glow_mod")["log_calls"]}
    assert "[GlowMod] {…} failed: {…}" in texts
    assert "Lamp table missing, using defaults: {…}" in texts


def test_duplicate_checkouts_tooling_and_other_languages_are_skipped(fixtures):
    facts = scaffold(fixtures, "glow_mod")
    assert not any("duplicate checkout" in c["text"] for c in facts["log_calls"])
    assert not any("art tooling" in c["text"] for c in facts["log_calls"])
    texts = [s["text"] for s in facts["user_visible_strings"]]
    assert "Leuchtradius (%)" not in texts
    assert texts.count("The lamp hums softly.") == 1  # package copy folded in
    assert "lamp tick" not in texts  # guard labels are not screen text
    loc = next(s for s in facts["user_visible_strings"] if s["key"] == "toast_lit")
    assert loc["line"] == 4


# ---- .NET desktop apps ----

def test_wpf_app_is_detected_from_csproj(fixtures):
    facts = scaffold(fixtures, "tray_clock")
    assert (facts["kind"], facts["loader"]) == ("app", "wpf")
    data = next(m["data"] for m in facts["manifests"] if m["kind"] == "dotnet")
    assert (data["assembly"], data["version"], data["target"]) == ("TrayClock", "0.3.0", "net48")
    assert facts["known_log_locations"]


def test_xaml_and_code_ui_strings_are_collected(fixtures):
    facts = scaffold(fixtures, "tray_clock")
    texts = {s["text"] for s in facts["user_visible_strings"]}
    assert {"Show seconds", "Alarm time", "Snooze", "Quit clock",
            "Clock could not save its settings."} <= texts
    assert "{Binding Label}" not in texts
    assert facts["screens"] == [{"file": "src/MainWindow.xaml", "class": "TrayClock.MainWindow",
                                 "title": "Clock Options"}]


def test_settings_keys_and_data_files_are_reported(fixtures):
    facts = scaffold(fixtures, "tray_clock")
    assert "showSeconds" in {c["key"] for c in facts["config_keys"]}
    assert "clock-settings.json" in {d["text"] for d in facts["data_locations"]}


def test_truncation_is_reported(tmp_path):
    lines = [f'    var a{i} = new MenuItem {{ Header = "Entry number {i}" }};' for i in range(200)]
    (tmp_path / "App.cs").write_text("class A {\n" + "\n".join(lines) + "\n}\n", encoding="utf-8")
    facts = pt_scaffold.scaffold(tmp_path)
    assert facts["truncated"]["user_visible_strings"] == 200
    assert "NOTE: user_visible_strings" in pt_scaffold.render_markdown(facts)
