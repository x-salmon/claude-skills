"""File walking, exclusion rules, secret and user-path scanning."""
import fnmatch
import os
import re
from pathlib import Path

JUNK_DIRS = {".git", ".svn", ".hg", ".vs", ".idea", ".vscode", ".claude", "obj", "bin",
             "node_modules", "__pycache__", "dist", ".gradle", "build", ".godot"}
SOURCE_DIRS = {"src", "tests", "test", ".github", "docs"}
JUNK_FILES = ["*.user", "*.suo", "thumbs.db", ".ds_store", "desktop.ini", "*.bak", "*.tmp",
              "*.log", "*.orig", "*.swp", ".gitkeep", ".gitignore", ".gitattributes"]
SECRET_FILES = [".env", ".env.*", "*.pem", "*.pfx", "*.p12", "*.key", "id_rsa*", "id_ed25519*",
                "*.keystore", "*.jks", "secrets.*", "credentials*", "*.secret", ".npmrc", ".pypirc"]
SOURCE_FILES = ["*.cs", "*.csproj", "*.sln", "*.props", "*.targets", "*.java", "*.gradle"]
PDB = ["*.pdb"]
TEXT_EXT = {".json", ".md", ".txt", ".toml", ".cfg", ".ini", ".xml", ".yml", ".yaml", ".cs",
            ".csproj", ".props", ".properties", ".lang", ".bbcode", ".html", ".js", ".lua",
            ".gradle", ".mcmeta", ".vdf", ".sh", ".ps1", ".bat", ".csv", ".config"}
MAX_TEXT = 1_000_000

PLACEHOLDER_USERS = {"user", "username", "you", "yourname", "player", "example", "name", "me",
                     "public", "default", "<user>", "%username%", "{user}", "your_name", "someone"}
USER_PATH_RE = re.compile(
    r"(?:[A-Za-z]:[\\/]+Users[\\/]+([^\\/\s\"'<>|:*?]+)|/Users/([^/\s\"'<>|:*?]+)|/home/([^/\s\"'<>|:*?]+))")
SECRET_CONTENT = [
    ("private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("GitHub token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("API key (sk-)", re.compile(r"\bsk-[A-Za-z0-9_-]{24,}\b")),
]


def _match(name, patterns):
    low = name.lower()
    return any(fnmatch.fnmatch(low, p) for p in patterns)


def is_secret_name(name):
    return _match(name, SECRET_FILES)


def scan(root):
    """Return (files, junk_dirs): posix relative paths. Junk dirs are listed, not entered."""
    root = Path(root)
    files, junk = [], []
    for cur, dirs, names in os.walk(root, followlinks=False):
        rel_cur = Path(cur).relative_to(root)
        keep = []
        for d in sorted(dirs):
            if d.lower() in JUNK_DIRS:
                junk.append((rel_cur / d).as_posix())
            elif not (Path(cur) / d).is_symlink():
                keep.append(d)
        dirs[:] = keep
        for n in sorted(names):
            p = Path(cur) / n
            if p.is_symlink():
                continue
            files.append((rel_cur / n).as_posix())
    return files, junk


def exclusion_reason(rel, include_pdb=False, include_source=False, extra=()):
    """Why a payload file is left out of a package, or None."""
    parts = rel.split("/")
    name = parts[-1]
    if is_secret_name(name):
        return "secret"
    if _match(name, JUNK_FILES):
        return "junk"
    if not include_pdb and _match(name, PDB):
        return "pdb"
    if not include_source:
        if _match(name, SOURCE_FILES):
            return "source"
        if any(p.lower() in SOURCE_DIRS for p in parts[:-1]):
            return "source"
    for pat in extra:
        if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(name, pat):
            return "excluded"
    return None


def is_text(path):
    p = Path(path)
    return p.suffix.lower() in TEXT_EXT and p.stat().st_size <= MAX_TEXT


def read_text(path):
    return Path(path).read_bytes().decode("utf-8-sig", errors="replace")


def user_path_hits(text):
    """Absolute per-user paths that are not obvious placeholders."""
    hits = []
    for m in USER_PATH_RE.finditer(text):
        user = next(g for g in m.groups() if g)
        if user.lower().strip("%<>{}") in {u.strip("%<>{}") for u in PLACEHOLDER_USERS}:
            continue
        hits.append(m.group(0))
    return hits


def secret_hits(text):
    return [label for label, rx in SECRET_CONTENT if rx.search(text)]


def binary_user_path(data):
    """True when a DLL/PDB embeds a C:\\Users\\<name> build path."""
    for enc in ("utf-8", "utf-16-le"):
        needle = "C:\\Users\\".encode(enc)
        i = data.find(needle)
        while i != -1:
            tail = data[i + len(needle): i + len(needle) + 64]
            try:
                s = tail.decode(enc, errors="ignore")
            except Exception:
                s = ""
            user = re.split(r"[\\/\x00]", s)[0].strip()
            if user and user.lower() not in PLACEHOLDER_USERS:
                return True
            i = data.find(needle, i + 1)
    return False
