import json

import pytest

import du_notes as n

CHANGELOG = """# Changelog

## [3.0.0] - 2024-06-01
### Changed
- BREAKING: `connect()` now returns a Promise.
- Removed the legacy `init` option.

## [2.1.0] - 2024-03-01
- Added `retry` option.
- Deprecated `timeoutMs`; use `timeout`.

## [2.0.0] - 2023-12-01
- BREAKING: dropped Node 14.

## 1.9.0
- Renamed `foo` to `bar`.
"""


def routes(table):
    """Build a fetch function from {url_substring: text-or-Exception}."""
    def fetch(url, **kw):
        for key, val in table.items():
            if key in url:
                if isinstance(val, Exception):
                    raise val
                return val if isinstance(val, str) else json.dumps(val)
        raise n.NetworkError(f"HTTP 404 for {url}", status=404)
    return fetch


@pytest.mark.parametrize("url", [
    "git+https://github.com/acme/widgets.git", "git://github.com/acme/widgets.git", "git@github.com:acme/widgets.git",
    "https://github.com/acme/widgets", "https://github.com/acme/widgets/tree/main/packages/x", "github:acme/widgets",
    "acme/widgets", "ssh://git@github.com/acme/widgets.git", "https://github.com/acme/widgets#readme",
])
def test_github_repo_forms(url):
    assert n.github_repo(url) == ("acme", "widgets")


@pytest.mark.parametrize("url", ["https://gitlab.com/acme/widgets", "", None, "not a url at all"])
def test_non_github(url):
    assert n.github_repo(url) is None


def test_tag_version_and_range():
    assert n.tag_version("v1.2.3") == "1.2.3" and n.tag_version("widgets@2.0.0-rc.1") == "2.0.0-rc.1"
    assert n.tag_version("release-2024") is None and n.tag_version("pkg/v10.4") == "10.4"
    assert n.in_range("2.1.0", "2.0.0", "3.0.0") and n.in_range("3.0.0", "2.0.0", "3.0.0")
    assert not n.in_range("2.0.0", "2.0.0", "3.0.0") and not n.in_range("3.0.1", "2.0.0", "3.0.0")


def test_pick_tags_prefers_package_named_tags_in_monorepos():
    rel = [{"tag_name": "core@2.1.0"}, {"tag_name": "ui@2.1.0"}, {"tag_name": "core@1.0.0"}, {"tag_name": "ui@2.5.0"}]
    assert [r["tag_name"] for r in n.pick_tags(rel, "@acme/core", "2.0.0", "3.0.0")] == ["core@2.1.0"]
    single = [{"tag_name": "v2.1.0"}, {"tag_name": "v1.0.0"}]
    assert len(n.pick_tags(single, "widgets", "2.0.0", "3.0.0")) == 1


def test_changelog_sections_between_versions():
    secs = n.changelog_sections(CHANGELOG, "2.0.0", "3.0.0")
    assert len(secs) == 2 and secs[0].startswith("## [3.0.0]") and "2.1.0" in secs[1]
    assert "dropped Node 14" not in "".join(secs)
    assert n.changelog_sections(CHANGELOG, "3.0.0", "3.0.0") == []
    assert len(n.changelog_sections(CHANGELOG, "1.0.0", "1.9.0")) == 1


def test_extract_flagged_keywords_only():
    got = [f["line"] for f in n.extract_flagged("\n".join(n.changelog_sections(CHANGELOG, "1.0.0", "3.0.0")), "x")]
    assert any("BREAKING: `connect()`" in g for g in got) and any("Removed the legacy" in g for g in got)
    assert any("Deprecated `timeoutMs`" in g for g in got) and any("Renamed `foo`" in g for g in got)
    assert not any("Added `retry`" in g for g in got)
    assert len(got) == len(set(got))


def test_extract_flagged_dedupes_and_truncates():
    out = n.extract_flagged("- removed x\n- Removed X\n- " + "removed " * 100)
    assert len(out) == 2 and len(out[1]["line"]) <= 300


