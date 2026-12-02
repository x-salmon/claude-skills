import json
import sys
from pathlib import Path

import pytest

SKILL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SKILL / "scripts"))

GOOD_DESC = ("Convert invented widget manifests into sprocket reports and check them for gaps. "
             "Use when the user asks to \"audit a widget manifest\", wants a sprocket report, "
             "or mentions manifest gaps. Not for gadget files.")
GOOD_BODY = "\n# Widget audit\n\nStep one: read the manifest.\nStep two: write the report.\nStep three: check it.\n"


def write(path, text=""):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def skill_md(name="widget-audit", desc=GOOD_DESC, extra="", body=GOOD_BODY):
    head = "---\n"
    if name is not None:
        head += "name: %s\n" % name
    if desc is not None:
        head += "description: %s\n" % desc
    return head + extra + "---\n" + body


@pytest.fixture
def make_skill(tmp_path):
    """Build an invented skill folder; returns its path."""
    def _make(name="widget-audit", folder=None, text=None, files=None):
        d = tmp_path / (folder or name or "widget-audit")
        write(d / "SKILL.md", text if text is not None else skill_md(name))
        for rel, content in (files or {}).items():
            write(d / rel, content)
        return d
    return _make


@pytest.fixture
def make_plugin(tmp_path):
    def _make(name="widget-plugin", manifest=None, skill="widget-audit", raw_manifest=None):
        root = tmp_path / name
        if raw_manifest is not None:
            write(root / ".claude-plugin" / "plugin.json", raw_manifest)
        elif manifest is not False:
            data = {"name": name, "version": "1.0.0", "description": "Invented plugin.",
                    "author": {"name": "someone"}}
            data.update(manifest or {})
            write(root / ".claude-plugin" / "plugin.json", json.dumps(data))
        if skill:
            write(root / "skills" / skill / "SKILL.md", skill_md(skill))
        return root
    return _make


@pytest.fixture
def make_market(tmp_path):
    def _make(entries=None, header=None, plugins=("alpha", "beta")):
        root = tmp_path / "market"
        for p in plugins:
            pdir = root / "plugins" / p
            write(pdir / ".claude-plugin" / "plugin.json", json.dumps(
                {"name": p, "version": "1.0.0", "description": "x", "author": {"name": "someone"}}))
            write(pdir / "skills" / p / "SKILL.md", skill_md(p))
        data = {"name": "invented-market", "owner": {"name": "someone"}, "description": "Invented.",
                "plugins": entries if entries is not None else [
                    {"name": p, "source": "./plugins/" + p, "description": "d"} for p in plugins]}
        data.update(header or {})
        write(root / ".claude-plugin" / "marketplace.json", json.dumps(data))
        return root
    return _make


def lint(path, kind="auto", **overrides):
    import skill_lint
    opts = {"max_lines": 500, "near_lines": 400, "context_window": 200000, "budget": None,
            "privacy": False}
    opts.update(overrides)
    return skill_lint.run(path, kind, opts)


def rules(report, severity=None):
    return {f.rule for f in report.findings if severity is None or f.severity == severity}
