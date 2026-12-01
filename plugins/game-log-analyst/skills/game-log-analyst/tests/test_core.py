"""Clock, attribution, snapshot and output basics."""
import json
import os
from datetime import timezone

import pytest
from conftest import END, stamp_mtime

from gamelog import clock, output, snapshot
from gamelog.attrib import ModIndex, attribute
from gamelog.model import FoundLog


def test_dayclock_counts_midnights_but_not_thread_jitter():
    c = clock.DayClock()
    a = c.feed(23 * 3_600_000 + 59 * 60_000)
    b = c.feed(23 * 3_600_000 + 58 * 60_000 + 59_000)  # a few seconds back: out-of-order threads
    d = c.feed(5_000)                                    # past midnight
    assert b - a == -1_000 and d - a == 60_000 + 5_000 and c.day == 1


def test_anchor_shift_and_skew():
    anchor = clock.Anchor(clock.ANCHOR_MTIME, 1_000_000_000)
    assert clock.shift_for(anchor, 5_000, None) == 999_995_000
    with pytest.raises(ValueError):
        clock.shift_for(anchor, None, None)
    # a log clock 2 h ahead of UTC wall time
    shift = clock.shift_for(clock.Anchor("mtime", 12 * 3_600_000), 14 * 3_600_000, None)
    assert clock.format_skew(clock.clock_skew_ms(shift, 14 * 3_600_000, timezone.utc)) == "+2h00m"


def test_parse_tz_and_local_time_text():
    assert clock.parse_tz("utc") is timezone.utc and clock.parse_tz(None) is None
    assert clock.parse_tz("+05:30").utcoffset(None).total_seconds() == 19800
    with pytest.raises(ValueError):
        clock.parse_tz("banana")
    assert clock.parse_local("2026-11-30T12:00:00Z").timestamp() == END.timestamp()
    with pytest.raises(ValueError):
        clock.parse_local("yesterday")


def test_attribution_prefers_known_mods_and_ignores_game_code():
    index = ModIndex()
    index.add("Cool Mod", "com.author.coolmod", "1.0")
    trace = ["at net.minecraft.world.World.tick(World.java:10)",
             "at com.author.coolmod.Ticker.run(Ticker.java:3)"]
    mod, why = attribute("boom", trace, index)
    assert mod == "Cool Mod" and "stack trace" in why
    assert attribute("boom", ["at net.minecraft.world.World.tick(World.java:10)"], index) == ("", "")
    assert attribute("failed in C:\\Games\\mods\\CoolMod\\x.lua line 2", [], index)[0] == "Cool Mod"
    assert attribute("CoolMod broke", [], index) == ("Cool Mod", "named in the message")
    assert attribute("x", ["at CoolMod.Foo.Bar()"], index, extra_infra=["coolmod"]) == ("", "")


def _found(path, profile="generic"):
    st = os.stat(str(path))
    return FoundLog(profile, "log", path, st.st_size, st.st_mtime_ns)


def test_snapshot_copies_whole_lines_and_records_mtime(tmp_path):
    src = tmp_path / "game.log"
    src.write_bytes(b"line one\nline two\nhalf a li")
    stamp_mtime(src)
    out = tmp_path / "snap"
    manifest = snapshot.snapshot([_found(src)], out, "generic")
    entry = manifest["logs"][0]
    assert entry["source_mtime_ms"] == int(END.timestamp() * 1000)
    assert entry["bytes"] == len(b"line one\nline two\nhalf a li")  # not live: the last line is complete as is
    assert (out / "logs" / "game.log").read_bytes() == src.read_bytes()
    assert entry["live"] is False and len(entry["sha256"]) == 64
    assert snapshot.load_manifest(out)["logs"][0]["copy"] == "logs/game.log"


def test_snapshot_drops_partial_line_only_while_the_file_grows(tmp_path, monkeypatch):
    src = tmp_path / "live.log"
    src.write_bytes(b"one\ntwo\nthr")
    real_fstat = os.fstat
    calls = {"n": 0}

    def growing(fd):
        st = real_fstat(fd)
        calls["n"] += 1
        if calls["n"] < 2:
            return st
        return os.stat_result((st.st_mode, st.st_ino, st.st_dev, st.st_nlink, st.st_uid, st.st_gid,
                               st.st_size + 5, st.st_atime, st.st_mtime, st.st_ctime))
    monkeypatch.setattr(snapshot.os, "fstat", growing)
    entry = snapshot.copy_log(_found(src), tmp_path / "copy.log")
    assert entry["live"] is True and entry["partial_line_bytes_dropped"] == 3
    assert (tmp_path / "copy.log").read_bytes() == b"one\ntwo\n"


def test_snapshot_refuses_to_overwrite_the_source_and_bad_manifests(tmp_path):
    src = tmp_path / "a.log"
    src.write_text("x\n")
    with pytest.raises(ValueError):
        snapshot.copy_log(_found(src), src)
    with pytest.raises(FileNotFoundError):
        snapshot.snapshot([], tmp_path / "o", "auto")
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "manifest.json").write_text(json.dumps(
        {"logs": [{"role": "log", "profile": "generic", "copy": "logs/../../evil", "source_mtime_ms": 1}]}))
    with pytest.raises(ValueError):
        snapshot.load_manifest(tmp_path / "bad")


def test_safe_name_removes_odd_characters():
    assert snapshot.safe_name("crash (1) é.txt") == "crash _1_ _.txt"
    assert snapshot.safe_name("CON.log").startswith("_")
    assert snapshot.COPY_RE.fullmatch("logs/" + snapshot.safe_name("..weird name!.log"))


def test_csv_cells_cannot_run_as_formulas(tmp_path):
    event = {k: "" for k in ("ts", "epoch_ms", "ts_quality", "game", "source", "line", "log_id", "session", "kind",
                             "level", "mod", "benign", "message")}
    event.update(message="=HYPERLINK(\"x\")", benign=True)
    output.write_events([event], tmp_path)
    text = (tmp_path / "events.csv").read_text(encoding="utf-8-sig")
    assert "'=HYPERLINK" in text and "true" in text
