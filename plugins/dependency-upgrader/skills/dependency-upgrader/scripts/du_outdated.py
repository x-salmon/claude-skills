"""Run each ecosystem's own 'outdated' command and parse its output into records.

A record is a dict: name, current, latest, alt (an in-range alternative target or None),
dev, project (dotnet only), and extra. Parsers take text and never run commands, so
tests feed them recorded output. Verified/uncertain status of every shape is listed in
references/ecosystems.md.
"""
import json
import re
from pathlib import Path

import du_common as common
import du_declared as declared
import du_detect as detect


def _record(name, current, latest, alt=None, dev=False, project=None, **extra):
    return {"name": name, "current": current, "latest": latest, "alt": alt, "dev": dev,
            "project": project, "extra": extra}


def _json_stream(text):
    """Yield every JSON value in text (go list and cargo outdated emit several)."""
    dec, i, text = json.JSONDecoder(), 0, text or ""
    while True:
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            return
        try:
            obj, i = dec.raw_decode(text, i)
        except ValueError:
            return
        yield obj


# ---- npm / pnpm / yarn -------------------------------------------------------------

def _spec_version(spec):
    m = re.match(r"^[\^~>=<\s]*(\d+\.\d+\.\d+\S*)$", spec or "")
    return m.group(1) if m else None


def parse_npm_outdated(text, decl):
    """`npm outdated --json` and `pnpm outdated --format json`: {name: {current, wanted, latest}}."""
    try:
        data = json.loads(text) if text.strip() else {}
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    out = []
    for name, info in data.items():
        if isinstance(info, list):
            info = info[0] if info else {}
        if not isinstance(info, dict) or not info.get("latest") or name not in decl:
            continue
        current = info.get("current") or _spec_version(decl[name]["spec"]) or info.get("wanted")
        wanted = info.get("wanted")
        alt = wanted if wanted and wanted not in (current, info["latest"]) else None
        out.append(_record(name, current, info["latest"], alt, decl[name]["dev"],
                           deprecated=bool(info.get("isDeprecated"))))
    return out


def parse_yarn_classic_outdated(text, decl):
    """`yarn outdated --json` (classic): NDJSON with a {"type":"table"} row set."""
    for obj in _json_stream(text):
        if isinstance(obj, dict) and obj.get("type") == "table":
            head = [h.lower() for h in obj["data"].get("head", [])]
            rows = obj["data"].get("body", [])
            idx = {h: i for i, h in enumerate(head)}
            out = []
            for row in rows:
                name = row[idx.get("package", 0)]
                if name not in decl:
                    continue
                wanted = row[idx["wanted"]] if "wanted" in idx else None
                current, latest = row[idx.get("current", 1)], row[idx.get("latest", 3)]
                alt = wanted if wanted and wanted not in (current, latest) else None
                out.append(_record(name, current, latest, alt, decl[name]["dev"]))
            return out
    return None


def fetch_npm(root, info, warnings):
    decl = declared.npm_declared(root)
    mgr = info["manager"]
    cmds = {"npm": ["npm", "outdated", "--json"], "pnpm": ["pnpm", "outdated", "--format", "json"],
            "yarn": ["yarn", "outdated", "--json"]}
    r = common.run_command(cmds[mgr], root)
    if r.missing:
        warnings.append(f"{mgr} not installed; cannot list outdated packages")
        return []
    records = None
    if mgr == "yarn":
        records = parse_yarn_classic_outdated(r.out, decl)
        if records is None:
            warnings.append("yarn outdated gave no table (yarn berry has no 'outdated'); falling back to 'npm outdated'")
            r = common.run_command(cmds["npm"], root)
            records = parse_npm_outdated(r.out, decl) if not r.missing else None
    else:
        records = parse_npm_outdated(r.out, decl)
    if records is None:
        warnings.append(f"could not parse {mgr} outdated output: {common.tail(r.text, 300)}")
        return []
    return records


# ---- pip / uv / poetry -------------------------------------------------------------

def parse_pip_outdated(text, decl):
    """`pip list --outdated --format=json`: [{name, version, latest_version, latest_filetype}]."""
    try:
        data = json.loads(text) if text.strip() else []
    except ValueError:
        return None
    if not isinstance(data, list):
        return None
    out = []
    for e in data:
        key = declared.norm_py(e.get("name", ""))
        if key not in decl or not e.get("latest_version"):
            continue
        out.append(_record(decl[key].get("name", e["name"]), e.get("version"), e["latest_version"],
                           None, decl[key]["dev"], filetype=e.get("latest_filetype")))
    return out


def fetch_pip(root, info, warnings, python):
    decl = declared.pip_declared(root, info["files"])
    r = common.run_command([python, "-m", "pip", "list", "--outdated", "--format=json"], root)
    if r.missing:
        warnings.append(f"{python} not found; cannot list outdated packages")
        return []
    records = parse_pip_outdated(r.out, decl) if r.ok else None
    if records is None:
        warnings.append(f"pip list --outdated failed: {common.tail(r.text, 300)}")
        return []
    if info["manager"] in ("uv", "poetry"):
        warnings.append(f"{info['manager']} project: versions come from the active environment "
                        "(pip list); sync it first so it matches the lockfile")
    return records


# ---- cargo -------------------------------------------------------------------------