NPM = {"registry.npmjs.org": {"repository": {"type": "git", "url": "git+https://github.com/acme/widgets.git"}}}
RELEASES = [{"tag_name": "v3.0.0", "html_url": "https://github.com/acme/widgets/releases/tag/v3.0.0",
             "body": "## Breaking\n- Removed `init`\n- Renamed `a` to `b`"},
            {"tag_name": "v2.1.0", "body": "- Added retry\n- Deprecated timeoutMs"},
            {"tag_name": "v1.0.0", "body": "- Removed everything"}]


def test_npm_notes_from_github_releases():
    fetch = routes({**NPM, "api.github.com/repos/acme/widgets/releases": RELEASES})
    res = n.fetch_notes("npm", "widgets", "2.0.0", "3.0.0", fetch=fetch)
    assert res["status"] == "ok" and res["repo"] == "https://github.com/acme/widgets"
    lines = [f["line"] for f in res["flagged"]]
    assert "Removed `init`" in lines and "Deprecated timeoutMs" in lines and not any("everything" in l for l in lines)
    assert [s["tag"] for s in res["sources"]] == ["v3.0.0", "v2.1.0"]
    assert "https://github.com/acme/widgets/releases" in res["links"]
    assert res["links"][0] == "https://www.npmjs.com/package/widgets/v/3.0.0"


def test_scoped_npm_name_is_encoded():
    seen = []

    def fetch(url, **kw):
        seen.append(url)
        raise n.NetworkError("x", offline=True)
    n.fetch_notes("npm", "@acme/widgets", "1.0.0", "2.0.0", fetch=fetch)
    assert seen[0] == "https://registry.npmjs.org/@acme%2Fwidgets/2.0.0"


def test_falls_back_to_changelog_file_when_no_releases():
    fetch = routes({**NPM, "api.github.com": [], "raw.githubusercontent.com/acme/widgets/HEAD/CHANGELOG.md": CHANGELOG})
    res = n.fetch_notes("npm", "widgets", "2.0.0", "3.0.0", fetch=fetch)
    assert res["status"] == "ok" and res["sources"][0]["type"] == "changelog"
    assert any("returns a Promise" in f["line"] for f in res["flagged"])
    assert not any("dropped Node 14" in f["line"] for f in res["flagged"])


def test_pypi_cargo_go_nuget_repo_discovery():
    pypi = {"pypi.org/pypi/widgets/json": {"info": {"project_urls": {"Docs": "https://docs.invalid", "Source": "https://github.com/acme/widgets"}}}}
    assert n.find_repo("pip", "widgets", "1", routes(pypi)) == "https://github.com/acme/widgets"
    crate = {"crates.io/api/v1/crates/widgets": {"crate": {"repository": "https://github.com/acme/widgets"}}}
    assert n.find_repo("cargo", "widgets", "1", routes(crate)) == "https://github.com/acme/widgets"
    assert n.find_repo("go", "github.com/acme/router/v2", "v2", None) == "https://github.com/acme/router"
    assert n.find_repo("go", "golang.org/x/text", "v1", None) == "https://github.com/golang/text"
    assert n.find_repo("go", "example.invalid/x", "v1", None) is None
    nuspec = ('<?xml version="1.0"?><package xmlns="http://schemas.microsoft.com/packaging/2013/05/nuspec.xsd"><metadata>'
              '<repository type="git" url="https://github.com/acme/widgets" /><projectUrl>https://x.invalid</projectUrl></metadata></package>')
    assert n.find_repo("dotnet", "Acme.Widgets", "1.0.0", routes({"acme.widgets/1.0.0/acme.widgets.nuspec": nuspec})) == "https://github.com/acme/widgets"
    assert n.find_repo("dotnet", "Acme.Widgets", "1.0.0", routes({"nuspec": "<broken"})) is None


