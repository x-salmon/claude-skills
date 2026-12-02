import json
from pathlib import Path

import pytest

import du_common as common
import du_plan as plan_mod
from du_plan import PlanOptions
from conftest import NPM_OUTDATED, fake_npm, ok, write

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture
def planned(npm_project, fake):
    fake_npm(fake)

    def make(**kw):
        return plan_mod.build_plan(npm_project, PlanOptions(**kw))
    return make


def names(plan):
    return [[i["name"] for i in s["items"]] for s in plan["steps"]]


def test_safest_first_ordering(planned):
    p = planned()
    # tinytest 3.0->3.1 (dev minor) ... mini-log patch first, then minors, then majors incl. 0.x minor
    assert names(p)[0] == ["mini-log"]
    assert names(p)[1] == ["tinytest"]
    ranks = [s["effective"] for s in p["steps"]]
    assert ranks == sorted(ranks, key=["patch", "minor", "major"].index)
    assert [s["id"] for s in p["steps"]] == list(range(1, len(p["steps"]) + 1))


def test_pre_1_0_minor_is_treated_as_major(planned):
    step = next(s for s in planned()["steps"] if s["items"][0]["name"] == "widget-kit")
    assert step["level"] == "minor" and step["effective"] == "major"
    assert step["items"][0]["pre_1_0"] is True


def test_literal_semver_keeps_minor(planned):
    step = next(s for s in planned(literal_semver=True)["steps"] if s["items"][0]["name"] == "widget-kit")
    assert step["effective"] == "minor"


def test_react_group_is_one_step_with_max_level(planned):
    p = planned()
    group = next(s for s in p["steps"] if len(s["items"]) > 1)
    assert [i["name"] for i in group["items"]] == ["@types/react", "react", "react-dom"]
    assert group["level"] == "major" and group["group"]
    assert not group["dev_only"]


def test_max_level_patch_skips_the_rest_with_reasons(planned):
    p = planned(max_level="patch")
    assert names(p) == [["acme-ui"], ["mini-log"]]       # acme-ui falls back to its in-range 1.2.5
    reasons = {i["name"]: i["reason"] for i in p["skipped"]}
    assert "exceeds --max-level patch" in reasons["widget-kit"]
    assert "exceeds --max-level patch" in reasons["react-dom"]


def test_blocked_member_holds_back_whole_group(planned):
    p = planned(max_level="patch", custom_groups=["mini-log,react"])
    assert "mini-log" not in sum(names(p), [])
    reason = next(i["reason"] for i in p["skipped"] if i["name"] == "mini-log")
    assert "lockstep group held back" in reason


def test_max_level_minor_prefers_in_range_alt_target(planned):
    p = planned(max_level="minor")
    acme = next(i for s in p["steps"] for i in s["items"] if i["name"] == "acme-ui")
    assert acme["target"] == "1.2.5" and acme["level"] == "patch"
    assert any("in-range" in n for n in acme["notes"])
    assert "widget-kit" not in sum(names(p), [])  # 0.x minor still counts as major


def test_only_and_exclude_work_on_groups(planned):
    p = planned(only=["react"])
    assert names(p) == [["@types/react", "react", "react-dom"]]
    assert all(i["reason"] == "not selected by --only" for i in p["skipped"])
    p = planned(exclude=["react-dom"])
    assert ["react", "react-dom", "@types/react"] not in names(p)
    assert any("lockstep group" in i["reason"] for i in p["skipped"] if i["name"] == "react")


def test_only_supports_globs_and_commas(planned):
    p = planned(only=plan_mod.split_patterns(["mini-*,tiny*"]))
    assert sorted(sum(names(p), [])) == ["mini-log", "tinytest"]


def test_custom_group_merges(planned):
    p = planned(custom_groups=["mini-log,tinytest"])
    assert ["mini-log", "tinytest"] in names(p)


def test_prerelease_target_skipped_unless_allowed(npm_project, fake):
    out = dict(NPM_OUTDATED)
    out["mini-log"] = {"current": "2.0.0", "wanted": "2.0.0", "latest": "2.1.0-beta.1"}
    fake.on(["npm", "outdated"], handler=lambda c, cwd: common.Result(1, out=json.dumps(out)))
    p = plan_mod.build_plan(npm_project, PlanOptions())
    assert "mini-log" not in sum(names(p), [])
    assert "prerelease" in next(i["reason"] for i in p["skipped"] if i["name"] == "mini-log")
    p = plan_mod.build_plan(npm_project, PlanOptions(include_prerelease=True))
    assert "mini-log" in sum(names(p), [])


