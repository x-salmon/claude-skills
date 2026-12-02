"""Ecosystem detection plus the default test and build commands."""
import fnmatch
import json
import tomllib
from pathlib import Path

import du_common as common

SKIP_DIRS = {"node_modules", ".git", "bin", "obj", "target", ".venv", "venv", "dist", "build", "__pycache__"}
NPM_PLACEHOLDER_TEST = "no test specified"

MANAGED_PATTERNS = {
    "npm": ["package.json", "package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "yarn.lock"],
    "pip": ["requirements*.txt", "pyproject.toml", "uv.lock", "poetry.lock"],
    "cargo": ["Cargo.toml", "Cargo.lock"],
    "go": ["go.mod", "go.sum"],
    "dotnet": ["*.csproj", "*.fsproj", "*.vbproj", "Directory.Packages.props",
               "Directory.Build.props", "packages.lock.json"],
}


def is_managed(ecosystem, path):
    """True when ``path`` (any directory) is a manifest or lockfile for the ecosystem."""
    name = path.replace("\\", "/").rsplit("/", 1)[-1]
    if ecosystem == "pip" and "/requirements/" in "/" + path.replace("\\", "/") and name.endswith(".txt"):
        return True
    return any(fnmatch.fnmatch(name, pat) for pat in MANAGED_PATTERNS.get(ecosystem, []))


def read_toml(path):
    try:
        return tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError):
        return None


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def default_python(root):
    root = Path(root)
    for rel in (".venv/Scripts/python.exe", ".venv/bin/python", "venv/Scripts/python.exe", "venv/bin/python"):
        if (root / rel).is_file():
            return (root / rel).as_posix()
    return "python" if common.which("python") else ("python3" if common.which("python3") else "python")


def find_files(root, pattern, depth=3):
    """Files matching ``pattern`` up to ``depth`` directories deep, skipping build dirs."""
    out = []
    root = Path(root)

    def walk(d, level):
        try:
            entries = sorted(d.iterdir())
        except OSError:
            return
        for e in entries:
            if e.is_dir():
                if e.name not in SKIP_DIRS and not e.name.startswith(".") and level < depth:
                    walk(e, level + 1)
            elif fnmatch.fnmatch(e.name, pattern):
                out.append(e.relative_to(root).as_posix())

    walk(root, 0)
    return out


def _npm(root):
    pkg = read_json(root / "package.json")
    if pkg is None:
        return None
    manager = "npm"
    pm = str(pkg.get("packageManager", "")) if isinstance(pkg, dict) else ""
    if (root / "pnpm-lock.yaml").exists() or pm.startswith("pnpm@"):
        manager = "pnpm"
    elif (root / "yarn.lock").exists() or pm.startswith("yarn@"):
        manager = "yarn"
    elif (root / "package-lock.json").exists() or (root / "npm-shrinkwrap.json").exists():
        manager = "npm"
    scripts = pkg.get("scripts", {}) if isinstance(pkg, dict) else {}
    notes, test, build = [], None, None
    run = {"npm": ["npm", "run"], "pnpm": ["pnpm", "run"], "yarn": ["yarn"]}[manager]
    if isinstance(scripts.get("test"), str) and NPM_PLACEHOLDER_TEST not in scripts["test"]:
        test = [manager, "test"]
    else:
        notes.append("no real 'test' script in package.json")
    if "build" in scripts:
        build = run + ["build"]
    lock = [f for f in ("package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "yarn.lock") if (root / f).exists()]
    if not lock:
        notes.append("no lockfile found; upgrades will not be reproducible")
    if (root / "bun.lockb").exists() or (root / "bun.lock").exists():
        notes.append("bun lockfile found; bun is not supported")
    return {"ecosystem": "npm", "manager": manager, "files": ["package.json"] + lock, "test": test,
            "build": build, "notes": notes}


def _pyproject_has_tests(root):
    if (root / "pytest.ini").exists() or (root / "tox.ini").exists() or (root / "conftest.py").exists():
        return True
    pp = read_toml(root / "pyproject.toml") or {}
    if "pytest" in pp.get("tool", {}):
        return True
    return (root / "tests").is_dir() or (root / "test").is_dir()


def _pip(root):
    reqs = [p for p in find_files(root, "requirements*.txt", 1)]
    if (root / "requirements").is_dir():
        reqs += ["requirements/" + Path(p).name for p in find_files(root / "requirements", "*.txt", 0)]
    pp = read_toml(root / "pyproject.toml")
    has_deps = bool(pp and (pp.get("project", {}).get("dependencies") or pp.get("project", {}).get("optional-dependencies")
                            or pp.get("dependency-groups") or pp.get("tool", {}).get("poetry", {}).get("dependencies")))
    if not reqs and not has_deps:
        return None
    manager = "pip"
    if (root / "poetry.lock").exists() or (pp and "poetry" in pp.get("tool", {})):
        manager = "poetry"
    elif (root / "uv.lock").exists() or (pp and "uv" in pp.get("tool", {})):
        manager = "uv"
    py = default_python(root)
    notes, test = [], None
    if _pyproject_has_tests(root):
        test = {"pip": [py, "-m", "pytest", "-q"], "uv": ["uv", "run", "pytest", "-q"],
                "poetry": ["poetry", "run", "pytest", "-q"]}[manager]
    else:
        notes.append("no pytest configuration or tests/ folder found")
    files = reqs + (["pyproject.toml"] if pp else []) + [f for f in ("uv.lock", "poetry.lock") if (root / f).exists()]
    if manager == "pip" and not reqs:
        notes.append("dependencies only in pyproject.toml with plain pip: edits are text based, review the diff")
    return {"ecosystem": "pip", "manager": manager, "files": files, "test": test, "build": None, "notes": notes}


def _cargo(root):
    if not (root / "Cargo.toml").exists():
        return None
    files = ["Cargo.toml"] + (["Cargo.lock"] if (root / "Cargo.lock").exists() else [])
    return {"ecosystem": "cargo", "manager": "cargo", "files": files, "test": ["cargo", "test"],
            "build": ["cargo", "build"], "notes": []}


def _go(root):
    if not (root / "go.mod").exists():
        return None
    files = ["go.mod"] + (["go.sum"] if (root / "go.sum").exists() else [])
    return {"ecosystem": "go", "manager": "go", "files": files, "test": ["go", "test", "./..."],
            "build": ["go", "build", "./..."], "notes": []}


def _dotnet(root):
    projs = []
    for pat in ("*.csproj", "*.fsproj", "*.vbproj"):
        projs += find_files(root, pat, 3)
    props = [p for p in ("Directory.Packages.props", "Directory.Build.props") if (root / p).exists()]
    slns = find_files(root, "*.sln", 0) + find_files(root, "*.slnx", 0)
    if not projs and not props:
        return None
    notes = []
    if len(slns) > 1 or (not slns and len(projs) > 1 and not any("/" not in p for p in projs)):
        notes.append("several solutions/projects: pass --test-cmd/--build-cmd with an explicit target")
    return {"ecosystem": "dotnet", "manager": "dotnet", "files": projs + props, "projects": projs,
            "test": ["dotnet", "test"], "build": ["dotnet", "build"], "notes": notes}


def detect(root):
    """Return a list of ecosystem dicts found at the project root."""
    root = Path(root)
    if not root.is_dir():
        raise common.DuError(f"not a folder: {root}")
    found = [fn(root) for fn in (_npm, _pip, _cargo, _go, _dotnet)]
    return [f for f in found if f]
