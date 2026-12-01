"""One test group per profile, plus the generic fallback, each against an invented fixture log."""
from datetime import datetime, timezone

from conftest import FIXTURES, UTC, kinds, ms

from gamelog.profiles import PROFILES, detect_profile


def test_unity_player_log(run_fixture):
    events, run = run_fixture("unity/Player.log", mods=["CoolMod"])
    assert run["profile"] == "unity" and run["clock"] == "none"
    assert kinds(events, "session")[0]["detail"]["engine_version"] == "2021.3.8f1"
    benign = [e for e in events if e["benign"]]
    assert len(benign) == 2 and "optional native libraries" in benign[0]["detail"]["note"]
    exc = kinds(events, "exception")[0]
    assert exc["detail"]["exception"] == "NullReferenceException"
    assert len(exc["detail"]["trace"]) >= 2
    assert exc["mod"] == "CoolMod" and "stack trace" in exc["detail"]["mod_reason"]
    assert kinds(events, "crash")[0]["message"] == "Crash!!!"
    assert [e for e in kinds(events, "warning") if not e["benign"]][0]["message"].startswith("WARNING: Shader")
    assert all(e["ts"] is None and e["ts_quality"] == "none" for e in events)


def test_unity_exception_not_blamed_on_mod_without_evidence(run_fixture):
    events, _ = run_fixture("unity/Player.log")
    assert kinds(events, "exception")[0]["mod"] == ""


def test_unreal_log_is_utc_and_groups_callstack(run_fixture):
    events, run = run_fixture("unreal/CoolGame.log")
    assert run["profile"] == "unreal"
    session = kinds(events, "session")[0]
    assert session["epoch_ms"] == ms(2026, 11, 30, 12, 0, 0, 100)
    assert session["ts_quality"] == "stamped"
    crash = kinds(events, "crash")[0]
    assert crash["epoch_ms"] == ms(2026, 11, 30, 12, 0, 9)
    assert len(crash["detail"]["trace"]) == 2 and "AHat::Tick" in crash["detail"]["trace"][0]
    assert kinds(events, "mod_loaded")[0]["mod"] == "BigHats"
    assert [e["message"] for e in kinds(events, "error")] == ["LogTemp: Failed to spawn actor BP_Hat"]
    assert kinds(events, "warning")[0]["detail"]["category"] == "LogStreaming"


def test_minecraft_latest_log_fabric(run_fixture):
    events, run = run_fixture("minecraft/latest.log")
    assert run["profile"] == "minecraft" and run["clock"] == "time_of_day"
    assert run["end_ms"] == ms(2026, 11, 30, 12, 0, 0) and run["skew"] == "+0h00m"
    assert len(kinds(events, "session")) == 1
    assert "Player1" not in str(events)  # the account name is never kept
    assert [e["mod"] for e in kinds(events, "mod_loaded")] == ["coolmod", "fabric-api"]
    missing = kinds(events, "missing_dependency")[0]
    assert missing["mod"] == "Big Hats" and missing["detail"]["dependency"] == "examplelib"
    wrong = kinds(events, "version_mismatch")[0]
    assert wrong["mod"] == "Old Skin" and wrong["detail"]["actual"] == "2.1.0"
    mixin = kinds(events, "mod_load_failed")[0]
    assert mixin["mod"] == "coolmod" and mixin["detail"]["mod_reason"] == "mixin config"
    npe = [e for e in kinds(events, "error") if e["message"] == "Exception ticking world"][0]
    assert npe["mod"] == "coolmod" and "com.example.coolmod" in npe["detail"]["mod_reason"]
    assert any(e["benign"] and "Brigadier" in e["detail"]["note"] for e in events)
    assert kinds(events, "crash")[0]["detail"]["report"].endswith("client.txt")


def test_minecraft_crash_report(run_fixture):
    events, run = run_fixture("minecraft/crash-2026-11-30_12.00.14-client.txt")
    assert run["role"] == "crash_report"
    crash = kinds(events, "crash")[0]
    assert crash["epoch_ms"] == ms(2026, 11, 30, 12, 0, 14) and crash["ts_quality"] == "header"
    exc = kinds(events, "exception")[0]
    assert exc["mod"] == "Cool Mod"
    assert kinds(events, "mod_suspected")[0]["detail"]["suspects"] == ["Cool Mod"]
    assert {e["mod"] for e in kinds(events, "mod_loaded")} == {"Cool Mod", "Fabric API"}


