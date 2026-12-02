"""Parse security audit output so vulnerable packages can be upgraded first.

Supported: `npm audit --json` (v7+ 'vulnerabilities', older/pnpm 'advisories'),
`pip-audit -f json`, `cargo audit --json`. Returns {ecosystem: {name: {severity, fixes}}}.
"""
import json
import re

import du_common as common
import du_declared as declared

SEVERITY_RANK = {"critical": 4, "high": 3, "moderate": 2, "medium": 2, "low": 1, "info": 0, "unknown": 1}


def _merge(table, name, severity, fixes=()):
    cur = table.get(name)
    sev = (severity or "unknown").lower()
    if cur is None:
        table[name] = {"severity": sev, "fixes": list(fixes)}
        return
    if SEVERITY_RANK.get(sev, 1) > SEVERITY_RANK.get(cur["severity"], 1):
        cur["severity"] = sev
    cur["fixes"] = sorted(set(cur["fixes"]) | set(fixes))


def parse_audit(text):
    """Detect the format and normalise. Returns {} when nothing is recognised."""
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return {}
    out = {}
    if isinstance(data, list):  # old pip-audit
        _pip_audit(data, out)
    elif isinstance(data, dict):
        vulns = data.get("vulnerabilities")
        if isinstance(vulns, dict) and "list" in vulns:
            _cargo_audit(vulns["list"], out)
        elif isinstance(vulns, dict):
            _npm_audit(vulns, out)
        if isinstance(data.get("advisories"), dict):
            _npm6_audit(data["advisories"], out)
        if isinstance(data.get("dependencies"), list):
            _pip_audit(data["dependencies"], out)
    return {k: v for k, v in out.items() if v}


def _npm_audit(vulns, out):
    table = out.setdefault("npm", {})
    for name, v in vulns.items():
        if not isinstance(v, dict):
            continue
        fa = v.get("fixAvailable")
        fixes = [fa["version"]] if isinstance(fa, dict) and fa.get("version") else []
        _merge(table, v.get("name", name), v.get("severity"), fixes)


def _npm6_audit(advisories, out):
    table = out.setdefault("npm", {})
    for a in advisories.values():
        if isinstance(a, dict) and a.get("module_name"):
            _merge(table, a["module_name"], a.get("severity"))


def _pip_audit(deps, out):
    table = out.setdefault("pip", {})
    for d in deps:
        if not isinstance(d, dict) or not d.get("vulns"):
            continue
        fixes = [f for v in d["vulns"] for f in v.get("fix_versions", [])]
        _merge(table, declared.norm_py(d.get("name", "")), "high", fixes)  # pip-audit gives no severity


def _cargo_audit(items, out):
    table = out.setdefault("cargo", {})
    for item in items:
        name = (item.get("package") or {}).get("name")
        if name:
            patched = (item.get("versions") or {}).get("patched", [])
            _merge(table, name, "high", [re.sub(r"^[>=^~\s]+", "", p) for p in patched])


def load(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            text = f.read()
    except OSError as e:
        raise common.DuError(f"cannot read audit file {path}: {e.strerror}")
    parsed = parse_audit(text)
    if not parsed:
        raise common.DuError(f"{path}: no vulnerabilities section recognised (npm audit, pip-audit or cargo audit JSON)")
    return parsed


def run_audits(root, ecosystems, warnings):
    """Run the audit tool for each detected ecosystem; tools that are missing are skipped."""
    out = {}
    for info in ecosystems:
        eco = info["ecosystem"]
        cmd = {"npm": ["pnpm" if info["manager"] == "pnpm" else "npm", "audit", "--json"],
               "pip": ["pip-audit", "-f", "json"], "cargo": ["cargo", "audit", "--json"]}.get(eco)
        if not cmd:
            continue
        r = common.run_command(cmd, root)
        if r.missing:
            warnings.append(f"{cmd[0]} not available; no audit data for {eco}")
            continue
        for k, v in parse_audit(r.out).items():  # audit tools exit non-zero when they find something
            out.setdefault(k, {}).update(v)
    return out


def lookup(audit, ecosystem, name):
    key = declared.norm_py(name) if ecosystem == "pip" else name
    return (audit or {}).get(ecosystem, {}).get(key)
