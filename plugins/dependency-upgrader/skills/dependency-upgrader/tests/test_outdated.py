import json
from pathlib import Path

import pytest

import du_declared as dec
import du_detect as detect
import du_outdated as o
from conftest import NPM_OUTDATED, bad, fake_npm, ok, write

FIX = Path(__file__).parent / "fixtures"


def text(name):
    return (FIX / name).read_text(encoding="utf-8")


def test_npm_parse_uses_declared_and_alt(npm_project):
    decl = dec.npm_declared(npm_project)
    recs = {r["name"]: r for r in o.parse_npm_outdated(json.dumps(NPM_OUTDATED), decl)}
    assert "stranger-pkg" not in recs                       # not declared by the project
    assert recs["acme-ui"]["alt"] == "1.2.5" and recs["acme-ui"]["latest"] == "2.0.1"
    assert recs["react"]["alt"] is None                     # wanted == current
    assert recs["tinytest"]["dev"] is True and recs["tinytest"]["alt"] is None  # wanted == latest


def test_npm_parse_without_installed_modules_falls_back_to_spec():
    decl = {"a": {"spec": "^1.2.3", "dev": False, "file": "package.json"}}
    (r,) = o.parse_npm_outdated(json.dumps({"a": {"wanted": "1.2.9", "latest": "2.0.0"}}), decl)
    assert r["current"] == "1.2.3"


def test_npm_parse_list_value_and_garbage():
    decl = {"a": {"spec": "1.0.0", "dev": False, "file": "package.json"}}
    (r,) = o.parse_npm_outdated(json.dumps({"a": [{"current": "1.0.0", "latest": "1.1.0", "wanted": "1.0.0"}]}), decl)
    assert r["latest"] == "1.1.0"
    assert o.parse_npm_outdated("not json", decl) is None
    assert o.parse_npm_outdated("", decl) == []
    assert o.parse_npm_outdated("[]", decl) is None


def test_yarn_classic_table():
    body = [["left-pad", "1.0.0", "1.0.1", "2.0.0", "dependencies", "https://example.invalid"],
            ["other", "1.0.0", "1.0.0", "1.1.0", "devDependencies", ""]]
    stream = json.dumps({"type": "info", "data": "Color legend"}) + "\n" + json.dumps(
        {"type": "table", "data": {"head": ["Package", "Current", "Wanted", "Latest", "Package Type", "URL"], "body": body}})
    decl = {"left-pad": {"spec": "^1.0.0", "dev": False}, "other": {"spec": "1.0.0", "dev": True}}
    recs = o.parse_yarn_classic_outdated(stream, decl)
    assert [(r["name"], r["alt"], r["dev"]) for r in recs] == [("left-pad", "1.0.1", False), ("other", None, True)]
    assert o.parse_yarn_classic_outdated('{"type":"info"}', decl) is None


def test_pip_parse_filters_to_declared_and_normalises_names():
    decl = {"requests": {"spec": "==2.28.0", "dev": False, "name": "requests"},
            "flask-cors": {"spec": ">=3", "dev": False, "name": "Flask-Cors"},
            "pytest": {"spec": "", "dev": True, "name": "pytest"}}
    recs = {r["name"]: r for r in o.parse_pip_outdated(text("pip_outdated.json"), decl)}
    assert set(recs) == {"requests", "Flask-Cors", "pytest"}      # setuptools is not declared
    assert recs["pytest"]["dev"] is True and recs["requests"]["latest"] == "2.32.3"
    assert o.parse_pip_outdated("oops", decl) is None


def test_cargo_parse_multiple_objects_and_markers():
    recs = {r["name"]: r for r in o.parse_cargo_outdated(text("cargo_outdated.json"))}
    assert set(recs) == {"serde", "serde_derive", "rand", "proptest"}   # 'Removed' dropped, serde de-duplicated
    assert recs["serde"]["alt"] == "1.0.200" and recs["rand"]["alt"] is None
    assert recs["proptest"]["dev"] is True and recs["proptest"]["alt"] is None
    assert o.parse_cargo_outdated("garbage") is None


def test_go_parse_stream_skips_main_indirect_replaced_current():
    recs = {r["name"]: r for r in o.parse_go_list(text("go_list.json"))}
    assert set(recs) == {"github.com/acme/router", "golang.org/x/text"}
    assert recs["golang.org/x/text"]["extra"]["deprecated"] == "use something else"
    assert "github.com/acme/indirect-lib" in {r["name"] for r in o.parse_go_list(text("go_list.json"), True)}


def test_dotnet_json_dedupes_across_frameworks(tmp_path):
    raw = text("dotnet_outdated.json").replace("/work/shop", tmp_path.resolve().as_posix())
    recs = o.parse_dotnet_json(raw, tmp_path)
    names = [(r["name"], r["current"], r["latest"], r["project"]) for r in recs]
    assert ("Newtonsoft.Json", "12.0.1", "13.0.3", "src/Shop.Api/Shop.Api.csproj") in names
    assert len(recs) == 3
    assert o.parse_dotnet_json("nope") is None and o.parse_dotnet_json("{}") is None