def test_source_server_log_with_sourcemod_and_lua(run_fixture):
    events, run = run_fixture("source/L1130000.log", mods=["cooladdon"])
    assert run["profile"] == "source" and run["clock"] == "datetime"
    assert kinds(events, "session")[0]["epoch_ms"] == ms(2026, 11, 30, 12, 0, 0)
    dep = kinds(events, "missing_dependency")[0]
    assert dep["mod"] == "badplugin"
    assert kinds(events, "mod_load_failed")[0]["mod"] == "oldplugin"
    lua = kinds(events, "exception")[0]
    assert lua["mod"] == "cooladdon" and len(lua["detail"]["trace"]) == 2
    assert kinds(events, "shutdown")
    assert any(e["benign"] for e in events)


def test_godot_log(run_fixture):
    events, run = run_fixture("godot/godot.log", mods=["coolmod"])
    assert run["profile"] == "godot" and run["clock"] == "none"
    assert kinds(events, "session")[0]["detail"]["engine_version"].startswith("4.2.1")
    errors = [e for e in kinds(events, "error") if not e["benign"]]
    assert errors[0]["mod"] == "coolmod" and "at: load" in errors[0]["detail"]["trace"][0]
    script = kinds(events, "exception")[0]
    assert script["mod"] == "coolmod" and "hat.gd" in script["detail"]["trace"][0]
    harmless = [e for e in events if e["benign"]]
    assert len(harmless) == 2 and "closes" in harmless[0]["detail"]["note"]


def test_bepinex_log(run_fixture):
    events, run = run_fixture("bepinex/LogOutput.log")
    assert run["profile"] == "bepinex"
    assert run["start"].startswith("2026-11-30T12:00:00")  # from the banner date
    assert kinds(events, "session")[0]["detail"]["game"] == "CoolGame"
    assert [e["mod"] for e in kinds(events, "mod_loaded")] == ["Cool Plugin", "Hat Plugin"]
    assert kinds(events, "missing_dependency")[0]["mod"] == "Broken Plugin"
    assert "com.example.lib" in kinds(events, "missing_dependency")[0]["detail"]["dependency"]
    assert kinds(events, "mod_load_failed")[0]["mod"] == "Bad Plugin"
    assert kinds(events, "version_mismatch")[0]["mod"] == "Old Plugin"
    tagged = [e for e in kinds(events, "error") if e["mod"] == "Cool Plugin"]
    assert tagged and tagged[0]["detail"]["mod_reason"] == "loader tag [Cool Plugin]"
    unity_log = kinds(events, "exception")[0]
    assert unity_log["mod"] == "Hat Plugin" and "stack trace" in unity_log["detail"]["mod_reason"]


def test_melonloader_log(run_fixture):
    events, run = run_fixture("melonloader/Latest.log")
    assert run["profile"] == "melonloader" and run["clock"] == "time_of_day"
    assert kinds(events, "session")[0]["detail"]["loader_version"] == "0.6.1"
    assert [e["mod"] for e in kinds(events, "mod_loaded")] == ["Cool Mod", "Hat Mod"]
    assert kinds(events, "missing_dependency")[0]["mod"] == "Broken Mod"
    cool = [e for e in kinds(events, "error") if e["mod"] == "Cool Mod"]
    assert cool and cool[0]["message"] == "Failed to spawn hat"
    exc = kinds(events, "exception")[0]
    assert exc["mod"] == "Hat Mod" and "stack trace" in exc["detail"]["mod_reason"]
    assert kinds(events, "warning")[0]["mod"] == "Hat Mod"
    assert run["end_ms"] == ms(2026, 11, 30, 12, 0, 0, 0) + 0


def test_smapi_log(run_fixture):
    events, run = run_fixture("smapi/SMAPI-latest.txt")
    assert run["profile"] == "smapi"
    assert kinds(events, "session")[0]["detail"]["game_version"] == "1.5.6"
    assert [e["mod"] for e in kinds(events, "mod_loaded")] == ["Content Patcher", "Cool Mod", "Hat Mod"]
    needs = kinds(events, "missing_dependency")[0]
    assert needs["mod"] == "Fancy Mod" and needs["detail"]["dependency"] == "Example Lib"
    assert kinds(events, "version_mismatch")[0]["mod"] == "Old Mod"
    assert not any(e["message"].startswith("Skipped mods") for e in events)
    crashed = [e for e in kinds(events, "error") if e["message"].startswith("Mod crashed")][0]
    assert crashed["mod"] == "Cool Mod" and "stack trace" in crashed["detail"]["mod_reason"]
    assert kinds(events, "crash")[0]["message"].startswith("The game crashed")
    assert [e for e in kinds(events, "error") if e["message"] == "Failed to load texture"][0]["mod"] == "Cool Mod"


