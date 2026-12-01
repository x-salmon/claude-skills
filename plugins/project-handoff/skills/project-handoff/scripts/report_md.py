"""Markdown rendering for discover.py reports (git repo, plain folder, sweep)."""
from __future__ import annotations

MAX_STATUS_LINES = 40


def _fresh(flag: bool, ref_label: str, stale_word: str = "stale") -> str:
    return f"newer than {ref_label}" if flag else f"OLDER than {ref_label}: {stale_word}"


def evidence_sections(r: dict, ref_label: str) -> list[str]:
    """Docs, build outputs, tests and TODOs: shared by git and folder reports."""
    t = r["tests"]
    out = ["", "## Status / plan docs"]
    docs = [f"- {d['path']} (modified {d['modified']}"
            + (f"; last commit {d['last_commit']})" if "last_commit" in d else ")") for d in r["docs"]]
    out += docs or ["- none found"]

    out += ["", "## Build outputs on disk"]
    for b in r["build_outputs"]:
        out.append(f"- {b['dir']}/: newest {b['newest_file']} modified {b['modified']} "
                   f"({_fresh(b['after_ref'], ref_label, 'stale build')})")
    if not r["build_outputs"]:
        out.append("- none found")
    out.append(f"- A build newer than the {ref_label} is indirect evidence only; it doesn't prove tests ran or passed.")

    out += ["", "## Tests", f"- Test files: {t['file_count']}"]
    out += [f"  - {f}" for f in t["sample"]]
    if t["file_count"] > len(t["sample"]):
        out.append(f"  - ... ({t['file_count'] - len(t['sample'])} more)")
    out.append("- Commands found:" if t["commands"] else "- Commands found: none")
    out += [f"  - {c}" for c in t["commands"]]
    for m in t["missing_projects"]:
        out.append(f"- MISSING test project: {m} (build records reference it but it isn't on disk; "
                   "the tests can't be re-run until it's restored)")
    out.append("- CI: " + (", ".join(f"{c['file']}{' (runs tests)' if c['mentions_tests'] else ''}"
                                     for c in t["ci"]) or "none"))
    for b in t["test_builds"]:
        out.append(f"- Compiled test binary: {b['newest_file']} modified {b['modified']} "
                   f"({_fresh(b['after_ref'], ref_label)}); shows the tests compiled, not that they ran or passed")
    out.append("- Recorded results on disk:" if t["artifacts"] else "- Recorded results on disk: none found")
    for a in t["artifacts"]:
        out.append(f"  - {a['path']} modified {a['modified']} ({_fresh(a['after_ref'], ref_label)})"
                   + (f"; {a['note']}" if a.get("note") else ""))
    out.append("- Reminder: test files and commands show tests EXIST, not that they PASS.")

    td = r["todos"]
    out += ["", f"## TODO/FIXME/HACK/XXX markers: {td['total']}"]
    if td["top_files"]:
        out.append("- Top files: " + ", ".join(f"{f} ({n})" for f, n in td["top_files"]))
    out += [f"  - {i}" for i in td["items"]]
    return out


def git_markdown(r: dict) -> str:
    h, wt = r["head"], r["working_tree"]
    out = [f"# Discovery: {r['repo']}", f"_generated {r['generated']} (read-only scan; no fetch)_", "", "## HEAD"]
    if not h["has_commits"]:
        out.append("- No commits yet.")
    else:
        out.append(f"- Branch `{h['branch']}` @ `{h['sha']}` ({h.get('commit_date')}): {h.get('subject')}")
        out.append(f"- Upstream: {h.get('upstream') or 'none'} {h.get('upstream_track') or ''}".rstrip())
        if r.get("head_vs_default") and r["default_branch"]:
            hv = r["head_vs_default"]
            out.append(f"- vs default `{r['default_branch']}`: {hv['ahead']} ahead, {hv['behind']} behind")
    out.append(f"- Last fetch: {r['last_fetch'] or 'never/unknown'} (remote-tracking info is only as fresh as this)")
    out.append(f"- Remotes: {', '.join(r['remotes']) or 'none'}")
    if r.get("missing_from_head"):
        hv = r.get("head_vs_default") or {}
        out += ["", f"## NOT in this checkout: {hv.get('behind', '?')} commit(s) on `{r['default_branch']}`",
                "_Files on disk do not include these. Plan/status docs read from disk may be stale._"]
        out += [f"- {c}" for c in r["missing_from_head"]]
        if hv.get("behind", 0) > len(r["missing_from_head"]):
            out.append(f"- ... ({hv['behind'] - len(r['missing_from_head'])} more)")
    if r.get("tags"):
        out += ["", "## Recent tags"] + [f"- {t}" for t in r["tags"]]

    out += ["", "## Uncommitted work",
            f"- {wt['total']} paths: {wt['staged']} staged, {wt['unstaged']} unstaged, {wt['untracked']} untracked"
            + (f"; {wt['shortstat']}" if wt["shortstat"] else "")]
    out += [f"  - `{e}`" for e in wt["entries"]]
    if wt["truncated"]:
        out.append(f"  - ... ({wt['total'] - MAX_STATUS_LINES} more)")
    out.append(f"- Stashes: {len(wt['stashes'])}")
    out += [f"  - {s}" for s in wt["stashes"]]

    out += ["", "## Recent commits (HEAD, newest first)"] + [f"- {ln}" for ln in r["log"]]
    out += _branch_lines(r)

    out += ["", "## STATUS.md history"]
    s = r["status_md"]
    out.append(f"- Last committed {s['date']} ({s['last_commit']}), {s['commits_since']} commits since" if s
               else "- STATUS.md not in git history (may still exist untracked; see docs below)")
    out += evidence_sections(r, "HEAD commit")
    return "\n".join(out) + "\n"