def test_dotnet_text_fallback():
    recs = o.parse_dotnet_text(text("dotnet_outdated.txt"))
    assert [(r["name"], r["current"], r["latest"]) for r in recs] == [
        ("Newtonsoft.Json", "12.0.1", "13.0.3"), ("Serilog", "2.0.0", "4.0.1")]


def test_fetch_npm_runs_outdated_and_handles_exit_1(npm_project, fake):
    fake_npm(fake)
    (info,) = detect.detect(npm_project)
    w = []
    recs = o.fetch(npm_project, info, w)
    assert len(recs) == 7 and w == []
    assert fake.ran("npm", "outdated", "--json")


def test_fetch_reports_missing_tools(npm_project, fake):
    fake.present.discard("npm")
    (info,) = detect.detect(npm_project)
    w = []
    assert o.fetch(npm_project, info, w) == []
    assert "not installed" in w[0]


def test_fetch_cargo_missing_subcommand(tmp_path, fake):
    write(tmp_path / "Cargo.toml", '[package]\nname = "a"\n')
    fake.on(["cargo", "outdated"], result=bad("error: no such command: `outdated`", 101))
    (info,) = detect.detect(tmp_path)
    w = []
    assert o.fetch(tmp_path, info, w) == []
    assert "cargo-outdated is not installed" in w[0]


def test_fetch_cargo_workspace_flag(tmp_path, fake):
    write(tmp_path / "Cargo.toml", '[workspace]\nmembers = ["a"]\n')
    fake.on(["cargo", "outdated"], result=ok(text("cargo_outdated.json")))
    (info,) = detect.detect(tmp_path)
    assert len(o.fetch(tmp_path, info, [])) == 4
    assert "--workspace" in fake.ran("cargo", "outdated")[0]


def test_fetch_go_and_dotnet_and_pip(tmp_path, fake):
    write(tmp_path / "go.mod", "module example.invalid/x\n")
    fake.on(["go", "list"], result=ok(text("go_list.json")))
    (info,) = detect.detect(tmp_path)
    assert len(o.fetch(tmp_path, info, [])) == 2
    d = tmp_path / "dn"
    write(d / "App.csproj", "<Project/>")
    fake.on(["dotnet", "list"], result=ok(text("dotnet_outdated.json")))
    (info,) = detect.detect(d)
    assert o.fetch(d, info, [])
    p = tmp_path / "py"
    write(p / "requirements.txt", "requests==2.28.0\n")
    fake.on(["python", "-m", "pip", "list"], result=ok(text("pip_outdated.json")))
    (info,) = detect.detect(p)
    assert [r["name"] for r in o.fetch(p, info, [])] == ["requests"]


def test_fetch_pip_failure_warns(tmp_path, fake):
    write(tmp_path / "requirements.txt", "requests==2.28.0\n")
    fake.on(["python", "-m", "pip"], result=bad("No module named pip"))
    (info,) = detect.detect(tmp_path)
    w = []
    assert o.fetch(tmp_path, info, w) == [] and "failed" in w[0]


def test_fetch_yarn_falls_back_to_npm(tmp_path, fake):
    write(tmp_path / "package.json", {"dependencies": {"acme-ui": "^1.2.0"}})
    write(tmp_path / "yarn.lock", "")
    fake.on(["yarn", "outdated"], result=bad("Usage Error: Couldn't find a script named outdated"))
    fake.on(["npm", "outdated"], handler=lambda c, cwd: ok(json.dumps(NPM_OUTDATED)))
    (info,) = detect.detect(tmp_path)
    w = []
    assert [r["name"] for r in o.fetch(tmp_path, info, w)] == ["acme-ui"]
    assert "falling back" in w[0]


def test_declared_pip_follows_includes_and_marks_dev(tmp_path):
    write(tmp_path / "requirements.txt", "-r base.txt\nrequests==2.28.0  # pinned\n")
    write(tmp_path / "base.txt", "Flask_Cors>=3\n-e .\ngit+https://example.invalid/x.git\n")
    write(tmp_path / "requirements-dev.txt", "pytest\n")
    write(tmp_path / "pyproject.toml", '[project]\nname="x"\nversion="1"\ndependencies=["click>=8"]\n'
          '[project.optional-dependencies]\ndocs=["sphinx==7.0"]\n[tool.poetry.dependencies]\npython="^3"\nrich="^13"\n')
    d = dec.pip_declared(tmp_path, ["requirements.txt", "requirements-dev.txt", "pyproject.toml"])
    assert set(d) == {"requests", "flask-cors", "pytest", "click", "sphinx", "rich"}
    assert d["pytest"]["dev"] and d["sphinx"]["dev"] and not d["requests"]["dev"] and not d["rich"]["dev"]
    assert d["flask-cors"]["file"] == "base.txt"