def test_bethesda_papyrus_log(run_fixture):
    events, run = run_fixture("bethesda/Papyrus.0.log", mods=["CoolMod"])
    assert run["profile"] == "bethesda" and run["clock"] == "datetime"
    session = kinds(events, "session")[0]
    assert session["epoch_ms"] == ms(2026, 11, 30, 0, 0, 0)  # 12:00:00AM is midnight
    err = kinds(events, "error")[0]
    assert err["epoch_ms"] == ms(2026, 11, 30, 12, 5, 30)  # 12:05:30PM is just after noon
    assert err["mod"] == "CoolMod" and err["detail"]["mod_reason"] == "named in the message"
    assert "CoolMod_Quest" in err["detail"]["scripts"] and len(err["detail"]["trace"]) == 2
    stale = [e for e in events if e["benign"]][0]
    assert "no longer" in stale["message"] and "harmless" in stale["detail"]["note"]
    assert [e["message"] for e in kinds(events, "warning") if not e["benign"]] == ["Something else odd happened"]


def test_generic_fallback_iso_timestamps_and_python_traceback(run_fixture):
    events, run = run_fixture("generic/app.log", profile="generic")
    assert run["detected_format"] == "iso" and run["clock"] == "datetime"
    assert kinds(events, "warning")[0]["epoch_ms"] == ms(2026, 11, 30, 12, 0, 1) - 0
    tb = kinds(events, "exception")[0]
    assert tb["detail"]["trace"][-1] == "ValueError: boom" and len(tb["detail"]["trace"]) == 3
    assert kinds(events, "error")[0]["message"].endswith("Request failed")
    assert kinds(events, "crash")[0]["epoch_ms"] == ms(2026, 11, 30, 12, 0, 4)


def test_generic_fallback_time_of_day_crosses_midnight(run_fixture):
    events, run = run_fixture("generic/clock-only.log", profile="generic")
    assert run["detected_format"] == "tod" and run["clock"] == "time_of_day"
    by_msg = {e["message"].split()[0]: e for e in events}
    gap = by_msg["WARNING"]["epoch_ms"] - by_msg["ERROR"]["epoch_ms"]
    assert gap == 15_000  # 23:59:55 -> 00:00:10 across midnight
    assert by_msg["WARNING"]["epoch_ms"] == ms(2026, 11, 30, 12, 0, 0)  # newest line = last write


def test_generic_fallback_untimed_text(run_fixture):
    events, run = run_fixture("generic/plain.txt", profile="generic")
    assert run["detected_format"] == "none" and run["clock"] == "none"
    assert [e["kind"] for e in events] == ["error", "warning"]
    assert events[0]["detail"]["trace"] == ["caused by: permission denied"]
    assert all(e["epoch_ms"] is None for e in events)


def test_every_profile_is_registered_and_detected_from_its_fixture():
    assert set(PROFILES) == {"unity", "unreal", "minecraft", "source", "godot", "bepinex", "melonloader",
                             "smapi", "bethesda", "generic"}
    from conftest import FIXTURES
    from gamelog import extract
    expected = {"unity/Player.log": "unity", "unreal/CoolGame.log": "unreal", "minecraft/latest.log": "minecraft",
                "minecraft/crash-2026-11-30_12.00.14-client.txt": "minecraft", "source/L1130000.log": "source",
                "godot/godot.log": "godot", "bepinex/LogOutput.log": "bepinex",
                "melonloader/Latest.log": "melonloader", "smapi/SMAPI-latest.txt": "smapi",
                "bethesda/Papyrus.0.log": "bethesda", "generic/app.log": "generic",
                "generic/plain.txt": "generic"}
    for rel, name in expected.items():
        path = FIXTURES / rel
        assert detect_profile(path.name, extract.head_lines(path)).name == name, rel


def test_unity_bracketed_logger_levels_are_classified():
    from gamelog.profiles import get_profile
    unity = get_profile("unity")
    spec = unity.sources()[0]
    err = unity.match(spec, "", "[16:33:33] [0] [1.93] [Exception] [Unity | Error] Object reference not set")
    warn = unity.match(spec, "", "[Warning: ExampleMod] Config value missing, using default")
    info = unity.match(spec, "", "[Info   : ExampleMod] Loaded 3 items")
    assert err.level == "error" and warn.level == "warning" and info is None


