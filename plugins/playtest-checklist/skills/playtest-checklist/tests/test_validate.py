import pytest

import pt_parse

ASSETS = ("PLAYTEST-mod.md", "PLAYTEST-game.md", "PLAYTEST-app.md")


def messages(issues, level="ERROR"):
    return [i.message for i in issues if i.level == level]


def test_fixture_playtest_has_no_errors_or_warnings(lantern_text, fixtures):
    src = "\n".join(p.read_text(encoding="utf-8")
                    for p in (fixtures / "lantern_mod" / "src").glob("*.cs"))
    _, issues = pt_parse.validate(lantern_text, src)
    assert issues == []


@pytest.mark.parametrize("name", ASSETS)
def test_templates_have_no_errors(skill_dir, name):
    text = (skill_dir / "assets" / name).read_text(encoding="utf-8")
    doc, issues = pt_parse.validate(text)
    assert messages(issues) == []
    assert len(doc.tests) >= 5
    assert any("placeholder" in m for m in messages(issues, "WARN"))


def test_pass_without_evidence_is_an_error(lantern_text):
    bad = lantern_text.replace(
        'PASS (run 1): BepInEx log showed "LanternMod 1.2.0 loaded, 2 patches applied"', "PASS (run 1): works")
    _, issues = pt_parse.validate(bad)
    assert any("no evidence" in m for m in messages(issues))


def test_pass_with_evidence_on_separate_line_is_accepted(lantern_text):
    text = lantern_text.replace(
        '- [x] **Result:** PASS (run 1): toast read "Lantern placed. Oil lasts 10 minutes." and the lantern was visible',
        "- [x] **Result:** PASS (run 1)\n- **Evidence (run 1):** toast text matched and lantern visible")
    _, issues = pt_parse.validate(text)
    assert messages(issues) == []


def test_pass_needs_ticked_box_and_tick_needs_pass(lantern_text):
    unticked = lantern_text.replace("- [x] **Result:** PASS (run 1): BepInEx", "- [ ] **Result:** PASS (run 1): BepInEx")
    assert any("ticked" in m for m in messages(pt_parse.validate(unticked)[1]))
    ticked_fail = lantern_text.replace("- [ ] **Result:** FAIL", "- [x] **Result:** FAIL")
    assert any("Box is ticked" in m for m in messages(pt_parse.validate(ticked_fail)[1]))


def test_fail_must_link_existing_bug(lantern_text):
    no_link = lantern_text.replace(" -> BUG-1", "")
    assert any("must link a bug" in m for m in messages(pt_parse.validate(no_link)[1]))
    wrong = lantern_text.replace("-> BUG-1", "-> BUG-9")
    assert any("BUG-9 is not in the Bugs" in m for m in messages(pt_parse.validate(wrong)[1]))


def test_blocked_needs_reason_and_run(lantern_text):
    text = lantern_text.replace("BLOCKED (run 1): needs LM-02 lantern to be refilled first", "BLOCKED")
    found = messages(pt_parse.validate(text)[1])
    assert any("needs a reason" in m for m in found) and any("run number" in m for m in found)


def test_duplicate_ids_are_reported(lantern_text):
    text = lantern_text.replace("### LM-06", "### LM-05")
    assert any("Duplicate ID" in m for m in messages(pt_parse.validate(text)[1]))


def test_missing_fields_and_result_line(lantern_text):
    text = lantern_text.replace("- **Expect:** The light is steady.\n", "")
    assert any("Missing 'Expect'" in m for m in messages(pt_parse.validate(text)[1]))
    text = lantern_text.replace("- [ ] **Result:** not run\n- **Setup:** Set", "- **Setup:** Set")
    assert any("Result" in m for m in messages(pt_parse.validate(text)[1]))


def test_status_line_mismatch(lantern_text):
    text = lantern_text.replace("2 passed", "5 passed")
    assert any("says 5 passed" in m for m in messages(pt_parse.validate(text)[1]))


def test_invented_log_line_is_caught_only_with_source(lantern_text):
    text = lantern_text.replace("`LanternMod 1.2.0 loaded, 2 patches applied`", "`LanternMod started OK`")
    assert messages(pt_parse.validate(text)[1]) == []
    errors = messages(pt_parse.validate(text, "Logger.LogInfo(\"something else\")")[1])
    assert any("never invent log lines" in m for m in errors)


def test_log_placeholder_pieces_match_around_variables(lantern_text):
    text = lantern_text.replace("`LanternMod 1.2.0 loaded, 2 patches applied`",
                                "`LanternMod {version} loaded, {n} patches applied`")
    src = ("LanternMod 1.2.0 loaded, 2 patches applied Spawned lantern at player position "
           "Refill skipped: no lanterns in range")
    assert messages(pt_parse.validate(text, src)[1]) == []


def test_log_span_of_only_placeholder_is_an_error(lantern_text):
    text = lantern_text.replace("`Refill skipped: no lanterns in range`", "`{0}`")
    assert any("no fixed text" in m for m in messages(pt_parse.validate(text)[1]))