def parse_cargo_outdated(text):
    """`cargo outdated --format json`: {"crate_name", "dependencies": [{name, project, compat, latest, kind}]}."""
    objs = [o for o in _json_stream(text) if isinstance(o, dict)]
    if not objs and text.strip():
        return None
    out, seen = [], set()
    for obj in objs:
        for d in obj.get("dependencies", []):
            name, cur, latest = d.get("name"), d.get("project"), d.get("latest")
            if not name or name in seen or latest in (None, "---", "Removed") or cur in (None, "---", "Removed"):
                continue
            seen.add(name)
            compat = d.get("compat")
            alt = compat if compat not in (None, "---", cur, latest) else None
            out.append(_record(name, cur, latest, alt, d.get("kind") == "Development"))
    return out


def fetch_cargo(root, info, warnings):
    cmd = ["cargo", "outdated", "--format", "json", "--root-deps-only"]
    if "[workspace]" in (Path(root) / "Cargo.toml").read_text(encoding="utf-8", errors="replace"):
        cmd.append("--workspace")
    r = common.run_command(cmd, root)
    if r.missing or "no such command" in r.text.lower() or "no such subcommand" in r.text.lower():
        warnings.append("cargo-outdated is not installed (cargo install --locked cargo-outdated); cargo skipped")
        return []
    records = parse_cargo_outdated(r.out)
    if records is None:
        warnings.append(f"could not parse cargo outdated output: {common.tail(r.text, 300)}")
        return []
    return records


# ---- go ----------------------------------------------------------------------------

def parse_go_list(text, include_indirect=False):
    """`go list -m -u -json all`: a stream of Module objects; Update is set when newer exists."""
    out = []
    for m in _json_stream(text):
        if not isinstance(m, dict) or m.get("Main") or not m.get("Update"):
            continue
        if m.get("Replace") or (m.get("Indirect") and not include_indirect):
            continue
        out.append(_record(m["Path"], m.get("Version"), m["Update"].get("Version"), None, False,
                           indirect=bool(m.get("Indirect")), deprecated=m.get("Deprecated") or None))
    return out


def fetch_go(root, info, warnings, include_indirect=False):
    r = common.run_command(["go", "list", "-m", "-u", "-json", "all"], root)
    if r.missing:
        warnings.append("go not installed; cannot list outdated modules")
        return []
    if not r.ok:
        warnings.append(f"go list failed: {common.tail(r.text, 300)}")
        return []
    return parse_go_list(r.out, include_indirect)


# ---- dotnet ------------------------------------------------------------------------

def parse_dotnet_json(text, root=None):
    """`dotnet list package --outdated --format json` (SDK 7.0.200+), output version 1."""
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict) or "projects" not in data:
        return None
    out, seen = [], set()
    for proj in data["projects"]:
        path = _rel_project(proj.get("path", ""), root)
        for fw in proj.get("frameworks", []):
            for p in fw.get("topLevelPackages", []):
                key = (path, p.get("id"))
                if key in seen or not p.get("latestVersion"):
                    continue
                seen.add(key)
                out.append(_record(p["id"], p.get("resolvedVersion") or p.get("requestedVersion"),
                                   p["latestVersion"], None, False, path, framework=fw.get("framework")))
    return out


_DOTNET_ROW = re.compile(r"^\s*>\s+(\S+)\s+(?:\(A\)\s+)?(\S+)\s+(\S+)\s+(\S+)\s*$")
_DOTNET_PROJECT = re.compile(r"^Project [`']([^`']+)[`'] has the following updates")


def parse_dotnet_text(text):
    """Console output fallback (older SDKs). Project names, not paths, are all it gives."""
    out, project = [], None
    for line in text.splitlines():
        m = _DOTNET_PROJECT.match(line.strip())
        if m:
            project = m.group(1)
            continue
        m = _DOTNET_ROW.match(line)
        if m and m.group(1) not in ("Top-level", "Transitive"):
            out.append(_record(m.group(1), m.group(3), m.group(4), None, False, None, project_name=project))
    return out


def _rel_project(path, root):
    if not path:
        return None
    p = path.replace("\\", "/")
    if root:
        r = Path(root).resolve().as_posix()
        if p.lower().startswith(r.lower() + "/"):
            return p[len(r) + 1:]
    return p.rsplit("/", 1)[-1] if re.match(r"^([A-Za-z]:)?/", p) else p


def fetch_dotnet(root, info, warnings):
    r = common.run_command(["dotnet", "list", "package", "--outdated", "--format", "json"], root)
    if r.missing:
        warnings.append("dotnet not installed; cannot list outdated packages")
        return []
    if not r.ok:
        warnings.append(f"dotnet list package failed (restore first?): {common.tail(r.text, 300)}")
        return []
    records = parse_dotnet_json(r.out, root)
    if records is None:
        records = parse_dotnet_text(r.out)
        if records:
            warnings.append("dotnet gave console output, not JSON (SDK older than 7.0.200?); project paths unknown")
    return records


def fetch(root, info, warnings, python=None, include_indirect=False):
    eco = info["ecosystem"]
    if eco == "npm":
        return fetch_npm(root, info, warnings)
    if eco == "pip":
        return fetch_pip(root, info, warnings, python or detect.default_python(root))
    if eco == "cargo":
        return fetch_cargo(root, info, warnings)
    if eco == "go":
        return fetch_go(root, info, warnings, include_indirect)
    if eco == "dotnet":
        return fetch_dotnet(root, info, warnings)
    return []