def test_repeats_differing_only_in_names_or_hashes_group_together():
    from gamelog.timeline import normalize
    assert normalize("Requested creation of existing team 'team-1a2b3c4d:0'") == \
        normalize("Requested creation of existing team 'team-9f8e7d6c:0'")
    assert normalize("Codepoint '41a' declared in textures/o/0a1b2c3d4e5f60718293a4b5.png") == \
        normalize("Codepoint 'b22c' declared in textures/o/ffeeddccbbaa998877665544.png")


def test_second_precision_logs_do_not_gain_invented_milliseconds():
    from gamelog import clock
    anchor = clock.Anchor(kind="mtime", epoch_ms=1_700_000_000_646, line=None)
    shift = clock.shift_for(anchor, newest_log_ms=43_200_000, line_log_ms=None)
    assert (43_200_000 + shift) % 1000 == 0


def test_unity_leading_time_of_day_is_read():
    from gamelog.profiles import get_profile
    unity = get_profile("unity")
    p = unity.split_line(unity.sources()[0], "[16:33:33] [0] [1.93] [Exception] [Unity | Error] boom")
    assert p.tod_ms == ((16 * 60 + 33) * 60 + 33) * 1000 and p.message.startswith("[0]")


def test_bepinex6_banner_under_preloader_tag_and_loader_tags(run_fixture):
    events, run = run_fixture("bepinex/LogOutput-v6.log")
    assert run["profile"] == "bepinex" and run["sessions"] == 1
    assert run["start_ms"] is not None  # "2026/5/22 8:53:40" is year-first
    assert [e["mod"] for e in kinds(events, "mod_loaded")] == ["Cool Plugin"]
    problems = [e for e in events if e["kind"] in ("error", "exception", "warning")]
    # Il2CppInterop, BepInExPluginProvider and Detour are the loader: only the plugin's own error is blamed
    assert [e["mod"] for e in problems].count("Cool Plugin") == 1 and sum(1 for e in problems if e["mod"]) == 1
    crash = kinds(events, "crash")[0]
    assert "chainloader" in crash["message"] and "may have kept running" in crash["detail"]["note"]


def test_bepinex_log_opening_on_a_fatal_line_is_still_bepinex(run_fixture):
    events, run = run_fixture("bepinex/fatal-first.log")
    assert run["profile"] == "bepinex"
    assert len(kinds(events, "crash")) == 1 and len(kinds(events, "exception")) == 1


def test_papyrus_time_only_stamps_and_missing_store_notice(run_fixture):
    events, run = run_fixture("bethesda/Papyrus-starfield.0.log")
    assert run["profile"] == "bethesda" and run["clock"] == "time_of_day"
    assert [e["message"][:17] for e in kinds(events, "warning")] == ["Cannot open store", "Something odd"]
    assert kinds(events, "error")[0]["detail"]["scripts"] == ["CoolQuestScript"]


def test_papyrus_excerpt_without_header_and_mod_tag_severity(run_fixture):
    events, run = run_fixture("bethesda/excerpt.log")
    assert run["profile"] == "bethesda"
    err = kinds(events, "error")[0]
    assert err["mod"] == "CoolTag" and err["epoch_ms"] == ms(2026, 5, 24, 19, 48, 38)
    assert len(kinds(events, "error")) == 1 and not kinds(events, "warning")


def test_papyrus_never_reports_a_possible_crash_from_its_tail(run_fixture):
    from gamelog.triage import build_triage
    events, run = run_fixture("bethesda/excerpt.log")
    verdict = build_triage(events, [run])["logs"][0]["verdict"]
    assert verdict == "none_detected"


def test_sourcemod_error_log_blame_extension_and_session_lines(run_fixture):
    events, run = run_fixture("source/errors_sm.log")
    assert run["profile"] == "source" and run["sessions"] == 1 and run["shutdown_seen"]
    failed = {e["mod"] for e in kinds(events, "mod_load_failed")}
    assert failed == {"coolext", "cool_plugin"}
    assert kinds(events, "missing_dependency")[0]["mod"] == "other_plugin"
    exc = kinds(events, "exception")[0]
    assert exc["mod"] == "cool_plugin" and "Blaming" in exc["detail"]["mod_reason"]
    assert len(exc["detail"]["trace"]) == 4  # Blaming, Call stack trace and two frames stay with it
    assert [e["message"][:11] for e in kinds(events, "error")] == ["[SM] Error "]
    assert not any(e["message"].startswith("Error log file") for e in kinds(events, "error"))


