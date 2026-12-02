"""What each project declares: name -> {spec, dev, file}. Used to filter tool output and
to tell dev dependencies from runtime ones."""
import re
from pathlib import Path

import du_detect as detect

_REQ = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*(.*)$")
DEV_HINTS = ("dev", "test", "lint", "doc", "typing", "ci")


def norm_py(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def npm_declared(root):
    pkg = detect.read_json(Path(root) / "package.json") or {}
    out = {}
    for field, dev in (("dependencies", False), ("optionalDependencies", False), ("devDependencies", True)):
        for name, spec in (pkg.get(field) or {}).items():
            out.setdefault(name, {"spec": str(spec), "dev": dev, "file": "package.json"})
    return out


def parse_requirement(text):
    """Parse one PEP 508 string. Returns (name, extras, rest) or None."""
    text = text.split("#", 1)[0].strip()
    if not text or text.startswith(("-", "git+", "http")) or "://" in text.split(";")[0].split("@")[0]:
        return None
    m = _REQ.match(text)
    if not m:
        return None
    return m.group(1), m.group(2) or "", m.group(3).strip()


def _requirements_file(root, rel, out, seen, dev):
    path = Path(root) / rel
    if rel in seen or not path.is_file():
        return
    seen.add(rel)
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError:
        return
    for line in lines:
        s = line.strip()
        m = re.match(r"^-r\s+(\S+)", s) or re.match(r"^--requirement[= ]\s*(\S+)", s)
        if m:
            sub = (Path(rel).parent / m.group(1)).as_posix()
            _requirements_file(root, sub, out, seen, dev)
            continue
        parsed = parse_requirement(line)
        if parsed:
            out.setdefault(norm_py(parsed[0]), {"spec": parsed[2], "dev": dev, "file": rel, "name": parsed[0]})


def pip_declared(root, files):
    root = Path(root)
    out, seen = {}, set()
    for rel in files:
        if rel.endswith(".txt"):
            dev = any(h in Path(rel).stem.lower() for h in DEV_HINTS)
            _requirements_file(root, rel, out, seen, dev)
    pp = detect.read_toml(root / "pyproject.toml") or {}
    proj = pp.get("project", {})
    for s in proj.get("dependencies", []) or []:
        _add_pep508(out, s, False)
    for group, items in (proj.get("optional-dependencies") or {}).items():
        for s in items:
            _add_pep508(out, s, True)
    for group, items in (pp.get("dependency-groups") or {}).items():
        for s in items:
            if isinstance(s, str):
                _add_pep508(out, s, True)
    poetry = pp.get("tool", {}).get("poetry", {})
    for name, spec in (poetry.get("dependencies") or {}).items():
        if name.lower() != "python":
            out.setdefault(norm_py(name), {"spec": _poetry_spec(spec), "dev": False, "file": "pyproject.toml", "name": name})
    for name, spec in (poetry.get("dev-dependencies") or {}).items():
        out.setdefault(norm_py(name), {"spec": _poetry_spec(spec), "dev": True, "file": "pyproject.toml", "name": name})
    for group, body in (poetry.get("group") or {}).items():
        for name, spec in (body.get("dependencies") or {}).items():
            out.setdefault(norm_py(name), {"spec": _poetry_spec(spec), "dev": group != "main",
                                           "file": "pyproject.toml", "name": name})
    return out


def _poetry_spec(spec):
    return spec.get("version", "") if isinstance(spec, dict) else str(spec)


def _add_pep508(out, text, dev):
    parsed = parse_requirement(text)
    if parsed:
        out.setdefault(norm_py(parsed[0]), {"spec": parsed[2], "dev": dev, "file": "pyproject.toml", "name": parsed[0]})


def cargo_declared(root):
    data = detect.read_toml(Path(root) / "Cargo.toml") or {}
    out = {}
    for field, dev in (("dependencies", False), ("build-dependencies", False), ("dev-dependencies", True)):
        for name, spec in (data.get(field) or {}).items():
            out.setdefault(name, {"spec": _poetry_spec(spec), "dev": dev, "file": "Cargo.toml"})
    return out
