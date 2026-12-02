import json

import pytest

from conftest import lint, rules, write


def messages(report, rule):
    return [f.message for f in report.findings if f.rule == rule]


def test_good_plugin(make_plugin):
    r = lint(make_plugin())
    assert r.kind == "plugin" and not rules(r, "error") and not rules(r, "warn")


def test_missing_manifest_warns(make_plugin):
    assert "PL001" in rules(lint(make_plugin(manifest=False)), "warn")


def test_invalid_json_manifest(make_plugin):
    assert "PL001" in rules(lint(make_plugin(raw_manifest="{ nope")), "error")


@pytest.mark.parametrize("bad", ["has space", "a@b", "a:b", "a/b"])
def test_bad_plugin_names(make_plugin, bad):
    assert "PL002" in rules(lint(make_plugin(manifest={"name": bad})), "error")


def test_reserved_plugin_names(make_plugin):
    assert "PL003" in rules(lint(make_plugin(manifest={"name": "claude-tools"})), "error")
    assert "PL003" in rules(lint(make_plugin(manifest={"name": "mcp-for-claude"})), "warn")


def test_name_differs_from_folder(make_plugin):
    assert "PL005" in rules(lint(make_plugin(manifest={"name": "another-name"})), "warn")


def test_missing_metadata_and_bad_author(make_plugin):
    root = make_plugin(raw_manifest=json.dumps({"name": "widget-plugin", "author": "me"}))
    r = lint(root)
    assert "PL004" in rules(r, "warn") and "PL004" in rules(r, "error")


def test_unknown_key_and_version_formats(make_plugin):
    r = lint(make_plugin(manifest={"colour": "x", "version": "v1"}))
    assert "PL007" in rules(r, "warn") and "PL011" in rules(r, "info")


def test_author_email_is_info(make_plugin):
    r = lint(make_plugin(manifest={"author": {"name": "x", "email": "x@example.com"}}))
    assert "PL012" in rules(r, "info")


def test_component_paths(make_plugin):
    root = make_plugin(manifest={"agents": ["agents/x.md"], "hooks": "./missing.json",
                                 "skills": ["./../out/"]})
    msgs = " ".join(messages(lint(root), "PL006"))
    assert "must start with './'" in msgs and "does not exist" in msgs and "'..'" in msgs


def test_existing_component_path_ok(make_plugin):
    root = make_plugin(manifest={"agents": ["./agents/x.md"]})
    write(root / "agents" / "x.md", "# agent\n")
    assert "PL006" not in rules(lint(root))


def test_layout_warnings(make_plugin):
    root = make_plugin()
    write(root / ".claude-plugin" / "skills.md", "x")
    write(root / "CLAUDE.md", "x")
    r = lint(root)
    assert {"PL009", "PL010"} <= rules(r, "warn")


def test_empty_plugin_warns(make_plugin):
    assert "PL008" in rules(lint(make_plugin(skill=None)), "warn")


def test_good_marketplace(make_market):
    r = lint(make_market())
    assert r.kind == "marketplace" and sorted(r.skills) == ["alpha", "beta"]
    assert not rules(r, "error") and not rules(r, "warn")


def test_marketplace_missing_file(tmp_path):
    (tmp_path / ".claude-plugin").mkdir()
    r = lint(tmp_path, kind="marketplace")
    assert "MK001" in rules(r, "error")


def test_marketplace_header_problems(make_market):
    r = lint(make_market(header={"name": "bad name", "owner": {}, "description": "", "extra": 1}))
    assert {"MK002", "MK006", "MK007"} <= rules(r)


def test_reserved_marketplace_name(make_market):
    assert "MK002" in rules(lint(make_market(header={"name": "claude-plugins-official"})), "error")


def test_entry_source_rules(make_market):
    entries = [
        {"name": "alpha", "source": "plugins/alpha", "description": "d"},
        {"name": "beta", "source": "./../beta", "description": "d"},
        {"name": "gamma", "source": "./plugins/gamma", "description": "d"},
        {"name": "delta", "description": "d"},
    ]
    r = lint(make_market(entries=entries))
    assert len([f for f in r.findings if f.rule == "MK004" and f.severity == "error"]) == 4


def test_object_source_is_info_only(make_market):
    entries = [{"name": "alpha", "source": {"source": "github", "repo": "o/r"}, "description": "d"}]
    r = lint(make_market(entries=entries, plugins=()))
    assert "MK004" in rules(r, "info") and not rules(r, "error")


def test_unknown_source_type(make_market):
    entries = [{"name": "alpha", "source": {"source": "ftp"}, "description": "d"}]
    assert "MK004" in rules(lint(make_market(entries=entries, plugins=())), "error")


def test_duplicate_and_bad_entry_names(make_market):
    entries = [{"name": "alpha", "source": "./plugins/alpha", "description": "d"},
               {"name": "alpha", "source": "./plugins/alpha", "description": "d"},
               {"name": "bad name", "source": "./plugins/beta"}]
    r = lint(make_market(entries=entries))
    assert len([f for f in r.findings if f.rule == "MK003"]) == 2


def test_entry_name_must_match_manifest(make_market):
    entries = [{"name": "alpha-renamed", "source": "./plugins/alpha", "description": "d"}]
    assert "MK005" in rules(lint(make_market(entries=entries, plugins=("alpha",))), "error")


def test_entry_version_mismatch(make_market):
    entries = [{"name": "alpha", "version": "9.9.9", "source": "./plugins/alpha", "description": "d"}]
    assert "MK008" in rules(lint(make_market(entries=entries, plugins=("alpha",))), "warn")


def test_unlisted_plugin(make_market):
    entries = [{"name": "alpha", "source": "./plugins/alpha", "description": "d"}]
    assert "MK009" in rules(lint(make_market(entries=entries)), "warn")


def test_plugin_root_bare_names(make_market):
    entries = [{"name": "alpha", "source": "alpha", "description": "d"}]
    r = lint(make_market(entries=entries, plugins=("alpha",), header={"metadata": {"pluginRoot": "./plugins",
                                                                                   "description": "x"}}))
    assert "MK004" not in rules(r, "error")


def test_entry_missing_description_and_unknown_key(make_market):
    entries = [{"name": "alpha", "source": "./plugins/alpha", "flavour": "x"}]
    r = lint(make_market(entries=entries, plugins=("alpha",)))
    assert {"MK006", "MK007"} <= rules(r, "warn")


def test_empty_marketplace(make_market):
    assert "MK010" in rules(lint(make_market(entries=[], plugins=())), "warn")
