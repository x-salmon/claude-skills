"""Build an upgrade plan: list outdated, classify, filter, group, order safest-first."""
import fnmatch
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import du_audit as audit_mod
import du_common as common
import du_detect as detect
import du_groups as groups
import du_outdated as outdated
import du_semver as semver

PLAN_VERSION = 1


@dataclass
class PlanOptions:
    ecosystems: list = None
    only: list = field(default_factory=list)
    exclude: list = field(default_factory=list)
    max_level: str = "major"
    include_prerelease: bool = False
    literal_semver: bool = False      # True: do not treat 0.y minor bumps as major
    include_indirect: bool = False    # go only
    audit_file: str = None
    run_audit: bool = False
    security_first: bool = True
    custom_groups: list = field(default_factory=list)
    python: str = None


def split_patterns(values):
    return [p.strip() for v in (values or []) for p in v.split(",") if p.strip()]


def _matches(name, patterns):
    n = name.lower()
    return any(fnmatch.fnmatch(n, p.lower()) for p in patterns)


def make_item(eco, rec, opts):
    cur, tgt = rec["current"], rec["latest"]
    alt = rec["alt"]
    item = {"ecosystem": eco, "name": rec["name"], "current": cur, "target": tgt, "alt_target": alt,
            "dev": rec["dev"], "project": rec["project"], "group": None, "security": None,
            "fix_versions": [], "notes": []}
    if rec["extra"].get("deprecated"):
        item["notes"].append("package is marked deprecated")
    return _classify(item, opts)


def _classify(item, opts):
    level, is_pre = semver.classify(item["current"], item["target"])
    item["level"] = level
    item["prerelease"] = is_pre
    item["effective"] = level if opts.literal_semver else semver.effective_level(
        item["current"], item["target"], level, True)
    item["pre_1_0"] = semver.pre_1_0_risk(item["current"], level)
    return item


def _usable(item):
    return item["level"] not in ("same", "downgrade", "unknown")


def apply_ceiling(item, opts):
    """Return a skip reason, or None if item is acceptable (may switch to alt_target)."""
    def reason(it):
        if not _usable(it):
            return {"unknown": "version not parseable", "same": "already at target",
                    "downgrade": "target is older than current"}[it["level"]]
        if it["prerelease"] and not opts.include_prerelease:
            return "target is a prerelease (use --include-prerelease)"
        if not semver.within(it["effective"], opts.max_level):
            return f"{it['effective']} exceeds --max-level {opts.max_level}"
        return None

    why = reason(item)
    if why and item["alt_target"]:
        alt = dict(item, target=item["alt_target"], alt_target=None)
        _classify(alt, opts)
        if reason(alt) is None:
            item.update({k: alt[k] for k in ("target", "alt_target", "level", "prerelease", "effective", "pre_1_0")})
            item["notes"].append(f"newest release needs more than --max-level {opts.max_level}; "
                                 "upgrading to the newest in-range version instead")
            return None
    return why


def build_plan(root, opts=None, warnings=None):
    opts = opts or PlanOptions()
    warnings = warnings if warnings is not None else []
    root = Path(root)
    found = detect.detect(root)
    if opts.ecosystems:
        wanted = set(opts.ecosystems)
        found = [f for f in found if f["ecosystem"] in wanted]
        missing = wanted - {f["ecosystem"] for f in found}
        if missing:
            raise common.DuError(f"ecosystem not detected in project: {', '.join(sorted(missing))}")
    if not found:
        raise common.DuError("no supported project found (package.json, requirements.txt/pyproject.toml, "
                             "Cargo.toml, go.mod, *.csproj)")
    items = []
    for info in found:
        for rec in outdated.fetch(root, info, warnings, opts.python, opts.include_indirect):
            items.append(make_item(info["ecosystem"], rec, opts))
    audit = {}
    if opts.audit_file:
        audit = audit_mod.load(opts.audit_file)
    elif opts.run_audit:
        audit = audit_mod.run_audits(root, found, warnings)
    for it in items:
        hit = audit_mod.lookup(audit, it["ecosystem"], it["name"])
        if hit:
            it["security"], it["fix_versions"] = hit["severity"], hit["fixes"]
    return finish_plan(root, found, items, opts, audit, warnings)


