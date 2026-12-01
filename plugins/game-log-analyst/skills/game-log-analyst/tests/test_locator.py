"""The log locator: per-OS paths, Steam libraries, Proton prefixes and Unity's LocalLow."""
from pathlib import Path

from gamelog.locator import LocateContext, candidate_dirs, locate
from gamelog.profiles import get_profile
from gamelog.steam import parse_library_folders


def touch(path: Path, text="x\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def ctx(tmp_path, os_name, **kw):
    kw.setdefault("steam_libs", [])
    return LocateContext(os_name=os_name, home=tmp_path / "home", env={}, **kw)


def test_unity_windows_uses_locallow(tmp_path):
    log = touch(tmp_path / "home" / "AppData" / "LocalLow" / "ExampleCo" / "CoolGame" / "Player.log")
    res = locate(get_profile("unity"), ctx(tmp_path, "windows", company="ExampleCo", game="CoolGame"))
    assert [f.path for f in res["found"]] == [log]


def test_unity_linux_and_mac_paths(tmp_path):
    linux = touch(tmp_path / "home" / ".config" / "unity3d" / "ExampleCo" / "CoolGame" / "Player.log")
    mac = touch(tmp_path / "home" / "Library" / "Logs" / "ExampleCo" / "CoolGame" / "Player.log")
    kw = dict(company="ExampleCo", game="CoolGame")
    assert [f.path for f in locate(get_profile("unity"), ctx(tmp_path, "linux", **kw))["found"]] == [linux]
    assert [f.path for f in locate(get_profile("unity"), ctx(tmp_path, "mac", **kw))["found"]] == [mac]


def test_unity_under_proton_prefix(tmp_path):
    lib = tmp_path / "steam"
    user = lib / "steamapps" / "compatdata" / "12345" / "pfx" / "drive_c" / "users" / "steamuser"
    log = touch(user / "AppData" / "LocalLow" / "ExampleCo" / "CoolGame" / "Player.log")
    res = locate(get_profile("unity"), ctx(tmp_path, "linux", company="ExampleCo", game="CoolGame",
                                           steam_libs=[lib], app_id="12345"))
    assert [f.path for f in res["found"]] == [log]
    assert any("Proton prefix 12345" in origin for origin, _ in res["searched"])
    other = locate(get_profile("unity"), ctx(tmp_path, "linux", company="ExampleCo", game="CoolGame",
                                             steam_libs=[lib], app_id="999"))
    assert other["found"] == []


def test_loader_logs_are_found_in_the_steam_game_folder(tmp_path):
    lib = tmp_path / "steam"
    game = lib / "steamapps" / "common" / "Cool Game"
    bep = touch(game / "BepInEx" / "LogOutput.log")
    mel = touch(game / "MelonLoader" / "Latest.log")
    c = ctx(tmp_path, "windows", steam_libs=[lib], steam_name="Cool Game")
    assert [f.path for f in locate(get_profile("bepinex"), c)["found"]] == [bep]
    assert [f.path for f in locate(get_profile("melonloader"), c)["found"]] == [mel]


def test_unreal_save_logs_and_globbed_game_dir(tmp_path):
    game = tmp_path / "games" / "Cool Game"
    log = touch(game / "CoolGame" / "Saved" / "Logs" / "CoolGame.log")
    res = locate(get_profile("unreal"), ctx(tmp_path, "linux", game_dirs=[str(game)]))
    assert [f.path for f in res["found"]] == [log]


def test_smapi_godot_papyrus_minecraft_standard_places(tmp_path):
    home = tmp_path / "home"
    smapi = touch(home / ".config" / "StardewValley" / "ErrorLogs" / "SMAPI-latest.txt")
    godot = touch(home / ".local" / "share" / "godot" / "app_userdata" / "CoolGame" / "logs" / "godot.log")
    mc = touch(home / ".minecraft" / "logs" / "latest.log")
    crash = touch(home / ".minecraft" / "crash-reports" / "crash-2026-11-30_12.00.14-client.txt")
    assert locate(get_profile("smapi"), ctx(tmp_path, "linux"))["found"][0].path == smapi
    assert locate(get_profile("godot"), ctx(tmp_path, "linux", game="CoolGame"))["found"][0].path == godot
    found = {f.path for f in locate(get_profile("minecraft"), ctx(tmp_path, "linux"))["found"]}
    assert found == {mc, crash}
    docs = touch(home / "Documents" / "My Games" / "Cool RPG" / "Logs" / "Script" / "Papyrus.0.log")
    res = locate(get_profile("bethesda"), ctx(tmp_path, "windows", game="Cool RPG"))
    assert [f.path for f in res["found"]] == [docs]


def test_missing_inputs_are_reported_not_guessed(tmp_path):
    res = locate(get_profile("unity"), ctx(tmp_path, "windows"))
    assert res["found"] == [] and res["skipped"]
    assert "needs --" in res["skipped"][0][1]
    dirs, skipped = candidate_dirs(["game:{game_dir}/logs"], ctx(tmp_path, "windows"))
    assert dirs == [] and skipped[0][1].startswith("needs --game-dir")


def test_library_folders_vdf_is_parsed():
    vdf = '"libraryfolders"\n{\n\t"0"\n\t{\n\t\t"path"\t\t"D:\\\\SteamLibrary"\n\t}\n}\n'
    assert parse_library_folders(vdf) == [Path("D:\\SteamLibrary")]
