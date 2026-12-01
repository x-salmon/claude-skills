#!/usr/bin/env python3
"""privacy-check: find anything that should not go public before you publish.

Stdlib only, Python 3.8+. Read-only: it never edits the target, and the only
git commands it runs are read-only ones with fsmonitor and optional locks off
(the target repo may be untrusted).

Usage:
    python privacy_check.py FOLDER [--git-history] [--denylist FILE]
                            [--allow ENTRY ...] [--json] [--no-default-denylist]

Exit code: 0 = no high findings, 1 = at least one high finding, 2 = usage error.
"""
import argparse
import fnmatch
import hashlib
import ipaddress
import json
import math
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

SEVERITIES = ("high", "medium", "low")
ALLOW_FILE = ".privacy-check-allow"
DEFAULT_DENYLIST = Path.home() / ".config" / "privacy-check" / "denylist.txt"
GIT_PREFIX = ["git", "--no-optional-locks", "-c", "core.fsmonitor=false",
              "-c", "log.showSignature=false", "-c", "gpg.program=false",
              "-c", "gpg.ssh.program=false", "-c", "gpg.x509.program=false",
              "-c", "core.pager=cat"]
MAX_READ_BYTES = 5 * 1024 * 1024
MAX_LINE_CHARS = 20000
LOG_MEDIUM_LINES = 50
LOG_HIGH_LINES = 200
MIN_ENTROPY = 3.3
SNIPPET_CONTEXT = 40

BINARY_EXT = {
    ".dll", ".exe", ".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".bz2", ".xz",
    ".so", ".dylib", ".bin", ".pdb", ".msi", ".jar", ".class", ".pyd", ".nupkg",
    ".apk", ".dmp", ".sqlite", ".db",
}
MEDIA_EXT = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".bmp", ".tif", ".tiff",
    ".mp3", ".mp4", ".wav", ".ogg", ".webm", ".mov", ".pdf", ".woff", ".woff2",
    ".ttf", ".otf", ".pyc", ".stl", ".glb", ".psd",
}
JPEG_EXT = {".jpg", ".jpeg", ".jpe"}
KEY_FILE_EXT = {".pem", ".key", ".p12", ".pfx", ".jks", ".keystore"}
KEY_FILE_NAMES = {"id_rsa", "id_dsa", "id_ecdsa", "id_ed25519", "credentials.json",
                  ".npmrc", ".pypirc", ".netrc"}
ENV_SAFE_SUFFIX = (".example", ".sample", ".template", ".dist", ".defaults")
FIXTURE_DIRS = {"eval", "evals", "fixture", "fixtures", "testdata", "test_data",
                "__fixtures__", "snapshots", "__snapshots__"}
CACHE_DIRS = {"__pycache__", ".pytest_cache"}
NOT_AN_EMAIL_TLD = {
    "png", "jpg", "jpeg", "gif", "svg", "webp", "ico", "js", "ts", "jsx", "tsx",
    "css", "html", "json", "md", "py", "txt", "yml", "yaml", "xml", "mp3", "mp4",
    "wav", "ogg", "zip", "gz", "tar", "lock", "toml", "cfg", "ini", "sh",
}
SAFE_EMAIL_LOCALS = {"git", "noreply", "no-reply", "donotreply", "do-not-reply"}
SAFE_EMAIL_TLDS = {"test", "invalid", "localhost", "local", "localdomain", "example"}
SAFE_EMAIL_DOMAIN_LABELS = {"example", "test", "domain", "yourdomain", "company"}
PLACEHOLDER_USERS = {
    "user", "users", "username", "usr", "player", "players", "you", "your",
    "yourname", "your_name", "your-name", "yourusername", "name", "me", "public",
    "default", "defaultuser0", "all", "shared", "guest", "admin", "administrator",
    "root", "runner", "runneradmin", "vscode", "node", "ubuntu", "ec2-user",
    "dev", "developer", "example", "foo", "bar", "test", "tester", "someone",
    "myuser", "jdoe", "johndoe", "john", "jane", "janedoe", "appuser", "docker",
    "build", "ci", "pi", "git", "claude", "home", "xxx", "xxxx", "abc",
}
PUBLIC_DNS = {"8.8.8.8", "8.8.4.4", "1.1.1.1", "1.0.0.1", "9.9.9.9", "208.67.222.222"}
VALUE_PLACEHOLDER_WORDS = (
    "your", "example", "changeme", "change_me", "placeholder", "xxxx", "****",
    "dummy", "sample", "redacted", "${", "{{", "<", "todo", "insert",
)
KEY_NAME_SKIP_WORDS = ("hash", "sha", "checksum", "digest", "uuid", "guid")

