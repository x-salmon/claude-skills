import json

import du_detect as d
from conftest import write


def test_npm_defaults(npm_project):
    (info,) = d.detect(npm_project)
    assert info["ecosystem"] == "npm" and info["manager"] == "npm"
    assert info["test"] == ["npm", "test"] and info["build"] == ["npm", "run", "build"]
    assert "package-lock.json" in info["files"]


def test_pnpm_and_yarn_detected_by_lockfile(tmp_path):
    for lock, mgr, build in (("pnpm-lock.yaml", "pnpm", ["pnpm", "run", "build"]), ("yarn.lock", "yarn", ["yarn", "build"])):
        r = tmp_path / mgr
        write(r / "package.json", {"scripts": {"test": "x", "build": "y"}})
        write(r / lock, "")
        (info,) = d.detect(r)
        assert info["manager"] == mgr and info["build"] == build and info["test"] == [mgr, "test"]


def test_package_manager_field_wins_without_lockfile(tmp_path):
    write(tmp_path / "package.json", {"packageManager": "pnpm@9.1.0", "scripts": {"test": "x"}})
    (info,) = d.detect(tmp_path)
    assert info["manager"] == "pnpm"
    assert any("lockfile" in n for n in info["notes"])


def test_npm_placeholder_test_script_ignored(tmp_path):
    write(tmp_path / "package.json", {"scripts": {"test": 'echo "Error: no test specified" && exit 1'}})
    (info,) = d.detect(tmp_path)
    assert info["test"] is None and info["build"] is None
    assert any("test" in n for n in info["notes"])


def test_pip_requirements_with_pytest(tmp_path, fake):
    write(tmp_path / "requirements.txt", "requests==2.31.0\n")
    write(tmp_path / "tests" / "test_a.py", "def test_a(): pass\n")
    (info,) = d.detect(tmp_path)
    assert info["ecosystem"] == "pip" and info["manager"] == "pip"
    assert info["test"][1:] == ["-m", "pytest", "-q"]


def test_pip_uses_project_venv_python(tmp_path, fake):
    write(tmp_path / "requirements.txt", "requests==2.31.0\n")
    write(tmp_path / ".venv" / "bin" / "python", "")
    write(tmp_path / ".venv" / "Scripts" / "python.exe", "")
    write(tmp_path / "tests" / "test_a.py", "")
    (info,) = d.detect(tmp_path)
    assert ".venv/" in info["test"][0]


def test_poetry_and_uv(tmp_path):
    p = tmp_path / "poe"
    write(p / "pyproject.toml", '[tool.poetry]\nname="x"\n[tool.poetry.dependencies]\npython="^3.11"\nrequests="^2.0"\n')
    write(p / "tests" / "t.py", "")
    (info,) = d.detect(p)
    assert info["manager"] == "poetry" and info["test"][:2] == ["poetry", "run"]
    u = tmp_path / "uvp"
    write(u / "pyproject.toml", '[project]\nname="x"\nversion="0"\ndependencies=["requests>=2"]\n')
    write(u / "uv.lock", "")
    write(u / "tests" / "t.py", "")
    (info,) = d.detect(u)
    assert info["manager"] == "uv" and info["test"][:2] == ["uv", "run"]
    assert "uv.lock" in info["files"]


def test_pyproject_without_dependencies_is_not_pip(tmp_path):
    write(tmp_path / "pyproject.toml", '[project]\nname="x"\nversion="0"\n')
    assert d.detect(tmp_path) == []


def test_cargo_go_dotnet(tmp_path):
    write(tmp_path / "cargo" / "Cargo.toml", '[package]\nname="a"\n')
    write(tmp_path / "go" / "go.mod", "module example.invalid/a\n")
    write(tmp_path / "go" / "go.sum", "")
    write(tmp_path / "dn" / "App" / "App.csproj", "<Project/>")
    write(tmp_path / "dn" / "Directory.Packages.props", "<Project/>")
    c = d.detect(tmp_path / "cargo")[0]
    assert c["test"] == ["cargo", "test"] and c["files"] == ["Cargo.toml"]
    g = d.detect(tmp_path / "go")[0]
    assert g["test"] == ["go", "test", "./..."] and "go.sum" in g["files"]
    n = d.detect(tmp_path / "dn")[0]
    assert n["ecosystem"] == "dotnet" and n["projects"] == ["App/App.csproj"]


def test_multiple_ecosystems_and_empty(tmp_path):
    write(tmp_path / "package.json", {})
    write(tmp_path / "go.mod", "module example.invalid/x\n")
    assert [i["ecosystem"] for i in d.detect(tmp_path)] == ["npm", "go"]
    empty = tmp_path / "empty"
    empty.mkdir()
    assert d.detect(empty) == []


def test_broken_package_json_is_not_a_project(tmp_path):
    write(tmp_path / "package.json", "{not json")
    assert d.detect(tmp_path) == []


def test_missing_folder_raises(tmp_path):
    import pytest, du_common
    with pytest.raises(du_common.DuError):
        d.detect(tmp_path / "nope")


def test_is_managed():
    assert d.is_managed("npm", "packages/a/package.json")
    assert d.is_managed("npm", "yarn.lock") and not d.is_managed("npm", "src/index.js")
    assert d.is_managed("pip", "requirements-dev.txt") and d.is_managed("pip", "requirements/base.txt")
    assert not d.is_managed("pip", "notes.txt")
    assert d.is_managed("dotnet", "src/App/App.csproj") and d.is_managed("go", "go.sum")
    assert not d.is_managed("cargo", "go.mod")


def test_detect_json_is_serialisable(npm_project):
    json.dumps(d.detect(npm_project))
