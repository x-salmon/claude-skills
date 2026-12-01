"""The command line, end to end: locate, snapshot, parse, triage, timeline."""
import json
import shutil
import subprocess
import sys

import pytest
from conftest import END, FIXTURES, SKILL, stamp_mtime

import gla

GLA = SKILL / "scripts" / "gla.py"


@pytest.fixture
def logs(tmp_path):
    """The fixture logs copied to a scratch folder, with a fixed last-write time."""
    dest = tmp_path / "game"
    for rel in ("minecraft/latest.log", "bepinex/LogOutput.log", "unity/Player.log"):
        src = FIXTURES / rel
        target = dest / src.parent.name / src.name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(str(src), str(target))
        stamp_mtime(target)
    return dest


def test_profiles_lists_every_profile(capsys):
    assert gla.main(["profiles"]) == 0
    out = capsys.readouterr().out
    for name in ("unity", "unreal", "minecraft", "source", "godot", "bepinex", "melonloader", "smapi", "bethesda",
                 "generic"):
        assert name in out


def test_locate_finds_logs_in_a_game_dir_and_reports_when_none(tmp_path, capsys):
    game = tmp_path / "Cool Game"
    (game / "BepInEx").mkdir(parents=True)
    shutil.copyfile(str(FIXTURES / "bepinex" / "LogOutput.log"), str(game / "BepInEx" / "LogOutput.log"))
    assert gla.main(["locate", "--profile", "bepinex", "--game-dir", str(game)]) == 0
    assert "LogOutput.log" in capsys.readouterr().out
    assert gla.main(["locate", "--profile", "bepinex", "--game-dir", str(tmp_path / "empty")]) == 1
    out = capsys.readouterr().out
    assert "searched" in out and "No logs found" in out


def test_locate_json(tmp_path, capsys, monkeypatch):
    # A game-folder-only profile with no Steam games and no --game-dir: nothing found, the reason is reported.
    monkeypatch.setattr("gamelog.steam.library_dirs", lambda: [])
    assert gla.main(["locate", "--profile", "bepinex", "--json", "--os", "windows"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data[0]["profile"] == "bepinex" and data[0]["skipped"]


def test_snapshot_then_parse_triage_timeline_from_the_snapshot(logs, tmp_path, capsys):
    snap = tmp_path / "snap"
    assert gla.main(["snapshot", "--file", str(logs / "minecraft" / "latest.log"),
                     "--file", str(logs / "unity" / "Player.log"), "--out", str(snap)]) == 0
    manifest = json.loads((snap / "manifest.json").read_text())
    assert {e["profile"] for e in manifest["logs"]} == {"minecraft", "unity"}  # auto-detected per file
    assert gla.main(["parse", "--snapshot", str(snap), "--tz", "utc"]) == 0
    events = json.loads((snap / "events.json").read_text())
    assert {e["game"] for e in events} == {"minecraft", "unity"}
    assert (snap / "events.csv").read_text(encoding="utf-8-sig").startswith("ts,epoch_ms")
    runs = json.loads((snap / "runs.json").read_text())
    assert {r["profile"] for r in runs} == {"minecraft", "unity"}
    capsys.readouterr()
    assert gla.main(["triage", "--snapshot", str(snap), "--tz", "utc"]) == 0
    assert "Log triage" in capsys.readouterr().out
    assert json.loads((snap / "triage.json").read_text())["counts"]["likely_cause"] >= 1
    assert gla.main(["timeline", "--snapshot", str(snap), "--tz", "utc"]) == 0
    assert "## latest.log" in (snap / "timeline.md").read_text()


def test_parse_straight_from_files_snapshots_first_and_filters(logs, tmp_path):
    out = tmp_path / "out"
    code = gla.main(["parse", "--file", str(logs / "bepinex" / "LogOutput.log"), "--out", str(out),
                     "--kinds", "mod_loaded,missing_dependency", "--mod", "Extra Mod"])
    assert code == 0 and (out / "manifest.json").exists()
    events = json.loads((out / "events.json").read_text())
    assert {e["kind"] for e in events} == {"mod_loaded", "missing_dependency"}


def test_log_dir_with_auto_profile(logs, tmp_path):
    out = tmp_path / "out"
    assert gla.main(["triage", "--log-dir", str(logs / "bepinex"), "--out", str(out)]) == 0
    assert (out / "triage.md").exists()


def test_anchor_pins_a_time_of_day_log(logs, tmp_path):
    out = tmp_path / "out"
    latest = str(logs / "minecraft" / "latest.log")
    assert gla.main(["parse", "--file", latest, "--out", str(out), "--tz", "utc",
                     "--anchor", "latest.log:1=2026-12-01T08:00:00Z"]) == 0
    events = json.loads((out / "events.json").read_text())
    assert events[0]["ts"].startswith("2026-12-01T08:00:00")


def test_errors_use_distinct_exit_codes(tmp_path, capsys):
    assert gla.main(["snapshot", "--file", str(tmp_path / "missing.log"), "--out", str(tmp_path / "o")]) == 1
    assert gla.main(["parse", "--snapshot", str(tmp_path / "nope")]) == 1
    assert gla.main(["parse", "--file", str(FIXTURES / "generic" / "app.log"), "--out", str(tmp_path / "o2"),
                     "--tz", "banana"]) == 2
    assert "error:" in capsys.readouterr().err


def test_script_runs_isolated_as_a_subprocess(logs, tmp_path):
    out = tmp_path / "iso"
    result = subprocess.run(
        [sys.executable, "-I", str(GLA), "triage", "--file", str(logs / "unity" / "Player.log"), "--out", str(out)],
        capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert "Crash!!!" in result.stdout
    assert (out / "logs" / "Player.log").exists()