FIXES = {
    "email": "Remove it, or replace with a noreply/example.com address.",
    "home-path": "Replace the username with a placeholder such as <user> or ~.",
    "secret": "Revoke/rotate the credential now, then remove it and load it from an env var.",
    "env-file": "Delete it from the tree and history; ship a .env.example with fake values.",
    "key-file": "Remove the key file and rotate the key; add the pattern to .gitignore.",
    "ip": "Replace with a documentation address (192.0.2.x, 198.51.100.x, 203.0.113.x).",
    "steam-id": "Replace with an obviously fake ID (all zeros after the standard prefix).",
    "discord-id": "Replace with an obviously fake ID.",
    "phone": "Remove it or use a fictional number (555-0100 to 555-0199).",
    "log": "Delete the log or regenerate a short synthetic one with invented names, times and IDs.",
    "fixture-dir": "Confirm every file here is invented, not derived from real data; see the judgment checklist.",
    "binary": "Remove the binary; publish source and build instructions or a release asset.",
    "pycache": "Delete it (compiled caches embed build-machine paths) and add to .gitignore.",
    "gps": "Strip EXIF (e.g. exiftool -all= FILE) or replace the image.",
    "denylist": "Remove or rename the matched term, then re-run.",
    "git-author": "Use a noreply address going forward; rewriting history is a separate, deliberate step.",
}


class Finding:
    """One reportable item. Snippets are already redacted."""

    def __init__(self, severity, rule, file, line, snippet, fix, raw, commit=None):
        self.severity = severity
        self.rule = rule
        self.file = file
        self.line = line
        self.snippet = snippet
        self.fix = fix
        self.commit = commit
        key = "%s|%s|%s" % (rule, file, raw)
        self.fp = hashlib.sha1(key.encode("utf-8", "replace")).hexdigest()[:8]

    def to_dict(self):
        return {
            "severity": self.severity, "rule": self.rule, "file": self.file,
            "line": self.line, "snippet": self.snippet, "fix": self.fix,
            "fingerprint": self.fp, "commit": self.commit,
        }


def redact(text):
    """Keep just enough to recognise a value without revealing it."""
    if len(text) <= 5:
        return text[:1] + "***"
    return text[:2] + "***" + text[-1:]


def entropy(text):
    if not text:
        return 0.0
    n = len(text)
    return -sum(c / n * math.log2(c / n) for c in Counter(text).values())


# ---------------------------------------------------------------- line rules

class Rule:
    def __init__(self, rule_id, severity, pattern, fix_key, group=0, check=None, flags=0):
        self.id = rule_id
        self.severity = severity
        self.regex = re.compile(pattern, flags)
        self.fix = FIXES[fix_key]
        self.group = group
        self.check = check


def _email_ok(m, line):
    local, domain = m.group("local").lower(), m.group("domain").lower()
    tld = m.group("tld").lower()
    if local in SAFE_EMAIL_LOCALS or local.startswith(("noreply", "no-reply")):
        return False
    if "noreply" in domain or tld in NOT_AN_EMAIL_TLD or tld in SAFE_EMAIL_TLDS:
        return False
    labels = domain.split(".")
    if any(label in SAFE_EMAIL_DOMAIN_LABELS for label in labels[-2:]):
        return False
    return True


def _path_ok(m, line):
    name = m.group("name").strip(".").lower()
    if len(name) < 2 or name in PLACEHOLDER_USERS:
        return False
    if name[0] in "<{%$~[*" or set(name) <= {"x", "_", "-"}:
        return False
    return True


IP_CONTEXT_WORDS = {"to", "from", "ip", "addr", "address", "host", "server", "connect", "connecting",
                    "connected", "peer", "client", "remote", "at", "via", "proxy", "endpoint", "dns", "gateway"}


