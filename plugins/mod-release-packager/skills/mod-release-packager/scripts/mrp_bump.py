"""Semver bump across every version location, atomically, with dry-run."""
import datetime
import difflib
import os
import re
from pathlib import Path

import mrp_files
import mrp_project as mp


def parse(v):
    m = mp.SEMVER_RE.match(v.strip().lstrip("vV"))
    if not m:
        raise ValueError(f"'{v}' is not a semantic version (expected X.Y.Z)")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def next_version(current, part):
    if re.fullmatch(r"v?\d+\.\d+\.\d+.*", part):
        parse(part)
        return part.lstrip("vV")
    major, minor, patch = parse(current)
    if part == "major":
        return f"{major + 1}.0.0"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    if part == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise ValueError("bump target must be major, minor, patch or an explicit X.Y.Z")


def _apply(old, new):
    """Keep a trailing .N of four-part assembly versions; keep a leading v."""
    lead = "v" if old[:1] in "vV" else ""
    if re.fullmatch(r"[vV]?\d+\.\d+\.\d+\.\d+", old):
        return lead + new + "." + old.rsplit(".", 1)[1]
    return lead + new


def read_exact(path):
    raw = Path(path).read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    return raw.decode("utf-8-sig"), bom


def write_exact(path, text, bom):
    data = text.encode("utf-8")
    Path(path).write_bytes((b"\xef\xbb\xbf" if bom else b"") + data)


def plan_bump(project, part, date=None):
    """Return (old, new, changes{path: new_text}, notes[list of str])."""
    locs = mp.find_version_locations(project)
    prim = project.primary.version
    if not prim or mp.is_placeholder(prim):
        cands = [loc.version for loc in locs if not mp.is_placeholder(loc.version)]
        prim = cands[0] if cands else ""
    if not prim:
        raise ValueError("no current version found; pass an explicit X.Y.Z")
    new = next_version(prim, part)
    notes, texts, boms = [], {}, {}
    paths = []
    for loc in locs:
        if loc.path not in paths:
            paths.append(loc.path)
    for p in paths:
        texts[p], boms[p] = read_exact(p)
    count = 0
    for p in paths:
        file_locs = [l for l in locs if l.path == p]
        for rx in {id(l.regex): l.regex for l in file_locs}.values():
            first = next(l.first_only for l in file_locs if l.regex is rx)

            def sub(m, p=p):
                nonlocal count
                old = m.group("ver")
                if mp.is_placeholder(old):
                    return m.group(0)
                count += 1
                return m.group("pre") + _apply(old, new) + m.group("post")
            texts[p] = rx.sub(sub, texts[p], count=1 if first else 0)
    for p in paths:
        orig, _ = read_exact(p)
        if texts[p] == orig:
            texts.pop(p)
    changes = dict(texts)
    boms_out = {p: boms[p] for p in changes}
    mismatched = [l for l in locs if not mp.is_placeholder(l.version)
                  and mp.norm_version(l.version) != mp.norm_version(prim)]
    for l in mismatched:
        notes.append(f"{l.label} in {_rel(project, l.path)} was {l.version} (not {prim}); it is now {new}")
    readme = mp.find_readme(project)
    if readme:
        rtext, rbom = read_exact(readme)
        rnew = mp.README_VER_RE.sub(
            lambda m: m.group("pre") + new + m.group("post") if m.group("ver") == prim else m.group(0), rtext)
        if rnew != rtext:
            changes[readme] = rnew
            boms_out[readme] = rbom
    cl = mp.find_changelog(project)
    if cl:
        ctext, cbom = read_exact(cl)
        cnew, note = bump_changelog(ctext, prim, new, date)
        if note:
            notes.append(note)
        if cnew != ctext:
            changes[cl] = cnew
            boms_out[cl] = cbom
    else:
        notes.append("no CHANGELOG.md found; run the changelog command")
    if not changes:
        notes.append("nothing to change")
    return prim, new, changes, boms_out, notes


def bump_changelog(text, old, new, date=None):
    date = date or datetime.date.today().isoformat()
    eol = "\r\n" if "\r\n" in text else "\n"
    if re.search(rf"^##\s*\[?v?{re.escape(new)}\]?", text, re.M):
        return text, f"CHANGELOG already has an entry for {new}"
    m = re.search(r"^##\s*\[Unreleased\][^\r\n]*", text, re.M | re.I)
    if not m:
        return text, f"CHANGELOG has no [Unreleased] section; add an entry for {new} (changelog --write)"
    text = text[:m.end()] + f"{eol}{eol}## [{new}] - {date}" + text[m.end():]
    def link(mm):
        url = mm.group(1)
        tag_old = mm.group(2)
        nt = tag_old.replace(old, new) if old in tag_old else "v" + new
        return (f"[Unreleased]: {url}/compare/{nt}...HEAD{eol}[{new}]: {url}/compare/{tag_old}...{nt}")
    text = re.sub(r"^\[Unreleased\]:\s*(\S+?)/compare/(\S+?)\.\.\.HEAD", link, text, count=1, flags=re.M | re.I)
    return text, ""


def _rel(project, path):
    try:
        return Path(path).relative_to(project.root).as_posix()
    except ValueError:
        return str(path)


def diff_text(project, changes):
    out = []
    for p, new in changes.items():
        old, _ = read_exact(p)
        out.extend(difflib.unified_diff(old.splitlines(), new.splitlines(),
                                        f"a/{_rel(project, p)}", f"b/{_rel(project, p)}", lineterm="", n=0))
    return "\n".join(out)


def commit_changes(changes, boms):
    """All-or-nothing: write temp files, then replace; restore originals on failure."""
    backups = {p: Path(p).read_bytes() for p in changes}
    tmps = {}
    try:
        for p, text in changes.items():
            tmp = Path(str(p) + ".mrp-tmp")
            write_exact(tmp, text, boms.get(p, False))
            tmps[p] = tmp
        done = []
        try:
            for p, tmp in tmps.items():
                os.replace(tmp, p)
                done.append(p)
        except OSError:
            for p in done:
                Path(p).write_bytes(backups[p])
            raise
    finally:
        for tmp in tmps.values():
            if tmp.exists():
                tmp.unlink()
