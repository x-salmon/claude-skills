"""Release notes and changelog lookup. Network is optional: every failure becomes a
status in the returned dict, never an exception. Tests replace ``http_get``.
"""
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import du_semver as semver

TIMEOUT = 15
MAX_BYTES = 2_000_000
USER_AGENT = "dependency-upgrader/1.0 (+https://github.com/x-salmon/claude-skills)"
CHANGELOG_NAMES = ["CHANGELOG.md", "CHANGES.md", "HISTORY.md", "RELEASES.md", "NEWS.md", "CHANGELOG", "CHANGELOG.rst"]
FLAG_RE = re.compile(r"\b(breaking(?:\s+changes?)?|deprecat\w*|removed?|removes|removal|renamed?|renames|"
                     r"drop(?:s|ped)?\s+support)\b", re.I)


class NetworkError(Exception):
    def __init__(self, msg, offline=False, status=None):
        super().__init__(msg)
        self.offline, self.status = offline, status


def http_get(url, headers=None, timeout=TIMEOUT):
    """GET url and return text. Raises NetworkError (offline=True when unreachable)."""
    hdr = {"User-Agent": USER_AGENT, "Accept": "application/json, text/plain, */*"}
    hdr.update(headers or {})
    if url.startswith("https://api.github.com/") and os.environ.get("GITHUB_TOKEN"):
        hdr["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    req = urllib.request.Request(url, headers=hdr)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read(MAX_BYTES).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raise NetworkError(f"HTTP {e.code} for {url}", status=e.code)
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise NetworkError(f"unreachable: {getattr(e, 'reason', e)}", offline=True)


# ---- repository discovery ----------------------------------------------------------

_GH = re.compile(r"github\.com[:/]+([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:[/#?].*)?$")


def github_repo(url):
    """Return (owner, repo) for any GitHub-looking URL form, else None."""
    if not url:
        return None
    url = url.strip()
    if url.startswith("github:"):
        url = "github.com/" + url[len("github:"):]
    elif re.match(r"^[\w.-]+/[\w.-]+$", url):
        url = "github.com/" + url
    m = _GH.search(url)
    return (m.group(1), m.group(2)) if m else None


def _json(url, fetch):
    try:
        return json.loads(fetch(url))
    except ValueError as e:
        raise NetworkError(f"bad JSON from {url}")


def find_repo(eco, name, to, fetch):
    """Return a repository URL string (maybe non-GitHub) or None."""
    if eco == "npm":
        data = _json(f"https://registry.npmjs.org/{urllib.parse.quote(name, safe='@')}/{urllib.parse.quote(to)}", fetch)
        repo = data.get("repository")
        return (repo.get("url") if isinstance(repo, dict) else repo) or data.get("homepage")
    if eco == "pip":
        data = _json(f"https://pypi.org/pypi/{urllib.parse.quote(name)}/json", fetch)
        info = data.get("info", {})
        urls = list((info.get("project_urls") or {}).values()) + [info.get("home_page")]
        for u in urls:
            if u and github_repo(u):
                return u
        return next((u for u in urls if u), None)
    if eco == "cargo":
        data = _json(f"https://crates.io/api/v1/crates/{urllib.parse.quote(name)}", fetch)
        crate = data.get("crate", {})
        return crate.get("repository") or crate.get("homepage")
    if eco == "go":
        if name.startswith("github.com/"):
            return "https://" + "/".join(name.split("/")[:3])
        if name.startswith("golang.org/x/"):
            return "https://github.com/golang/" + name.split("/")[2]
        return None
    if eco == "dotnet":
        low = name.lower()
        text = fetch(f"https://api.nuget.org/v3-flatcontainer/{low}/{to.lower()}/{low}.nuspec")
        try:
            tree = ET.fromstring(text)
        except ET.ParseError:
            return None
        repo = proj = None
        for el in tree.iter():
            tag = el.tag.rsplit("}", 1)[-1]
            if tag == "repository" and el.get("url"):
                repo = el.get("url")
            elif tag == "projectUrl" and el.text:
                proj = el.text.strip()
        return repo or proj
    return None


# ---- version / tag helpers ---------------------------------------------------------

def tag_version(tag):
    m = re.search(r"(\d+\.\d+(?:\.\d+)*(?:[-+.][0-9A-Za-z.+-]*)?)$", tag or "")
    return m.group(1) if m else None


def in_range(version, frm, to):
    v, a, b = semver.parse(version), semver.parse(frm), semver.parse(to)
    if not (v and a and b):
        return False
    return semver.compare(v, a) > 0 and semver.compare(v, b) <= 0


def pick_tags(releases, pkg, frm, to):
    """Releases newer than frm up to and including to; prefer tags naming the package (monorepos)."""
    picked = []
    for r in releases:
        v = tag_version(r.get("tag_name") or r.get("name"))
        if v and in_range(v, frm, to):
            picked.append(r)
    short = pkg.rsplit("/", 1)[-1].lower()
    named = [r for r in picked if short in (r.get("tag_name") or "").lower()]
    return named or picked


# ---- changelog slicing -------------------------------------------------------------

_HEADING = re.compile(r"^(#{1,4})\s+(.*)$|^(\S[^\n]*)\n[=-]{3,}\s*$", re.M)
_HEAD_VERSION = re.compile(r"\[?[vV]?(\d+\.\d+(?:\.\d+)*(?:-[0-9A-Za-z.]+)?)\]?")


def changelog_sections(text, frm, to):
    """Return the text of every changelog section whose heading version is in (frm, to]."""
    lines = text.splitlines()
    marks = []
    for n, line in enumerate(lines):
        m = re.match(r"^#{1,4}\s+(.*)$", line)
        if not m:
            continue
        v = _HEAD_VERSION.search(m.group(1))
        marks.append((n, v.group(1) if v else None))
    out = []
    for idx, (n, v) in enumerate(marks):
        if v and in_range(v, frm, to):
            end = len(lines)
            for n2, v2 in marks[idx + 1:]:
                if v2:
                    end = n2
                    break
            out.append("\n".join(lines[n:end]))
    return out


def extract_flagged(text, source=""):
    """Lines that mention breaking changes, deprecations, removals or renames."""
    seen, out = set(), []
    for line in text.splitlines():
        s = line.strip()
        if s and FLAG_RE.search(s):
            s = re.sub(r"^[-*+>#\s]+", "", s)[:300]
            if s.lower() not in seen:
                seen.add(s.lower())
                out.append({"line": s, "source": source})
    return out


def local_changelog(root, eco, name):
    """A CHANGELOG shipped inside the installed package (node_modules)."""
    if eco != "npm" or not root:
        return None
    base = Path(root) / "node_modules" / Path(*name.split("/"))
    for n in CHANGELOG_NAMES:
        p = base / n
        if p.is_file():
            try:
                return p, p.read_text(encoding="utf-8", errors="replace")
            except OSError:
                return None
    return None


# ---- orchestration -----------------------------------------------------------------

def registry_link(eco, name, version):
    q = urllib.parse.quote
    return {"npm": f"https://www.npmjs.com/package/{name}/v/{version}",
            "pip": f"https://pypi.org/project/{q(name)}/{version}/",
            "cargo": f"https://crates.io/crates/{name}/{version}",
            "go": f"https://pkg.go.dev/{name}@{version}",
            "dotnet": f"https://www.nuget.org/packages/{name}/{version}"}.get(eco)


def fetch_notes(eco, name, frm, to, root=None, offline=False, changelog_file=None, fetch=None):
    """Collect release notes between two versions. Never raises."""
    fetch = fetch or http_get
    res = {"package": name, "ecosystem": eco, "from": frm, "to": to, "status": "ok", "repo": None,
           "sources": [], "flagged": [], "links": [registry_link(eco, name, to)], "message": ""}
    texts = []
    if changelog_file:
        try:
            body = Path(changelog_file).read_text(encoding="utf-8", errors="replace")
            texts.append(("file", "local CHANGELOG file", body))
            res["sources"].append({"type": "file", "name": Path(changelog_file).name})
        except OSError as e:
            res["message"] = f"cannot read {changelog_file}: {e.strerror}"
    local = local_changelog(root, eco, name)
    if local:
        texts.append(("local", f"node_modules/{name}/{local[0].name}", local[1]))
        res["sources"].append({"type": "local", "name": local[0].name})
    if offline:
        res["status"] = "offline" if not texts else "partial"
        res["message"] = (res["message"] + " " if res["message"] else "") + "network skipped (--offline)"
    else:
        _network(res, eco, name, frm, to, fetch, texts)
    for kind, label, body in texts:
        for sec in (changelog_sections(body, frm, to) or ([body] if kind == "release" else [])):
            res["flagged"] += extract_flagged(sec, label)
    if not texts and res["status"] == "ok":
        res["status"] = "not_found"
        res["message"] = res["message"] or "no release notes or changelog found"
    return res


def _network(res, eco, name, frm, to, fetch, texts):
    try:
        repo = find_repo(eco, name, to, fetch)
    except NetworkError as e:
        _net_fail(res, e, texts)
        return
    res["repo"] = repo
    gh = github_repo(repo)
    if not gh:
        if not texts:
            res["status"] = "not_found"
            res["message"] = "no GitHub repository found in registry metadata" + (f" (repo: {repo})" if repo else "")
        return
    owner, rname = gh
    base = f"https://github.com/{owner}/{rname}"
    res["repo"] = base
    try:
        releases = json.loads(fetch(f"https://api.github.com/repos/{owner}/{rname}/releases?per_page=100"))
        for r in pick_tags(releases if isinstance(releases, list) else [], name, frm, to):
            texts.append(("release", f"GitHub release {r.get('tag_name')}", r.get("body") or ""))
            res["sources"].append({"type": "github-release", "tag": r.get("tag_name"), "url": r.get("html_url")})
    except (NetworkError, ValueError) as e:
        if isinstance(e, NetworkError) and e.offline:
            _net_fail(res, e, texts)
            return
    if not any(k == "release" for k, _, _ in texts):
        for fname in CHANGELOG_NAMES[:5]:
            try:
                body = fetch(f"https://raw.githubusercontent.com/{owner}/{rname}/HEAD/{fname}")
            except NetworkError as e:
                if e.offline:
                    _net_fail(res, e, texts)
                    return
                continue
            texts.append(("changelog", f"{fname} in {owner}/{rname}", body))
            res["sources"].append({"type": "changelog", "url": f"{base}/blob/HEAD/{fname}"})
            break
    res["links"].append(f"{base}/releases")


def _net_fail(res, err, texts):
    res["status"] = "partial" if texts else ("offline" if err.offline else "error")
    res["message"] = f"network lookup failed ({err}); notes are optional, continue without them"
