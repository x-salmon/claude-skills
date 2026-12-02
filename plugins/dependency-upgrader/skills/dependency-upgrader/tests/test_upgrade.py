import pytest

import du_common as common
import du_detect as detect
import du_upgrade as up
from conftest import pkg_json, write


def step(eco, *items):
    return {"id": 1, "ecosystem": eco, "items": [dict({"project": None, "dev": False, "current": "1.0.0"}, **i) for i in items]}


def test_npm_commands_split_dev_and_exact(npm_project):
    (info,) = detect.detect(npm_project)
    s = step("npm", {"name": "acme-ui", "target": "2.0.1"}, {"name": "tinytest", "target": "3.1.0", "dev": True},
             {"name": "mini-log", "target": "2.0.3"})
    cmds = up.upgrade_commands(info, s, npm_project)
    assert ["npm", "install", "acme-ui@2.0.1"] in cmds
    assert ["npm", "install", "--save-dev", "tinytest@3.1.0"] in cmds
    assert ["npm", "install", "--save-exact", "mini-log@2.0.3"] in cmds        # mini-log is pinned exactly


def test_pnpm_and_yarn_flags(tmp_path):
    write(tmp_path / "package.json", {"dependencies": {"a": "^1.0.0"}, "devDependencies": {"b": "^1.0.0"}})
    for lock, mgr, dev_flag in (("pnpm-lock.yaml", "pnpm", "--save-dev"), ("yarn.lock", "yarn", "--dev")):
        write(tmp_path / lock, "")
        (info,) = detect.detect(tmp_path)
        cmds = up.upgrade_commands(info, step("npm", {"name": "a", "target": "2.0.0"},
                                              {"name": "b", "target": "2.0.0", "dev": True}), tmp_path)
        verb = "add"
        assert [mgr, verb, "a@2.0.0"] in cmds and [mgr, verb, dev_flag, "b@2.0.0"] in cmds
        (tmp_path / lock).unlink()


def test_other_ecosystem_commands(tmp_path):
    info = {"manager": "x", "files": []}
    s = step("cargo", {"name": "serde", "target": "1.0.210"}, {"name": "proptest", "target": "1.5.0", "dev": True})
    assert up.upgrade_commands(info, s, tmp_path) == [["cargo", "add", "serde@1.0.210"],
                                                       ["cargo", "add", "--dev", "proptest@1.5.0"]]
    s = step("go", {"name": "github.com/acme/router", "target": "v1.9.2"})
    assert up.upgrade_commands(info, s, tmp_path) == [["go", "get", "github.com/acme/router@v1.9.2"], ["go", "mod", "tidy"]]
    s = step("dotnet", {"name": "Newtonsoft.Json", "target": "13.0.3", "project": "src/Api/Api.csproj"},
             {"name": "Serilog", "target": "4.0.1"})
    assert up.upgrade_commands(info, s, tmp_path) == [
        ["dotnet", "add", "src/Api/Api.csproj", "package", "Newtonsoft.Json", "--version", "13.0.3"],
        ["dotnet", "add", "package", "Serilog", "--version", "4.0.1"]]


def test_pip_manager_commands(tmp_path):
    s = step("pip", {"name": "requests", "target": "2.32.3"}, {"name": "pytest", "target": "8.3.2", "dev": True})
    assert up.upgrade_commands({"manager": "pip"}, s, tmp_path, "py") == [["py", "-m", "pip", "install", "requests==2.32.3", "pytest==8.3.2"]]
    assert up.upgrade_commands({"manager": "uv"}, s, tmp_path) == [["uv", "add", "requests>=2.32.3"], ["uv", "add", "--dev", "pytest>=8.3.2"]]
    assert up.upgrade_commands({"manager": "poetry"}, s, tmp_path) == [
        ["poetry", "add", "requests@^2.32.3"], ["poetry", "add", "--group", "dev", "pytest@^8.3.2"]]


@pytest.mark.parametrize("name,version", [("--force", "1.0.0"), ("a b", "1.0.0"), ("ok", "1.0.0; rm -rf /"),
                                           ("ok", "--version"), ("", "1.0.0"), ("a$(x)", "1.0.0")])