def finish_plan(root, found, items, opts, audit, warnings):
    groups.assign_groups(items, opts.custom_groups)
    skipped, kept = [], []
    for it in items:
        why = apply_ceiling(it, opts)
        (skipped if why else kept).append({**it, "reason": why} if why else it)
    kept, skipped = _split_blocked_groups(kept, skipped)
    steps, skipped = _filter_and_pack(kept, skipped, opts)
    audit_on = bool(audit)
    steps.sort(key=lambda s: _order_key(s, opts.security_first and audit_on))
    for n, s in enumerate(steps, 1):
        s["id"] = n
    return {"version": PLAN_VERSION, "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "project": Path(root).resolve().name, "ecosystems": [_eco_summary(f) for f in found],
            "options": {"max_level": opts.max_level, "include_prerelease": opts.include_prerelease,
                        "only": opts.only, "exclude": opts.exclude, "literal_semver": opts.literal_semver},
            "audit": {"available": audit_on, "security_first": bool(opts.security_first and audit_on)},
            "steps": steps, "skipped": skipped, "warnings": warnings}


def _split_blocked_groups(kept, skipped):
    """A lockstep group moves whole or not at all: one blocked member holds back the rest."""
    blocked = {}
    for s in skipped:
        if s["group"]:
            blocked.setdefault(s["group"], s)
    still = []
    for it in kept:
        b = blocked.get(it["group"]) if it["group"] else None
        if b:
            skipped.append({**it, "reason": f"lockstep group held back: {b['name']} skipped ({b['reason']})"})
        else:
            still.append(it)
    return still, skipped


def _eco_summary(f):
    return {k: f.get(k) for k in ("ecosystem", "manager", "test", "build", "notes", "files")}


def _filter_and_pack(kept, skipped, opts):
    by_group, singles = {}, []
    for it in kept:
        (by_group.setdefault(it["group"], []) if it["group"] else singles).append(it)
    units = [[it] for it in singles] + list(by_group.values())
    steps = []
    for unit in units:
        names = [u["name"] for u in unit]
        why = None
        if opts.only and not any(_matches(n, opts.only) for n in names):
            why = "not selected by --only"
        elif opts.exclude and any(_matches(n, opts.exclude) for n in names):
            why = "excluded by --exclude" + (" (a member of its lockstep group matched)" if len(unit) > 1 else "")
        if why:
            skipped += [{**u, "reason": why} for u in unit]
            continue
        steps.append(_make_step(unit))
    return steps, skipped


def _make_step(unit):
    unit = sorted(unit, key=lambda u: u["name"])
    eco = unit[0]["ecosystem"]
    sev = [u["security"] for u in unit if u["security"]]
    return {"id": 0, "ecosystem": eco, "group": unit[0]["group"], "items": unit,
            "level": semver.max_level([u["level"] for u in unit]),
            "effective": semver.max_level([u["effective"] for u in unit]),
            "security": max(sev, key=lambda s: audit_mod.SEVERITY_RANK.get(s, 1)) if sev else None,
            "dev_only": all(u["dev"] for u in unit)}


def _order_key(step, security_first):
    sec = -audit_mod.SEVERITY_RANK.get(step["security"], 1) if step["security"] else 1
    return ((sec if security_first else 0), semver.RANK[step["effective"]],
            0 if step["dev_only"] else 1, step["ecosystem"], step["items"][0]["name"].lower())


def render_text(plan):
    lines = [f"Project: {plan['project']}   ecosystems: " + ", ".join(
        f"{e['ecosystem']} ({e['manager']})" for e in plan["ecosystems"])]
    if plan["audit"]["available"]:
        lines.append("Audit data loaded: vulnerable packages sorted first" if plan["audit"]["security_first"]
                     else "Audit data loaded (security-first ordering off)")
    lines.append("")
    if not plan["steps"]:
        lines.append("Nothing to upgrade.")
    for s in plan["steps"]:
        names = ", ".join(f"{i['name']} {i['current']} -> {i['target']}" for i in s["items"])
        tags = [s["effective"] if s["effective"] == s["level"] else f"{s['level']} (treated as {s['effective']})"]
        if s["security"]:
            tags.append(f"SECURITY {s['security']}")
        if len(s["items"]) > 1:
            tags.append("lockstep group")
        if s["dev_only"]:
            tags.append("dev")
        lines.append(f"{s['id']:>3}. [{s['ecosystem']}] {names}   ({', '.join(tags)})")
    if plan["skipped"]:
        lines += ["", "Skipped:"]
        lines += [f"     {i['name']} {i['current']} -> {i['target']}: {i['reason']}" for i in plan["skipped"]]
    if plan["warnings"]:
        lines += ["", "Warnings:"] + [f"  - {w}" for w in plan["warnings"]]
    return "\n".join(lines)
