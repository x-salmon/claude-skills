"""Summarise an apply run (results.json) as Markdown or JSON."""
import du_notes as notes


def summarize(results):
    steps = results.get("steps", [])
    return {"upgraded": [s for s in steps if s["status"] == "upgraded"],
            "failed": [s for s in steps if s["status"] == "failed"],
            "skipped_in_apply": [s for s in steps if s["status"] == "skipped"],
            "planned": [s for s in steps if s["status"] == "dry-run"],
            "skipped_in_plan": results.get("skipped", [])}


def _pkg_line(p, eco):
    link = notes.registry_link(eco, p["name"], p["target"])
    sec = f" [{p['security']} severity advisory]" if p.get("security") else ""
    return f"`{p['name']}` {p['current']} -> {p['target']} ({p['level']}){sec}" + (f" - [release page]({link})" if link else "")


def attach_notes(results, fetch_fn):
    """Add 'notes' (flagged lines and links) to every upgraded or failed package."""
    for s in results.get("steps", []):
        if s["status"] in ("upgraded", "failed"):
            for p in s["packages"]:
                p["notes"] = fetch_fn(s["ecosystem"], p["name"], p["current"], p["target"])
    return results


def render_markdown(results):
    g = summarize(results)
    out = [f"# Dependency upgrade report: {results.get('project', '')}", ""]
    if results.get("branch"):
        out.append(f"Branch `{results['branch']}` (from `{results['base_commit']}`), "
                   f"{results.get('started', '')} to {results.get('finished', '')}.")
    if results.get("dry_run"):
        out.append("Dry run: nothing was changed.")
    out.append(f"\n**{len(g['upgraded'])} upgraded, {len(g['failed'])} failed and rolled back, "
               f"{len(g['skipped_in_apply'])} no-ops, {len(g['skipped_in_plan'])} skipped by the plan.**\n")
    if results.get("baseline_failed"):
        bad = [b for b in results["baseline"] if not b["ok"]][0]
        out += ["## Baseline failed", "", f"`{bad['cmd']}` fails before any upgrade, so nothing was applied.",
                "```", bad["output_tail"], "```", ""]
    out += _section("Upgraded", g["upgraded"], _upgraded_row)
    out += _section("Failed (rolled back)", g["failed"], _failed_row)
    out += _section("Planned (dry run)", g["planned"], lambda s: _pkgs(s) + [f"  - `{c}`" for c in s.get("commands", [])])
    out += _section("No change made", g["skipped_in_apply"], lambda s: _pkgs(s) + [f"  - {s['reason']}"])
    if g["skipped_in_plan"]:
        out += ["## Skipped by the plan", ""]
        out += [f"- `{i['name']}` {i['current']} -> {i['target']}: {i.get('reason')}" for i in g["skipped_in_plan"]]
        out.append("")
    if results.get("warnings"):
        out += ["## Warnings", ""] + [f"- {w}" for w in results["warnings"]] + [""]
    return "\n".join(out).rstrip() + "\n"


def _pkgs(step):
    return [f"- {_pkg_line(p, step['ecosystem'])}" for p in step["packages"]]


def _notes_lines(step):
    out = []
    for p in step["packages"]:
        n = p.get("notes")
        if not n:
            continue
        if n["flagged"]:
            out.append(f"  - Notes for `{p['name']}` that mention breaking/deprecated/removed/renamed:")
            out += [f"    - {f['line']}" for f in n["flagged"][:10]]
        elif n["status"] != "ok":
            out.append(f"  - Notes for `{p['name']}`: {n['status']} ({n['message']})")
        out += [f"  - {link}" for link in n["links"][1:2]]
    return out


def _upgraded_row(s):
    return _pkgs(s) + [f"  - commit `{s['commit']}`"] + _notes_lines(s) + \
        ([f"  - unrelated files changed during this step and left untouched: {', '.join(s['unrelated_changes'])}"]
         if s.get("unrelated_changes") else [])


def _failed_row(s):
    rows = _pkgs(s) + [f"  - failed during **{s['phase']}**: {s['reason']}"]
    if s.get("log"):
        rows.append(f"  - full output: `{s['log']}` (inside the repo's `.git/dependency-upgrader/`)")
    if s.get("output_tail"):
        rows += ["  - last output:", "    ```", *("    " + ln for ln in s["output_tail"].splitlines()[-15:]), "    ```"]
    return rows + _notes_lines(s)


def _section(title, steps, row):
    if not steps:
        return []
    out = [f"## {title}", ""]
    for s in steps:
        out += row(s)
    return out + [""]