def test_unsafe_names_and_versions_rejected(tmp_path, name, version):
    with pytest.raises(common.DuError):
        up.upgrade_commands({"manager": "npm"}, step("cargo", {"name": name, "target": version}), tmp_path)


@pytest.mark.parametrize("rest,new,expected", [
    ("==2.28.0", "2.32.3", "==2.32.3"), (">=3.0.10", "5.0.0", ">=5.0.0"), ("~=1.4", "1.5", "~=1.5"),
    (" == 1.0 ; python_version>'3'", "2.0", " == 2.0 ; python_version>'3'"),
])
def test_rewrite_spec(rest, new, expected):
    assert up.rewrite_spec(rest, new) == (expected, True)


def test_rewrite_spec_unpinned_and_same_version():
    assert up.rewrite_spec("", "1.0") == ("", False)
    assert up.rewrite_spec("==1.0", "1.0") == ("==1.0", False)


@pytest.mark.parametrize("rest", [">=1.0,<2", "<3", "!=1.5", "@ https://x"])
def test_rewrite_spec_refuses_what_it_cannot_do(rest):
    with pytest.raises(common.DuError):
        up.rewrite_spec(rest, "5.0")


def test_edit_requirements_keeps_comments_and_other_lines(tmp_path):
    write(tmp_path / "requirements.txt", "# pins\nrequests[socks]==2.28.0  # http\nFlask_Cors>=3.0.10\nclick==8.0\n")
    info = {"files": ["requirements.txt"]}
    items = [{"name": "requests", "target": "2.32.3"}, {"name": "flask-cors", "target": "5.0.0"}]
    assert up.edit_pip_files(tmp_path, items, info) == ["requirements.txt"]
    text = (tmp_path / "requirements.txt").read_text(encoding="utf-8")
    assert text == "# pins\nrequests[socks]==2.32.3  # http\nFlask_Cors>=5.0.0\nclick==8.0\n"


def test_edit_preserves_crlf(tmp_path):
    (tmp_path / "requirements.txt").write_bytes(b"requests==2.28.0\r\nclick==8.0\r\n")
    up.edit_pip_files(tmp_path, [{"name": "requests", "target": "2.32.3"}], {"files": ["requirements.txt"]})
    assert (tmp_path / "requirements.txt").read_bytes() == b"requests==2.32.3\r\nclick==8.0\r\n"


def test_edit_pyproject_dependency_strings(tmp_path):
    write(tmp_path / "pyproject.toml", '[project]\nname = "x"\nversion = "1"\ndependencies = [\n  "requests>=2.28.0",\n  "click>=8",\n]\n')
    up.edit_pip_files(tmp_path, [{"name": "requests", "target": "2.32.3"}], {"files": ["pyproject.toml"]})
    text = (tmp_path / "pyproject.toml").read_text(encoding="utf-8")
    assert '"requests>=2.32.3"' in text and '"click>=8"' in text and 'name = "x"' in text


def test_edit_refuses_upper_bound_and_unknown(tmp_path):
    write(tmp_path / "requirements.txt", "requests>=2,<3\n")
    with pytest.raises(common.DuError, match="upper bound"):
        up.edit_pip_files(tmp_path, [{"name": "requests", "target": "3.0"}], {"files": ["requirements.txt"]})
    with pytest.raises(common.DuError, match="not declared"):
        up.edit_pip_files(tmp_path, [{"name": "missing", "target": "1.0"}], {"files": ["requirements.txt"]})


def test_restore_commands(npm_project, tmp_path):
    (info,) = detect.detect(npm_project)
    assert up.restore_commands(info, npm_project) == [["npm", "ci"]]
    assert up.restore_commands({"ecosystem": "cargo", "manager": "cargo", "files": []}, tmp_path) == []
    assert up.restore_commands({"ecosystem": "pip", "manager": "pip", "files": ["requirements.txt", "pyproject.toml"]},
                               tmp_path, "py") == [["py", "-m", "pip", "install", "-r", "requirements.txt"]]
