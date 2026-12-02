import pytest

from conftest import GOOD_DESC, lint, rules, skill_md


def find(report, rule):
    return [f for f in report.findings if f.rule == rule]


def test_good_skill_has_no_errors_or_warnings(make_skill):
    r = lint(make_skill())
    assert rules(r, "error") == set() and rules(r, "warn") == set()
    assert r.kind == "skill" and r.skills == ["widget-audit"]


def test_missing_frontmatter(make_skill):
    r = lint(make_skill(text="# No frontmatter\nText.\n"))
    assert "FM002" in rules(r, "error")


def test_unparseable_yaml_is_error(make_skill):
    r = lint(make_skill(text=skill_md(desc="Use when: broken colon here for the user")))
    assert "FM003" in rules(r, "error")


@pytest.mark.parametrize("name,rule", [
    ("Widget_Audit", "NM002"), ("widget--audit", "NM002"), ("-widget", "NM002"),
    ("x" * 65, "NM003"), ("anthropic-skills-x", "NM005"),
])
def test_bad_names(make_skill, name, rule):
    r = lint(make_skill(name=name, folder="widget-audit"))
    assert rule in rules(r, "error")


def test_name_must_match_folder(make_skill):
    r = lint(make_skill(name="other-name", folder="widget-audit"))
    assert "NM004" in rules(r, "error")


def test_missing_name_warns_not_errors(make_skill):
    r = lint(make_skill(name=None, folder="widget-audit"))
    assert "NM001" in rules(r, "warn") and "NM001" not in rules(r, "error")


def test_claude_in_name_warns(make_skill):
    r = lint(make_skill(name="my-claude-helper"))
    assert "NM005" in rules(r, "warn")


def test_name_with_angle_brackets(make_skill):
    r = lint(make_skill(name="a<b>", folder="widget-audit"))
    assert "NM006" in rules(r, "error")


def test_missing_description(make_skill):
    r = lint(make_skill(text=skill_md(desc=None)))
    assert "DS001" in rules(r, "error")


def test_short_description_and_no_trigger(make_skill):
    r = lint(make_skill(text=skill_md(desc="Tool for widgets")))
    assert {"DS004", "DS005"} <= rules(r, "warn")


def test_description_without_use_when_flags_ds005(make_skill):
    desc = "Converts invented widget manifests into sprocket reports and verifies every field carefully"
    r = lint(make_skill(text=skill_md(desc=desc)))
    assert "DS005" in rules(r, "warn")


def test_quoted_phrase_counts_as_trigger(make_skill):
    desc = "Converts invented widget manifests into sprocket reports for \"widget audit\" requests and more"
    r = lint(make_skill(text=skill_md(desc=desc)))
    assert "DS005" not in rules(r)


def test_vague_description(make_skill):
    desc = "Helps with various widget stuff. Use when the user asks about widgets in some general way."
    r = lint(make_skill(text=skill_md(desc=desc)))
    assert "DS006" in rules(r, "warn")


def test_description_restating_name(make_skill):
    r = lint(make_skill(text=skill_md(desc="Widget audit tool")))
    assert "DS006" in rules(r, "warn")


def test_long_description_over_spec_and_over_cap(make_skill):
    filler = " Use when the user wants widgets." + " More words here." * 70
    r = lint(make_skill(text=skill_md(desc=("Widget helper." + filler)[:1100])))
    assert "DS002" in rules(r, "warn") and "DS003" not in rules(r)
    r = lint(make_skill(text=skill_md(desc=("Widget helper." + filler * 2)[:1700])))
    assert "DS003" in rules(r, "warn")


def test_when_to_use_counts_toward_cap(make_skill):
    extra = "when_to_use: " + "z" * 700 + "\n"
    r = lint(make_skill(text=skill_md(desc=GOOD_DESC + " " + "y" * 800, extra=extra)))
    assert "DS003" in rules(r, "warn")


def test_trigger_cue_beyond_cap_warns(make_skill):
    desc = "Widget thing " + "x" * 1600 + " Use when the user asks"
    r = lint(make_skill(text=skill_md(desc=desc)))
    assert any(f.rule == "DS005" and "cuts it off" in f.message for f in r.findings)


def test_angle_brackets_in_description(make_skill):
    r = lint(make_skill(text=skill_md(desc=GOOD_DESC + " Pass <path>.")))
    assert "DS009" in rules(r, "warn")


def test_first_person_description_is_info(make_skill):
    r = lint(make_skill(text=skill_md(desc="I can audit widget manifests. Use when the user asks for an audit.")))
    assert "DS007" in rules(r, "info")


def test_unknown_and_nonportable_fields(make_skill):
    r = lint(make_skill(text=skill_md(extra="descripton: typo\nargument-hint: [x]\n")))
    assert "FM004" in rules(r, "warn") and "FM005" in rules(r, "info")


def test_bad_enum_and_boolean_values(make_skill):
    r = lint(make_skill(text=skill_md(extra="effort: extreme\ncontext: spawn\ndisable-model-invocation: maybe\n")))
    assert len([f for f in r.findings if f.rule == "FM007"]) == 3


def test_contradictory_invocation_flags(make_skill):
    r = lint(make_skill(text=skill_md(extra="disable-model-invocation: true\nuser-invocable: false\n")))
    assert "FM009" in rules(r, "warn")


def test_long_skill_warns_and_mentions_references(make_skill):
    r = lint(make_skill(text=skill_md(body="\n" + "line\n" * 520)))
    f = find(r, "BD001")[0]
    assert f.severity == "warn" and "references/" in f.hint


def test_max_lines_option(make_skill):
    r = lint(make_skill(text=skill_md(body="\n" + "line\n" * 60)), max_lines=40, near_lines=30)
    assert "BD001" in rules(r, "warn")


def test_near_limit_is_info(make_skill):
    r = lint(make_skill(text=skill_md(body="\n" + "line\n" * 420)))
    assert find(r, "BD001")[0].severity == "info"


def test_empty_body(make_skill):
    r = lint(make_skill(text=skill_md(body="\n")))
    assert "BD002" in rules(r, "warn")


def test_budget_block_present(make_skill):
    r = lint(make_skill())
    assert r.budget["approximate"] and r.budget["total_chars"] > 0
    assert "BG001" in rules(r, "info")


def test_budget_overflow_warns(make_skill):
    r = lint(make_skill(), budget=50)
    assert "BG003" in rules(r, "warn")