def _branch_lines(r: dict) -> list[str]:
    out = ["", f"## Branches (default: {r['default_branch'] or 'unknown'})"]
    for b in r["branches"]:
        bits = [f"`{b['name']}` {b['date']}"]
        if b.get("track"):
            bits.append(f"upstream {b['track']}")
        if b["merged_into_default"]:
            bits.append("MERGED into default")
        elif "ahead" in b:
            bits.append(f"{b['ahead']} ahead / {b['behind']} behind default")
            if b.get("unique_patches") is not None:
                bits.append(f"{b['unique_patches']} commit(s) with content not on default"
                            + (" (content already on default: squash/rebase merged?)" if b["unique_patches"] == 0 else ""))
        out.append(f"- {'; '.join(bits)} - {b['subject']}")
    if r["remote_only_branches"]:
        out.append(f"- Remote-only: {', '.join(r['remote_only_branches'][:20])}")
    if len(r["worktrees"]) > 1:
        out += ["", "## Worktrees"]
        out += [f"- {w['path']} [{w['branch']}]" + (" PRUNABLE" if w["prunable"] else "") for w in r["worktrees"]]
    return out


def folder_markdown(r: dict) -> str:
    out = [f"# Discovery: {r['repo']}", f"_generated {r['generated']} (read-only scan)_", "",
           "## NOT a git repository" if not r.get("git_no_commits") else "## Git repository with NO commits yet",
           "- No commit history, branches or diffs exist, so nothing here is tied to a version.",
           "- Dates below are file modification times. Copying, unzipping or syncing can reset them.",
           f"- Files scanned: {r['files_scanned']}" + (" (limit reached; scan is partial)" if r["walk_truncated"] else "")]
    ns = r["newest_source"]
    out.append(f"- Newest source change: {ns['path']} at {ns['modified']} (the reference point for fresh/stale below)"
               if ns else "- Newest source change: no source files found")
    if r["child_projects"]:
        out += ["", f"## This folder holds {len(r['child_projects'])} projects",
                "- For an overview of them, run discover.py with --sweep on this folder."]
        out += [f"  - {p}" for p in r["child_projects"][:20]]
    out += ["", "## Recent file changes (newest first)"] + [f"- {ln}" for ln in r["recent_files"]]
    out += evidence_sections(r, "newest source change")
    return "\n".join(out) + "\n"


def sweep_markdown(rows: list[dict], generated: str) -> str:
    out = [f"# Project sweep ({len(rows)} projects)", f"_generated {generated} (read-only scan; no fetch)_", "",
           "| Project | Kind | Where | Last change | Behind default | Uncommitted | Test files | Recorded test results | Build output | Status docs |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        out.append("| " + " | ".join(str(r.get(k, "")) for k in (
            "name", "kind", "where", "last_change", "behind", "uncommitted", "test_files",
            "results", "build", "status_docs")) + " |")
    out += ["", "Paths:"] + [f"- {r['name']}: {r['path']}" for r in rows]
    out += ["", "Recorded results are fresh only if newer than the last commit (git) or newest source change (folder).",
            "Test files show tests EXIST, not that they PASS. Run discover.py on one project for detail."]
    return "\n".join(out) + "\n"
