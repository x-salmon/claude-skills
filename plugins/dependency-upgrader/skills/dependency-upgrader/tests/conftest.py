"""Fixtures: invented projects and a fake command runner.

Nothing here needs network access or any package manager. ``fake`` replaces
du_common.run_command / which: git commands run for real (in temp repos), every
other command is answered by a handler the test registers.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))

import du_common as common  # noqa: E402

_REAL_RUN = common.run_command
_REAL_WHICH = common.which


class FakeRunner:
    def __init__(self):
        self.rules = []
        self.calls = []
        self.present = {"python", "npm", "pnpm", "yarn", "cargo", "go", "dotnet", "uv", "poetry", "pip-audit"}

    def on(self, prefix, result=None, handler=None):
        """Answer commands starting with ``prefix``. ``result`` is a Result; ``handler(cmd, cwd)`` may
        mutate files and return a Result."""
        self.rules.append((list(prefix), result, handler))

    def which(self, name):
        if name == "git":
            return _REAL_WHICH("git")
        return name if name in self.present else None

    def run(self, cmd, cwd, timeout=900):
        if cmd[0] == "git":
            return _REAL_RUN(cmd, cwd, timeout)
        self.calls.append(list(cmd))
        for prefix, result, handler in reversed(self.rules):
            if list(cmd[:len(prefix)]) == prefix:
                return handler(list(cmd), Path(cwd)) if handler else result
        return common.Result(127, err=f"no fake for {cmd}", missing=True)

    def ran(self, *prefix):
        return [c for c in self.calls if c[:len(prefix)] == list(prefix)]


def ok(out=""):
    return common.Result(0, out=out)


def bad(out="boom", rc=1):
    return common.Result(rc, out=out)


@pytest.fixture
def fake(monkeypatch):
    f = FakeRunner()
    monkeypatch.setattr(common, "run_command", f.run)
    monkeypatch.setattr(common, "which", f.which)
    return f


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content if isinstance(content, str) else json.dumps(content, indent=2),
                    encoding="utf-8", newline="")
    return path


def git_init(root):
    def g(*a):
        r = subprocess.run(["git", "-c", "core.fsmonitor=false", *a], cwd=root,
                           capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
    g("init", "-q")
    g("checkout", "-q", "-b", "main")
    g("config", "user.name", "ci")
    g("config", "user.email", "ci@example.invalid")
    g("config", "commit.gpgsign", "false")
    g("config", "core.autocrlf", "false")
    g("add", "-A")
    g("commit", "-q", "-m", "initial")
    return root


def git_out(root, *a):
    return subprocess.run(["git", "-c", "core.fsmonitor=false", *a], cwd=root, check=True,
                          capture_output=True, text=True).stdout


NPM_PKG = {
    "name": "sample-shop", "version": "1.0.0",
    "scripts": {"test": "node test.js", "build": "node build.js"},
    "dependencies": {"acme-ui": "^1.2.0", "react": "^18.2.0", "react-dom": "^18.2.0", "widget-kit": "^0.3.1",
                     "mini-log": "2.0.0"},
    "devDependencies": {"tinytest": "^3.0.0", "@types/react": "^18.2.0"},
}

NPM_OUTDATED = {
    "acme-ui": {"current": "1.2.0", "wanted": "1.2.5", "latest": "2.0.1", "dependent": "sample-shop"},
    "react": {"current": "18.2.0", "wanted": "18.2.0", "latest": "19.0.0", "dependent": "sample-shop"},
    "react-dom": {"current": "18.2.0", "wanted": "18.2.0", "latest": "19.0.0", "dependent": "sample-shop"},
    "@types/react": {"current": "18.2.0", "wanted": "18.2.0", "latest": "19.0.1", "dependent": "sample-shop"},
    "widget-kit": {"current": "0.3.1", "wanted": "0.3.1", "latest": "0.4.0", "dependent": "sample-shop"},
    "mini-log": {"current": "2.0.0", "wanted": "2.0.0", "latest": "2.0.3", "dependent": "sample-shop"},
    "tinytest": {"current": "3.0.0", "wanted": "3.1.0", "latest": "3.1.0", "dependent": "sample-shop"},
    "stranger-pkg": {"current": "1.0.0", "wanted": "1.0.0", "latest": "1.1.0", "dependent": "other"},
}


@pytest.fixture
def npm_project(tmp_path):
    r = tmp_path / "sample-shop"
    write(r / "package.json", NPM_PKG)
    write(r / "package-lock.json", {"lockfileVersion": 3, "packages": {}})
    write(r / ".gitignore", "node_modules/\n")
    write(r / "src" / "index.js", "console.log('hi')\n")
    return git_init(r)


def fake_npm(fake, test=None, build=None):
    """Teach the fake an npm: outdated, install (edits package.json + lockfile), test, build."""
    fake.on(["npm", "outdated"], handler=lambda c, cwd: common.Result(1, out=json.dumps(NPM_OUTDATED)))

    def install(cmd, cwd):
        pkg = json.loads((cwd / "package.json").read_text(encoding="utf-8"))
        lock = json.loads((cwd / "package-lock.json").read_text(encoding="utf-8"))
        for a in cmd[2:]:
            if a.startswith("-"):
                continue
            name, ver = a.rsplit("@", 1)
            for sec in ("dependencies", "devDependencies"):
                if name in pkg.get(sec, {}):
                    pkg[sec][name] = ver if "--save-exact" in cmd else "^" + ver
            lock["packages"][name] = ver
        (cwd / "package.json").write_text(json.dumps(pkg, indent=2), encoding="utf-8")
        (cwd / "package-lock.json").write_text(json.dumps(lock, indent=2), encoding="utf-8")
        return ok()

    fake.on(["npm", "install"], handler=install)
    fake.on(["npm", "test"], handler=test or (lambda c, cwd: ok("tests pass")))
    fake.on(["npm", "run", "build"], handler=build or (lambda c, cwd: ok("built")))
    fake.on(["npm", "ci"], result=ok())
    return install


def pkg_json(root):
    return json.loads((Path(root) / "package.json").read_text(encoding="utf-8"))