def test_markdown_names_keep_underscores_inside_words():
    from gamelog.timeline import md_name
    assert md_name("cool_plugin") == "cool_plugin" and md_name("_*bold*_") == "bold"


def test_smapi_previous_crash_notice_skipped_mod_wordings_and_warning_sections(run_fixture):
    events, run = run_fixture("smapi/SMAPI-previous-crash.txt")
    assert run["profile"] == "smapi" and not kinds(events, "crash")
    notices = [e for e in events if e["benign"] and e["kind"] == "error"]
    assert len(notices) == 2 and "previous run" in notices[0]["detail"]["note"]
    deps = {e["mod"]: e["detail"]["dependency"] for e in kinds(events, "missing_dependency")}
    assert deps == {"Pack One": "Content Patcher, Other Lib", "Pack Two": "Lib Mod"}
    assert kinds(events, "version_mismatch")[0]["mod"] == "Old Mod"
    assert kinds(events, "mod_load_failed")[0]["mod"] == "Broken Mod"
    paranoid = [e for e in kinds(events, "warning") if e["benign"]]
    assert [e["mod"] for e in paranoid] == ["Cool Mod"] and "paranoid" in paranoid[0]["detail"]["note"]
    plain = [e for e in kinds(events, "warning") if not e["benign"]]
    assert [e["message"] for e in plain] == ["A real warning"] and plain[0]["mod"] == "Cool Mod"


def test_source_captured_srcds_stdout_is_recognised_and_segfault_is_a_crash(run_fixture):
    events, run = run_fixture("source/srcds_stdout.log")
    assert run["profile"] == "source"
    assert "Segmentation fault" in kinds(events, "crash")[0]["message"]


def test_smapi_header_date_beats_a_late_file_mtime(run_fixture):
    # copied days later: the file's last write is Dec 5, but the header says the log began on Nov 28 (UTC)
    events, run = run_fixture("smapi/SMAPI-header-date.txt", mtime=datetime(2026, 12, 5, 9, 0, 0, tzinfo=timezone.utc))
    assert run["anchor"]["kind"] == "header" and run["anchor"]["line"] == 3
    assert run["start_ms"] == ms(2026, 11, 28, 23, 58, 0) and run["end_ms"] == ms(2026, 11, 29, 0, 2, 10)
    assert kinds(events, "error")[0]["epoch_ms"] == ms(2026, 11, 28, 23, 59, 30)
    assert run["skew_ms"] == 0 and "warning" not in run


def test_smapi_without_a_header_date_still_anchors_on_mtime(run_fixture):
    _, run = run_fixture("smapi/SMAPI-latest.txt")
    assert run["anchor"]["kind"] == "mtime"


def test_explicit_anchor_beats_the_header_date():
    from gamelog import extract
    from gamelog.profiles import get_profile
    path, prof = FIXTURES / "smapi" / "SMAPI-header-date.txt", get_profile("smapi")
    _, run = extract.parse_log(prof, extract.spec_for(prof, path.name), path, path.name, ms(2026, 12, 5, 9, 0, 0), UTC,
                               (6, "2026-12-01T10:00:00Z"))
    assert run["anchor"]["kind"] == "explicit" and run["end_ms"] == ms(2026, 12, 1, 10, 2, 40)


def test_header_anchor_in_another_zone_warns_about_the_zone_not_the_file_time(run_fixture):
    from datetime import timedelta
    from gamelog import extract
    from gamelog.profiles import get_profile
    path, prof = FIXTURES / "smapi" / "SMAPI-header-date.txt", get_profile("smapi")
    zone = timezone(timedelta(hours=-5))  # this PC reads the log's 23:58 as 18:58 local time
    _, run = extract.parse_log(prof, extract.spec_for(prof, path.name), path, path.name, ms(2026, 12, 5, 9, 0, 0), zone)
    assert run["anchor"]["kind"] == "header" and run["skew"] == "+5h00m"
    assert "header" in run["warning"] and "last-write" not in run["warning"]


def test_timeline_names_the_header_anchor(run_fixture):
    from gamelog import timeline
    events, run = run_fixture("smapi/SMAPI-header-date.txt")
    text = timeline.render_markdown(timeline.build_timeline(events, [run], UTC))
    assert "anchored on a date in their header" in text and "(anchor: header)" in text