def test_offline_flag_makes_no_requests_and_uses_local_changelog(tmp_path):
    called = []
    pkg = tmp_path / "node_modules" / "@acme" / "widgets"
    pkg.mkdir(parents=True)
    (pkg / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")
    res = n.fetch_notes("npm", "@acme/widgets", "2.0.0", "3.0.0", root=tmp_path, offline=True,
                        fetch=lambda *a, **k: called.append(a))
    assert called == [] and res["status"] == "partial"
    assert any("Promise" in f["line"] for f in res["flagged"])


def test_offline_without_local_files_is_graceful():
    res = n.fetch_notes("npm", "widgets", "1.0.0", "2.0.0", offline=True)
    assert res["status"] == "offline" and "--offline" in res["message"] and res["links"]


def test_network_down_is_graceful():
    def down(url, **kw):
        raise n.NetworkError("unreachable: getaddrinfo failed", offline=True)
    res = n.fetch_notes("pip", "widgets", "1.0.0", "2.0.0", fetch=down)
    assert res["status"] == "offline" and "optional" in res["message"]
    assert res["links"][0] == "https://pypi.org/project/widgets/2.0.0/"


def test_network_dies_midway_keeps_what_we_have(tmp_path):
    f = tmp_path / "CHANGELOG.md"
    f.write_text(CHANGELOG, encoding="utf-8")
    fetch = routes({**NPM, "api.github.com": n.NetworkError("unreachable", offline=True)})
    res = n.fetch_notes("npm", "widgets", "2.0.0", "3.0.0", changelog_file=str(f), fetch=fetch)
    assert res["status"] == "partial" and any("Promise" in f["line"] for f in res["flagged"])


def test_changelog_file_option(tmp_path):
    f = tmp_path / "CHANGELOG.md"
    f.write_text(CHANGELOG, encoding="utf-8")
    res = n.fetch_notes("npm", "widgets", "2.0.0", "3.0.0", changelog_file=str(f), offline=True)
    assert any("returns a Promise" in x["line"] for x in res["flagged"]) and res["sources"][0]["type"] == "file"
    res = n.fetch_notes("npm", "widgets", "2.0.0", "3.0.0", changelog_file=str(tmp_path / "nope.md"), offline=True)
    assert "cannot read" in res["message"]


def test_non_github_repo_and_missing_package():
    fetch = routes({"registry.npmjs.org": {"repository": "https://gitlab.com/acme/widgets"}})
    res = n.fetch_notes("npm", "widgets", "1.0.0", "2.0.0", fetch=fetch)
    assert res["status"] == "not_found" and "gitlab.com" in res["message"]
    res = n.fetch_notes("npm", "nope", "1.0.0", "2.0.0", fetch=routes({}))
    assert res["status"] == "error" and "404" in res["message"]


def test_bad_json_from_registry_does_not_raise():
    res = n.fetch_notes("npm", "widgets", "1.0.0", "2.0.0", fetch=routes({"registry": "<html>"}))
    assert res["status"] == "error"


def test_http_get_reports_unreachable(monkeypatch):
    import urllib.request

    def boom(*a, **k):
        raise OSError("no route")
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    with pytest.raises(n.NetworkError) as e:
        n.http_get("https://example.invalid/x")
    assert e.value.offline


def test_http_get_adds_token_only_for_github(monkeypatch):
    import urllib.request
    seen = {}

    class R:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n): return b"ok"

    def fake_open(req, timeout=0):
        seen[req.full_url] = dict(req.header_items())
        return R()
    monkeypatch.setattr(urllib.request, "urlopen", fake_open)
    monkeypatch.setenv("GITHUB_TOKEN", "t0ken")
    n.http_get("https://api.github.com/repos/a/b/releases")
    n.http_get("https://registry.npmjs.org/x")
    assert seen["https://api.github.com/repos/a/b/releases"].get("Authorization") == "Bearer t0ken"
    assert "Authorization" not in seen["https://registry.npmjs.org/x"]