def _looks_like_product_version(text, before):
    """'BepInEx 5.4.22.0', 'Unity 2.1.0.3': a product name then a small dotted number is a version, not an IP.
    A word like 'to', 'host' or 'ip' before it keeps it an address."""
    prev = re.findall(r"[A-Za-z][\w-]*", before[-40:])
    word = prev[-1].lower() if prev else ""
    if not word or word in IP_CONTEXT_WORDS or before.endswith(("=", ":", "@", "/")):
        return False
    return int(text.split(".")[0]) < 10


def _ip_ok(m, line):
    text = m.group(0)
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return False
    if not ip.is_global or ip.is_multicast or text in PUBLIC_DNS:
        return False
    before = line[:m.start()].rstrip()
    if before[-1:].lower() == "v" or before.endswith(("==", ">=", "<=", "~=", "^", "~")):
        return False
    if "version" in line.lower():
        return False
    return not _looks_like_product_version(text, before)


def _phone_ok(m, line):
    return not re.search(r"555[ .-]?01\d\d", m.group(0))


def _discord_ok(m, line):
    return "discord" in line.lower() and not m.group(0).startswith("7656119")


def _openai_ok(m, line):
    tail = m.group(0)
    return sum(ch.isdigit() for ch in tail) >= 2 and entropy(tail) >= MIN_ENTROPY


def _assign_ok(m, line):
    name, value = m.group("key").lower(), m.group("val")
    if any(word in name for word in KEY_NAME_SKIP_WORDS):
        return False
    low = value.lower()
    if any(word in low for word in VALUE_PLACEHOLDER_WORDS):
        return False
    has_digit = any(ch.isdigit() for ch in value)
    has_alpha = any(ch.isalpha() for ch in value)
    return has_digit and has_alpha and entropy(value) >= MIN_ENTROPY


