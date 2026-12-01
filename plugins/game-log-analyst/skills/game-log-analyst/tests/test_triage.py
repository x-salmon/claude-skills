"""Triage: crash detection, dedupe, and the likely-cause / unclear / harmless sorting with stated reasons."""
from conftest import END, UTC, stamp_mtime

from gamelog import extract, timeline, triage
from gamelog.profiles import get_profile


def run_text(tmp_path, text, name="app.log", mods=()):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    stamp_mtime(path)
    prof = get_profile("generic")
    return extract.parse_log(prof, extract.spec_for(prof, name), path, name, int(END.timestamp() * 1000), UTC, None, mods)


def stamped(lines, start_s=0):
    return "".join("2026-11-30 12:%02d:%02d INFO-ish %s\n" % ((start_s + i) // 60, (start_s + i) % 60, t)
                   for i, t in enumerate(lines))


def group_for(result, needle):
    return next(g for g in result["groups"] if needle in g["message"])


def test_minecraft_crash_is_detected_and_ranked(run_fixture):
    events, run = run_fixture("minecraft/latest.log")
    result = triage.build_triage(events, [run], UTC)
    assert result["logs"][0]["verdict"] == "crash"
    assert group_for(result, "Game crashed")["verdict"] == "likely_cause"
    ticking = group_for(result, "Exception ticking world")
    assert ticking["verdict"] == "likely_cause" and ticking["mod"] == "coolmod"
    assert "stack trace runs through mod coolmod" in ticking["reason"]
    missing = group_for(result, "Big Hats")
    assert missing["verdict"] == "likely_cause" and "dependency" in missing["reason"]
    harmless = group_for(result, "Ambiguity")
    assert harmless["verdict"] == "probably_harmless" and "Brigadier" in harmless["reason"]
    assert result["groups"][0]["kind"] == "crash"  # the crash itself ranks first
    assert result["suspect_mods"][0]["mod"] in ("coolmod", "Big Hats", "Old Skin")
    assert {s["mod"] for s in result["suspect_mods"]} >= {"coolmod", "Big Hats", "Old Skin"}


def test_crash_report_names_suspect_mod(run_fixture):
    events, run = run_fixture("minecraft/crash-2026-11-30_12.00.14-client.txt")
    result = triage.build_triage(events, [run], UTC)
    assert result["logs"][0]["verdict"] == "crash"
    suspect = group_for(result, "Suspected mods")
    assert suspect["verdict"] == "likely_cause" and "suspect" in suspect["reason"]
    assert result["suspect_mods"][0]["mod"] == "Cool Mod"


def test_repeated_noise_that_the_game_survived_is_harmless(tmp_path):
    noise = ["WARN texture 7 missing"] * 25 + ["ERROR connection lost"] + ["info all fine"] * 60
    events, run = run_text(tmp_path, stamped(noise))
    result = triage.build_triage(events, [run], UTC)
    assert result["logs"][0]["verdict"] == "none_detected"
    warn = group_for(result, "texture")
    assert warn["count"] == 25 and warn["verdict"] == "probably_harmless"
    assert "Repeated 25 times" in warn["reason"] and "kept running" in warn["reason"]
    err = group_for(result, "connection lost")
    assert err["verdict"] == "unclear" and "did not end the session" in err["reason"]
    assert result["distinct_problems"] == 2


def test_dedupe_ignores_numbers_and_records_first_and_last(tmp_path):
    lines = ["ERROR item 11 not found", "ok", "ERROR item 912 not found", "ok", "ERROR item 3 not found", "ok"]
    events, run = run_text(tmp_path, stamped(lines))
    result = triage.build_triage(events, [run], UTC)
    assert len(result["groups"]) == 1
    g = result["groups"][0]
    assert g["count"] == 3 and g["first_line"] == 1 and g["last_line"] == 5
    assert g["first_ts"].startswith("2026-11-30T12:00:00") and g["last_ts"].startswith("2026-11-30T12:00:04")


def test_log_that_ends_on_an_error_is_a_possible_crash(tmp_path):
    lines = ["ok"] * 30 + ["WARN low memory", "ERROR out of video memory while loading level"]
    events, run = run_text(tmp_path, stamped(lines))
    result = triage.build_triage(events, [run], UTC)
    assert result["logs"][0]["verdict"] == "possible_crash"
    last = group_for(result, "video memory")
    assert last["verdict"] == "likely_cause" and "last moments" in last["reason"]
    assert group_for(result, "low memory")["verdict"] == "unclear"  # a warning near the end deserves a look only


def test_clean_shutdown_means_no_possible_crash(tmp_path):
    lines = ["ok"] * 5 + ["ERROR minor thing", "shutting down", "ok"]
    events, run = run_text(tmp_path, stamped(lines))
    result = triage.build_triage(events, [run], UTC)
    assert result["logs"][0]["verdict"] == "none_detected"


def test_early_error_is_not_blamed_for_a_late_crash(tmp_path):
    lines = ["ERROR old problem"] + ["ok"] * 200 + ["FATAL Segmentation fault"]
    events, run = run_text(tmp_path, stamped(lines))
    result = triage.build_triage(events, [run], UTC)
    assert group_for(result, "Segmentation")["verdict"] == "likely_cause"
    assert group_for(result, "old problem")["verdict"] == "unclear"


def test_triage_and_timeline_render_without_markup_injection(tmp_path):
    text = stamped(["ERROR `[evil](http://x)` | table break", "ok"])
    events, run = run_text(tmp_path, text)
    md = triage.render_markdown(triage.build_triage(events, [run], UTC))
    assert "'[evil](http://x)' \\| table break`" in md
    assert "`[evil]" not in md
    tl_md = timeline.render_markdown(timeline.build_timeline(events, [run], UTC))
    assert "## app.log" in tl_md and "[evil]" in tl_md and "| Time | Log | Event |" in tl_md


def test_timeline_has_sessions_mods_and_end_reason(run_fixture):
    events, run = run_fixture("bepinex/LogOutput.log")
    tl = timeline.build_timeline(events, [run], UTC)
    session = tl["runs"][0]["sessions"][0] if len(tl["runs"][0]["sessions"]) == 1 else tl["runs"][0]["sessions"][1]
    assert session["banner"].startswith("BepInEx 5.4.22.0")
    assert "Cool Plugin 1.0.0" in session["mods_loaded"]
    assert {p["kind"] for p in session["mod_problems"]} == {"missing_dependency", "mod_load_failed", "version_mismatch"}
    md = timeline.render_markdown(tl)
    assert "Mods seen:" in md and "mod failed to load" in md


def test_huge_log_keeps_its_last_errors_and_says_what_was_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(extract, "MAX_NOTICES", 10)
    lines = ["WARN noisy thing %d" % i for i in range(40)] + ["ERROR out of video memory while loading level"]
    events, run = run_text(tmp_path, stamped(lines))
    assert any("video memory" in e["message"] for e in events)  # the end survives the cap
    assert sum(run["dropped"].values()) == 31
    result = triage.build_triage(events, [run], UTC)
    assert result["logs"][0]["verdict"] == "possible_crash"
    assert "counted but not analysed" in triage.render_markdown(result)


def test_same_error_from_different_code_paths_is_one_group(tmp_path):
    from gamelog.triage import _group
    base = {"kind": "exception", "level": "error", "message": "NullReferenceException: x", "mod": "",
            "ts": None, "line": 1, "epoch_ms": None, "source": "a.log", "session": 0, "benign": False}
    events = [dict(base, line=1, detail={"trace": ["at Game.A ()"]}),
              dict(base, line=9, detail={"trace": ["at Game.B ()"]})]
    groups = _group(events, {"a.log": {"verdict": "none_detected"}})
    assert len(groups) == 1 and groups[0]["count"] == 2 and len(groups[0]["call_sites"]) == 2