def test_audit_moves_vulnerable_first(planned):
    p = planned(audit_file=str(FIX / "npm_audit_v7.json"))
    assert p["audit"] == {"available": True, "security_first": True}
    assert names(p)[0] == ["acme-ui"]           # high severity, even though it is a major bump
    assert p["steps"][0]["security"] == "high"
    assert names(p)[1] == ["mini-log"]          # low severity next
    rest = [s["effective"] for s in p["steps"][2:]]
    assert rest == sorted(rest, key=["patch", "minor", "major"].index)


def test_audit_can_be_ignored(planned):
    p = planned(audit_file=str(FIX / "npm_audit_v7.json"), security_first=False)
    assert names(p)[0] == ["mini-log"]
    assert p["steps"][-1]["security"] or any(s["security"] for s in p["steps"])


def test_run_audit_flag_uses_tool(npm_project, fake):
    fake_npm(fake)
    fake.on(["npm", "audit"], result=common.Result(1, out=(FIX / "npm_audit_v7.json").read_text(encoding="utf-8")))
    p = plan_mod.build_plan(npm_project, PlanOptions(run_audit=True))
    assert names(p)[0] == ["acme-ui"]


def test_plan_is_json_serialisable_and_text_renders(planned):
    p = planned(audit_file=str(FIX / "npm_audit_v7.json"))
    json.dumps(p)
    text = plan_mod.render_text(p)
    assert "SECURITY high" in text and "lockstep group" in text and "treated as major" in text


def test_nothing_outdated(npm_project, fake):
    fake.on(["npm", "outdated"], result=ok("{}"))
    p = plan_mod.build_plan(npm_project)
    assert p["steps"] == [] and "Nothing to upgrade" in plan_mod.render_text(p)


def test_unknown_ecosystem_filter_and_empty_project(npm_project, tmp_path, fake):
    with pytest.raises(common.DuError, match="not detected"):
        plan_mod.build_plan(npm_project, PlanOptions(ecosystems=["cargo"]))
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(common.DuError, match="no supported project"):
        plan_mod.build_plan(empty)


def test_missing_manager_becomes_warning_not_crash(npm_project, fake):
    fake.present.discard("npm")
    p = plan_mod.build_plan(npm_project)
    assert p["steps"] == [] and p["warnings"]


def test_pip_plan_with_stubs_grouped(tmp_path, fake):
    write(tmp_path / "requirements.txt", "requests==2.28.0\ntypes-requests==2.28.0\nFlask-Cors>=3.0.10\n")
    write(tmp_path / "requirements-dev.txt", "pytest==7.4.0\n")
    fake.on(["python", "-m", "pip", "list"], result=ok((FIX / "pip_outdated.json").read_text(encoding="utf-8")))
    p = plan_mod.build_plan(tmp_path, PlanOptions(ecosystems=["pip"]))
    assert ["requests", "types-requests"] in names(p)
    cors = next(i for s in p["steps"] for i in s["items"] if i["name"] == "Flask-Cors")
    assert cors["level"] == "major"
    pytest_item = next(i for s in p["steps"] for i in s["items"] if i["name"] == "pytest")
    assert pytest_item["dev"] is True


def test_dotnet_plan_groups_efcore(tmp_path, fake):
    write(tmp_path / "App.csproj", "<Project/>")
    raw = (FIX / "dotnet_outdated.json").read_text(encoding="utf-8")
    fake.on(["dotnet", "list"], result=ok(raw))
    p = plan_mod.build_plan(tmp_path)
    assert ["Microsoft.EntityFrameworkCore", "Microsoft.EntityFrameworkCore.Design"] in names(p)


def test_go_plan(tmp_path, fake):
    write(tmp_path / "go.mod", "module example.invalid/x\n")
    fake.on(["go", "list"], result=ok((FIX / "go_list.json").read_text(encoding="utf-8")))
    p = plan_mod.build_plan(tmp_path)
    assert names(p)[0] == ["github.com/acme/router"]       # 0.x -> 0.16 on x/text is treated as major, so last
    assert p["steps"][0]["effective"] == "minor"
    assert next(i for s in p["steps"] for i in s["items"] if i["name"] == "golang.org/x/text")["notes"]


def test_cargo_plan_alt_target_when_major_not_allowed(tmp_path, fake):
    write(tmp_path / "Cargo.toml", '[package]\nname = "a"\n')
    fake.on(["cargo", "outdated"], result=ok((FIX / "cargo_outdated.json").read_text(encoding="utf-8")))
    p = plan_mod.build_plan(tmp_path, PlanOptions(max_level="minor"))
    serde = next(i for s in p["steps"] for i in s["items"] if i["name"] == "serde")
    assert serde["target"] == "1.0.210"
    assert ["serde", "serde_derive"] in names(p)
    assert "rand" not in sum(names(p), [])


def test_filter_pattern_splitting():
    assert plan_mod.split_patterns(["a, b", "c"]) == ["a", "b", "c"]
    assert plan_mod.split_patterns(None) == []