_SECRET_RULES = [
    Rule("secret-aws-key", "high", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b", "secret"),
    Rule("secret-github-token", "high",
         r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{22,})", "secret"),
    Rule("secret-anthropic-key", "high", r"\bsk-ant-[A-Za-z0-9_-]{20,}", "secret"),
    Rule("secret-openai-key", "high",
         r"\bsk-(?!ant-)(?:proj-|svcacct-|admin-)?[A-Za-z0-9_-]{32,}", "secret",
         check=_openai_ok),
    Rule("secret-slack-token", "high", r"\bxox[abprs]-[A-Za-z0-9-]{10,}", "secret"),
    Rule("secret-slack-webhook", "high",
         r"https://hooks\.slack\.com/services/T[A-Za-z0-9]+/B[A-Za-z0-9]+/[A-Za-z0-9]+",
         "secret"),
    Rule("secret-stripe-live", "high", r"\b[sr]k_live_[A-Za-z0-9]{16,}", "secret"),
    Rule("secret-stripe-test", "medium", r"\b[sr]k_test_[A-Za-z0-9]{16,}", "secret"),
    Rule("secret-private-key", "high",
         r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY(?: BLOCK)?-----",
         "secret"),
    Rule("secret-jwt", "high",
         r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{5,}", "secret"),
    Rule("secret-assignment", "high",
         r"""(?ix)(?P<key>[A-Za-z0-9_.-]{0,30}(?:api[_-]?key|token|secret|passw(?:or)?d|pwd)
         [A-Za-z0-9_.-]{0,20})["']?\s*[:=]\s*["']?(?P<val>[A-Za-z0-9+/_=.-]{16,})["']?""",
         "secret", group="val", check=_assign_ok),
]

_OTHER_RULES = [
    Rule("email", "medium",
         r"(?P<local>[A-Za-z0-9._%+-]+)@(?P<domain>[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*"
         r"\.(?P<tld>[A-Za-z]{2,}))\b", "email", group="local", check=_email_ok),
    Rule("home-path", "medium",
         r"""(?i)\b[A-Z]:(?:\\{1,4}|/)Users(?:\\{1,4}|/)(?P<name>[^\\/\s"'<>:*?|`,;()\[\]{}]+)""",
         "home-path", group="name", check=_path_ok),
    Rule("home-path", "medium",
         r"""(?<![\w.~])/(?:home|Users)/(?P<name>[A-Za-z0-9_][^/\s"'<>:*?|`,;()\[\]{}\\]*)""",
         "home-path", group="name", check=_path_ok),
    Rule("ip", "medium", r"(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?!\w|\.\d)", "ip", check=_ip_ok),
    Rule("steam-id", "low", r"\b7656119\d{10}\b", "steam-id"),
    Rule("discord-id", "low", r"\b\d{17,19}\b", "discord-id", check=_discord_ok),
    Rule("phone", "low",
         r"(?<![\w.:/+-])(?:\+\d{1,3}[ .-]?)?(?:\(\d{3}\)\s?|\d{3}[ .-])\d{3}[ .-]\d{4}(?![\w-])",
         "phone", check=_phone_ok),
    Rule("phone", "low",
         r"(?<![\w.])\+\d{1,3}[ .-]\d{1,4}[ .-]\d{3,4}[ .-]\d{3,4}(?!\w)", "phone"),
]

FILE_RULES = _SECRET_RULES + _OTHER_RULES
HISTORY_RULES = _SECRET_RULES
TIMESTAMP_RE = re.compile(
    r"^\W{0,3}(?:\d{4}[-/]\d{2}[-/]\d{2}[T ]\d{2}:\d{2}:\d{2}"
    r"|\d{2}:\d{2}:\d{2}[.,]\d{2,3}|\[\d{2}:\d{2}:\d{2}\])")


def scan_line(line, rules, deny_res):
    """Return non-overlapping hits as (severity, rule_id, (start, end), raw, fix)."""
    candidates = []
    for rx in deny_res:
        for m in rx.finditer(line):
            candidates.append(("high", "denylist", m.span(), m.group(0), FIXES["denylist"]))
    for rule in rules:
        for m in rule.regex.finditer(line):
            if rule.check and not rule.check(m, line):
                continue
            candidates.append((rule.severity, rule.id, m.span(rule.group),
                               m.group(rule.group), rule.fix))
    # Merge overlapping candidates into one hit whose span covers all of them,
    # so nothing a dropped rule matched is left unmasked in the snippet. The
    # reported rule is the most severe (then longest) one in the group.
    rank = {"high": 0, "medium": 1, "low": 2}
    groups = []
    for cand in sorted(candidates, key=lambda c: c[2][0]):
        if groups and cand[2][0] < groups[-1][1]:
            groups[-1][1] = max(groups[-1][1], cand[2][1])
            groups[-1][2].append(cand)
        else:
            groups.append([cand[2][0], cand[2][1], [cand]])
    merged = []
    for start, end, members in groups:
        best = min(members, key=lambda c: (rank.get(c[0], 3), -(c[2][1] - c[2][0])))
        merged.append((best[0], best[1], (start, end), line[start:end], best[4]))
    return merged


def build_snippets(line, hits):
    """Mask every hit on the line, then cut a window around each one."""
    ordered = sorted(hits, key=lambda h: h[2][0])
    pieces, pos, shift, new_spans = [], 0, 0, {}
    for hit in ordered:
        start, end = hit[2]
        masked = redact(hit[3])
        pieces.append(line[pos:start])
        new_start = start + shift
        pieces.append(masked)
        new_spans[id(hit)] = (new_start, new_start + len(masked))
        shift += len(masked) - (end - start)
        pos = end
    pieces.append(line[pos:])
    masked_line = "".join(pieces)
    out = {}
    for hit in ordered:
        s, e = new_spans[id(hit)]
        lo, hi = max(0, s - SNIPPET_CONTEXT), e + SNIPPET_CONTEXT
        text = masked_line[lo:hi].strip()
        out[id(hit)] = ("..." if lo > 0 else "") + text + ("..." if hi < len(masked_line) else "")
    return out


# ------------------------------------------------------------------- helpers

def load_denylist(paths):
    terms = []
    for path in paths:
        try:
            raw = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            print("privacy-check: cannot read denylist %s: %s" % (path, exc.strerror),
                  file=sys.stderr)
            continue
        for line in raw.splitlines():
            term = line.strip()
            if term and not term.startswith("#"):
                terms.append(re.compile(re.escape(term), re.IGNORECASE))
    return terms


def run_git(target, args, check_output=True):
    cmd = GIT_PREFIX + ["-C", str(target)] + args
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    try:
        return subprocess.run(cmd, capture_output=True, env=env, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None


def list_files(target):
    """Return (relative posix paths, mode). git ls-files in a repo, else a walk."""
    probe = run_git(target, ["rev-parse", "--is-inside-work-tree"])
    if probe is not None and probe.returncode == 0 and probe.stdout.strip() == b"true":
        res = run_git(target, ["ls-files", "-z", "--cached", "--others", "--exclude-standard"])
        if res is not None and res.returncode == 0:
            names = [n.decode("utf-8", "replace") for n in res.stdout.split(b"\0") if n]
            return sorted(set(names)), "git"
    files = []
    for root, dirs, names in os.walk(str(target)):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in names:
            rel = os.path.relpath(os.path.join(root, name), str(target))
            files.append(rel.replace(os.sep, "/"))
    return sorted(files), "walk"


def read_text(path):
    """Return decoded text, or None when the file looks binary."""
    try:
        with open(path, "rb") as handle:
            data = handle.read(MAX_READ_BYTES)
    except OSError:
        return None
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    if b"\0" in data[:8192]:
        return None
    return data.decode("utf-8", errors="replace")


def jpeg_has_gps(data):
    """True if a JPEG's Exif block carries a non-empty GPS IFD."""
    if data[:2] != b"\xff\xd8":
        return False
    i = 2
    while i + 4 <= len(data) and data[i] == 0xFF:
        marker = data[i + 1]
        if marker in (0xDA, 0xD9):
            break
        seg_len = int.from_bytes(data[i + 2:i + 4], "big")
        if marker == 0xE1 and data[i + 4:i + 10] == b"Exif\0\0":
            return _tiff_has_gps(data[i + 10:i + 2 + seg_len])
        i += 2 + seg_len
    return False


def _tiff_has_gps(tiff):
    if len(tiff) < 8 or tiff[:2] not in (b"II", b"MM"):
        return False
    order = "little" if tiff[:2] == b"II" else "big"

    def u16(off):
        return int.from_bytes(tiff[off:off + 2], order)

    def u32(off):
        return int.from_bytes(tiff[off:off + 4], order)

    ifd0 = u32(4)
    if ifd0 + 2 > len(tiff):
        return False
    for k in range(u16(ifd0)):
        entry = ifd0 + 2 + 12 * k
        if entry + 12 > len(tiff):
            return False
        if u16(entry) == 0x8825:
            gps = u32(entry + 8)
            return gps + 2 > len(tiff) or u16(gps) > 0
    return False


# ------------------------------------------------------------------ allowlist

def parse_allow(entries):
    rules = []
    for entry in entries:
        entry = entry.strip()
        if not entry or entry.startswith("#"):
            continue
        if entry.startswith("fp:"):
            rules.append(("fp", entry[3:].strip(), None))
        elif entry.startswith("rule:"):
            rules.append(("rule", entry[5:].strip(), None))
        elif ":" in entry and entry.rsplit(":", 1)[1].strip():
            glob, rule = entry.rsplit(":", 1)
            rules.append(("path", glob.strip(), rule.strip()))
        else:
            rules.append(("path", entry, None))
    return rules


def is_allowed(finding, allow):
    for kind, value, rule in allow:
        if kind == "fp" and finding.fp == value:
            return True
        if kind == "rule" and finding.rule == value:
            return True
        if kind == "path":
            hit = fnmatch.fnmatch(finding.file, value) or (
                "/" not in value and fnmatch.fnmatch(finding.file.rsplit("/", 1)[-1], value))
            if hit and (rule is None or rule == finding.rule):
                return True
    return False


# -------------------------------------------------------------------- scanning

def path_findings(rel, deny_res):
    """Findings that come from a file's name or location, not its content."""
    found = []
    parts = rel.split("/")
    name, ext = parts[-1], os.path.splitext(parts[-1])[1].lower()
    lowname = name.lower()

    def add(sev, rule, fix_key, snippet=None):
        found.append(Finding(sev, rule, rel, 0, snippet or name, FIXES[fix_key], rel))

    if lowname == ".env" or (lowname.startswith(".env.") and not lowname.endswith(ENV_SAFE_SUFFIX)):
        add("high", "env-file", "env-file")
    if ext in KEY_FILE_EXT or lowname in KEY_FILE_NAMES:
        add("high", "key-file", "key-file")
    if ext in BINARY_EXT:
        add("medium", "binary", "binary")
    if ext == ".pyc":
        add("medium", "pycache", "pycache")
    for rx in deny_res:
        if rx.search(rel):
            found.append(Finding("high", "denylist", rel, 0, "(file path matches a denylist term)",
                                 FIXES["denylist"], rel))
    return found


def scan_content(rel, text, rules, deny_res):
    findings, ts_lines, first_ts = [], 0, 0
    for number, line in enumerate(text.splitlines(), 1):
        line = line[:MAX_LINE_CHARS]
        if TIMESTAMP_RE.match(line):
            ts_lines += 1
            first_ts = first_ts or number
        hits = scan_line(line, rules, deny_res)
        if not hits:
            continue
        snippets = build_snippets(line, hits)
        for hit in hits:
            findings.append(Finding(hit[0], hit[1], rel, number, snippets[id(hit)],
                                    hit[4], hit[3]))
    if ts_lines >= LOG_MEDIUM_LINES:
        high = ts_lines >= LOG_HIGH_LINES and rel.lower().endswith(".log")
        findings.append(Finding(
            "high" if high else "medium", "log", rel, first_ts,
            "%d timestamped lines; looks like a real log" % ts_lines, FIXES["log"], rel))
    return findings


def scan_folder(target, deny_res):
    files, mode = list_files(target)
    findings, fixture_seen, scanned = [], set(), 0
    for rel in files:
        if rel == ALLOW_FILE:
            continue
        full = os.path.join(str(target), rel.replace("/", os.sep))
        if os.path.islink(full) or not os.path.isfile(full):
            continue
        scanned += 1
        parts = rel.split("/")
        findings.extend(path_findings(rel, deny_res))
        for idx, part in enumerate(parts[:-1]):
            marker = "/".join(parts[:idx + 1])
            if part.lower() in FIXTURE_DIRS and marker not in fixture_seen:
                fixture_seen.add(marker)
                findings.append(Finding("medium", "fixture-dir", marker, 0,
                                        "folder '%s' holds fixtures/evals" % part,
                                        FIXES["fixture-dir"], marker))
        ext = os.path.splitext(rel)[1].lower()
        if ext in JPEG_EXT:
            try:
                with open(full, "rb") as handle:
                    head = handle.read(1024 * 1024)
            except OSError:
                head = b""
            if jpeg_has_gps(head):
                findings.append(Finding("high", "gps-exif", rel, 0, "JPEG carries GPS EXIF data",
                                        FIXES["gps"], rel))
            continue
        if ext in BINARY_EXT or ext in MEDIA_EXT:
            continue
        text = read_text(full)
        if text is not None:
            findings.extend(scan_content(rel, text, FILE_RULES, deny_res))
    return findings, scanned, mode


def scan_history(target, deny_res):
    """Scan author emails and added lines in `git log -p`. Read-only."""
    findings, seen = [], set()
    probe = run_git(target, ["rev-parse", "--is-inside-work-tree"])
    if probe is None or probe.returncode != 0:
        print("privacy-check: --git-history ignored, not a git repository", file=sys.stderr)
        return findings
    authors = run_git(target, ["log", "--all", "--format=%H%x09%ae%x09%ce", "--", "."])
    if authors is not None and authors.returncode == 0:
        for row in authors.stdout.decode("utf-8", "replace").splitlines():
            sha, *emails = row.split("\t")
            for email in emails:
                m = _HISTORY_EMAIL.match(email.strip())
                if not m or not _email_ok(m, email) or email in seen:
                    continue
                seen.add(email)
                shown = redact(m.group("local")) + "@" + m.group("domain")
                findings.append(Finding("medium", "git-author", "(git history)", 0,
                                        "commit author/committer email " + shown,
                                        FIXES["git-author"], email, commit=sha[:8]))
    cmd = GIT_PREFIX + ["-C", str(target), "log", "--all", "-p", "-U0", "--no-color",
                        "--no-ext-diff", "--no-textconv", "--no-show-signature", "--format=@@COMMIT@@%H", "--", "."]
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
    except OSError:
        return findings
    commit, path, lineno = "", "", 0
    for raw in proc.stdout:
        line = raw.decode("utf-8", "replace").rstrip("\r\n")
        if line.startswith("@@COMMIT@@"):
            commit = line[10:18]
        elif line.startswith("+++ "):
            path = line[4:].split("\t")[0]
            path = path[2:] if path.startswith("b/") else path
        elif line.startswith("@@ "):
            m = re.search(r"\+(\d+)", line)
            lineno = int(m.group(1)) - 1 if m else 0
        elif line.startswith("+") and not line.startswith("+++"):
            lineno += 1
            body = line[1:MAX_LINE_CHARS]
            hits = scan_line(body, HISTORY_RULES, deny_res)
            if not hits:
                continue
            snippets = build_snippets(body, hits)
            for hit in hits:
                finding = Finding(hit[0], hit[1], path, lineno, snippets[id(hit)], hit[4],
                                  hit[3], commit=commit)
                if (finding.rule, hit[3]) in seen:
                    continue
                seen.add((finding.rule, hit[3]))
                finding.snippet += "  [in git history]"
                findings.append(finding)
    proc.stdout.close()
    proc.wait()
    return findings


_HISTORY_EMAIL = re.compile(
    r"(?P<local>[A-Za-z0-9._%+-]+)@(?P<domain>[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*"
    r"\.(?P<tld>[A-Za-z]{2,}))$")


# ---------------------------------------------------------------------- output

def render_text(target, mode, scanned, findings, accepted):
    lines = ["privacy-check: %s  (%d files, %s mode)" % (target, scanned, mode)]
    for sev in SEVERITIES:
        group = [f for f in findings if f.severity == sev]
        lines.append("")
        lines.append("%s (%d)" % (sev.upper(), len(group)))
        if not group:
            lines.append("  none")
        for f in group:
            where = f.file + (":%d" % f.line if f.line else "")
            if f.commit:
                where += " @" + f.commit
            lines.append("  %s  [%s]" % (where, f.rule))
            lines.append("      %s" % f.snippet)
            lines.append("      fix: %s" % f.fix)
            lines.append("      accept: fp:%s" % f.fp)
    counts = {sev: sum(1 for f in findings if f.severity == sev) for sev in SEVERITIES}
    lines.append("")
    lines.append("Summary: %d high, %d medium, %d low, %d accepted" % (
        counts["high"], counts["medium"], counts["low"], accepted))
    lines.append("Result: " + ("HIGH findings present, do not publish yet"
                               if counts["high"] else "no high findings (still do the judgment pass)"))
    return "\n".join(lines)


def build_parser():
    p = argparse.ArgumentParser(description="Find anything that should not go public.")
    p.add_argument("folder", help="folder to scan")
    p.add_argument("--git-history", action="store_true",
                   help="also scan commit author emails and `git log -p` for secrets")
    p.add_argument("--denylist", action="append", default=[], metavar="FILE",
                   help="file of private terms, one per line (case-insensitive)")
    p.add_argument("--no-default-denylist", action="store_true",
                   help="do not read ~/.config/privacy-check/denylist.txt")
    p.add_argument("--allow", action="append", default=[], metavar="ENTRY",
                   help="accepted finding: fp:HASH, rule:NAME, GLOB or GLOB:RULE")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    target = Path(args.folder).resolve()
    if not target.is_dir():
        print("privacy-check: not a folder: %s" % args.folder, file=sys.stderr)
        return 2
    deny_paths = list(args.denylist)
    if not args.no_default_denylist and DEFAULT_DENYLIST.is_file():
        deny_paths.append(DEFAULT_DENYLIST)
    deny_res = load_denylist(deny_paths)

    allow_entries = list(args.allow)
    allow_file = target / ALLOW_FILE
    if allow_file.is_file():
        allow_entries.extend(allow_file.read_text(encoding="utf-8", errors="replace").splitlines())
    allow = parse_allow(allow_entries)

    findings, scanned, mode = scan_folder(target, deny_res)
    if args.git_history:
        findings.extend(scan_history(target, deny_res))
    kept = [f for f in findings if not is_allowed(f, allow)]
    accepted = len(findings) - len(kept)
    order = {sev: i for i, sev in enumerate(SEVERITIES)}
    kept.sort(key=lambda f: (order[f.severity], f.file, f.line, f.rule))

    if args.json:
        counts = {sev: sum(1 for f in kept if f.severity == sev) for sev in SEVERITIES}
        counts["accepted"] = accepted
        print(json.dumps({"target": str(target), "mode": mode, "files_scanned": scanned,
                          "summary": counts, "findings": [f.to_dict() for f in kept]}, indent=2))
    else:
        print(render_text(target, mode, scanned, kept, accepted))
    return 1 if any(f.severity == "high" for f in kept) else 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(errors="replace")
    except AttributeError:
        pass
    sys.exit(main())