def test_bug_checks(lantern_text):
    text = lantern_text.replace("**Severity:** Minor", "**Severity:** Huge")
    assert any("Severity" in m for m in messages(pt_parse.validate(text)[1]))
    text = lantern_text.replace("**Test:** LM-03", "**Test:** LM-77")
    assert any("LM-77 does not exist" in m for m in messages(pt_parse.validate(text)[1]))
    text = lantern_text.replace("- **Evidence:** nothing in the log.\n", "")
    assert any("Missing 'Evidence'" in m for m in messages(pt_parse.validate(text)[1]))


def test_quick_pass_unknown_id(lantern_text):
    text = lantern_text.replace("LM-01, LM-02, LM-03", "LM-01, LM-42")
    assert any("unknown test LM-42" in m for m in messages(pt_parse.validate(text)[1]))


def test_missing_load_persistence_removal_checks_warn():
    text = ("# t\n\n## 1. Main\n\n### AB-01 · Does a thing\n- [ ] **Result:** not run\n"
            "- **Setup:** x\n- **Do:**\n  1. y\n- **Expect:** z\n- **Confirm:** screen\n")
    _, issues = pt_parse.validate(text)
    warns = " ".join(messages(issues, "WARN"))
    assert "load check" in warns and "persistence check" in warns and "removal check" in warns


def test_no_tests_is_an_error():
    assert any("No tests found" in m for m in messages(pt_parse.validate("# empty\n")[1]))


def test_comments_and_code_fences_are_ignored():
    text = "<!--\n### AB-01 · hidden\n-->\n```\n### AB-02 · fenced\n```\n"
    assert pt_parse.parse(text).tests == []


def test_retired_tests_skip_field_checks():
    text = "## 1. Loads\n\n### AB-01 · Old thing\n- [ ] **Result:** RETIRED\n"
    _, issues = pt_parse.validate(text)
    assert not any("Missing" in m for m in messages(issues))


# ---- validate: game lines, joined log text, quick pass, placeholders ----

def _doc(log_line, quick="XX-01"):
    return f"""# Playtest: Demo v1

**Status:** 0 passed · 0 failed · 0 blocked · 1 not run (of 1)

**Quick pass (about 5 min):** {quick}. More prose that names XX-09 and XX-01 again.

## Before you start

- [ ] Back up.

## 1. Load and save and remove

### XX-01 · Mod loads, save persists, removal is clean
- [ ] **Result:** not run
- **Setup:** Fresh launch.
- **Do:**
  1. Start it.
- **Expect:** Toast reads "Gold: {{amount}}" on screen.
- **Confirm:** Screen.
{log_line}

## Run history

| Run | Date | Version | Tested | Result |
|---|---|---|---|---|
"""


def test_game_tagged_span_skips_source_check_but_untagged_fails():
    src = "Log(\"hello world from source\");"
    bad = pt_parse.validate(_doc("- **Log:** expect `Loader says Init done`"), src)[1]
    assert any(i.level == "ERROR" and "(game)" in i.message for i in bad)
    ok = pt_parse.validate(_doc("- **Log:** expect `Loader says Init done` (game)"), src)[1]
    assert not [i for i in ok if i.level == "ERROR"]


def test_game_tagged_span_is_checked_against_a_log_when_given():
    issues = pt_parse.validate(_doc("- **Log:** expect `Loader says Init done` (loader)"), "x y z",
                               "Loader says Init done\n")[1]
    assert not issues_of(issues, "game/loader")
    issues = pt_parse.validate(_doc("- **Log:** expect `Loader says Init done` (loader)"), "x y z",
                               "something else\n")[1]
    assert issues_of(issues, "game/loader")


def issues_of(issues, needle):
    return [i for i in issues if needle.lower() in i.message.lower()]


def test_text_joined_in_source_only_warns():
    src = 'Debug.LogError("[Demo] " + what + " failed: " + e);'
    issues = pt_parse.validate(_doc("- **Log:** bad: `[Demo] tick failed:`"), src)[1]
    assert not [i for i in issues if i.level == "ERROR"]
    assert issues_of(issues, "assembled from pieces")


def test_invented_text_is_still_an_error_with_joined_source():
    src = 'Debug.LogError("[Demo] " + what + " failed: " + e);'
    issues = pt_parse.validate(_doc("- **Log:** bad: `Totally different invented sentence here`"), src)[1]
    assert [i for i in issues if i.level == "ERROR"]


def test_quick_pass_takes_only_the_leading_list():
    doc = pt_parse.parse(_doc("- **Log:** none on success"))
    assert doc.quick_pass == ["XX-01"]


def test_runtime_placeholder_inside_quotes_is_not_a_template_hole():
    issues = pt_parse.validate(_doc("- **Log:** none on success"))[1]
    assert not issues_of(issues, "placeholder")
