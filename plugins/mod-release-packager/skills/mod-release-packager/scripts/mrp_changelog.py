"""Draft Keep-a-Changelog entries from git history or manual entries."""
import datetime
import re
import subprocess
from pathlib import Path

SECTIONS = ["Added", "Changed", "Deprecated", "Removed", "Fixed", "Security"]
TYPE_MAP = {"feat": "Added", "feature": "Added", "add": "Added", "fix": "Fixed", "bugfix": "Fixed",
            "perf": "Changed", "refactor": "Changed", "change": "Changed", "update": "Changed",
            "revert": "Removed", "remove": "Removed", "deprecate": "Deprecated",
            "security": "Security", "sec": "Security"}
SKIPPED_TYPES = {"chore", "docs", "test", "tests", "ci", "build", "style", "release", "bump"}
CONV_RE = re.compile(r"^(?P<type>[A-Za-z]+)(?:\((?P<scope>[^)]*)\))?(?P<bang>!)?:\s*(?P<msg>.+)$")
WORD_MAP = {"add": "Added", "added": "Added", "fix": "Fixed", "fixed": "Fixed", "remove": "Removed",
            "removed": "Removed", "deprecate": "Deprecated"}


class GitError(Exception):
    pass


def _git(root, *args):
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        raise GitError(f"git unavailable: {e}") from None
    if r.returncode != 0:
        raise GitError(r.stderr.strip() or "git failed")
    return r.stdout


def latest_tag(root):
    try:
        return _git(root, "describe", "--tags", "--abbrev=0").strip() or None
    except GitError:
        return None


def git_commits(root, since=None):
    rng = f"{since}..HEAD" if since else "HEAD"
    out = _git(root, "log", rng, "--no-merges", "--pretty=format:%s%x1f%b%x1e")
    commits = []
    for rec in out.split("\x1e"):
        rec = rec.strip("\n")
        if not rec.strip():
            continue
        subject, _, body = rec.partition("\x1f")
        commits.append((subject.strip(), body))
    return commits


def classify(subject, body="", include_all=False):
    """Return (section, text) or None when the commit is not user-facing."""
    breaking = "BREAKING CHANGE" in body
    m = CONV_RE.match(subject)
    if m:
        typ = m.group("type").lower()
        msg = m.group("msg").strip()
        scope = m.group("scope")
        breaking = breaking or bool(m.group("bang"))
        if typ in SKIPPED_TYPES and not include_all:
            return None
        section = TYPE_MAP.get(typ, "Changed" if (include_all or typ not in SKIPPED_TYPES) else None)
        msg = msg[:1].upper() + msg[1:]
        if scope:
            msg = f"**{scope}**: {msg}"
    else:
        first = subject.split(" ", 1)[0].lower()
        section = WORD_MAP.get(first, "Changed")
        msg = subject.strip()
        if re.match(r"^(wip|merge|initial commit)\b", subject, re.I):
            return None
    msg = msg[:1].upper() + msg[1:] if msg else msg
    if breaking:
        msg = "**BREAKING** " + msg
        if section in ("Added", "Fixed"):
            section = "Changed"
    return section, msg


def parse_manual(lines):
    """Lines like 'fix: crash on load' or 'Added: new lantern'. Section words map directly."""
    items = []
    for raw in lines:
        line = raw.strip().lstrip("-* ").strip()
        if not line or line.startswith("#"):
            continue
        head, sep, rest = line.partition(":")
        if sep and head.strip().capitalize() in SECTIONS:
            rest = rest.strip()
            items.append((head.strip().capitalize(), rest[:1].upper() + rest[1:]))
            continue
        c = classify(line, include_all=True)
        if c:
            items.append(c)
    return items


def render_entry(version, items, date=None):
    date = date or datetime.date.today().isoformat()
    head = f"## [{version}] - {date}" if version.lower() != "unreleased" else "## [Unreleased]"
    lines = [head, ""]
    grouped = {s: [] for s in SECTIONS}
    for section, msg in items:
        if msg not in grouped[section]:
            grouped[section].append(msg)
    any_items = False
    for s in SECTIONS:
        if grouped[s]:
            any_items = True
            lines.append(f"### {s}")
            lines.extend(f"- {m}" for m in grouped[s])
            lines.append("")
    if not any_items:
        lines.extend(["_No user-facing changes recorded._", ""])
    return "\n".join(lines)


HEADER = ("# Changelog\n\nAll notable changes to this project are documented here.\n\n"
          "The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),\n"
          "and this project follows [Semantic Versioning](https://semver.org/).\n\n")


def insert_entry(existing, entry, version):
    if existing is None:
        return HEADER + entry + "\n"
    if re.search(rf"^##\s*\[?v?{re.escape(version)}\]?", existing, re.M):
        raise ValueError(f"CHANGELOG.md already has an entry for {version}")
    eol = "\r\n" if "\r\n" in existing else "\n"
    entry = entry.replace("\n", eol)
    m = re.search(r"^##\s*\[Unreleased\][^\r\n]*\r?\n", existing, re.M | re.I)
    if m:
        rest = existing[m.end():]
        nxt = re.search(r"^##\s", rest, re.M)
        pos = m.end() + (nxt.start() if nxt else len(rest))
        return existing[:pos] + entry + eol + existing[pos:]
    first = re.search(r"^##\s", existing, re.M)
    pos = first.start() if first else len(existing)
    sep = "" if first else eol
    return existing[:pos] + sep + entry + eol + existing[pos:]


def section_for_version(text, version):
    """Body of the changelog entry for a version (without the heading), or ''."""
    m = re.search(rf"^##\s*\[?v?{re.escape(version)}\]?[^\r\n]*\r?\n", text, re.M)
    if not m:
        return ""
    rest = text[m.end():]
    nxt = re.search(r"^##\s|^\[[^\]]+\]:\s", rest, re.M)
    return (rest[:nxt.start()] if nxt else rest).strip()
