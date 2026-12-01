"""Gather facts about a project folder to feed a PLAYTEST.md. Standard library only.

Everything reported comes from files in the folder, with file and line, so the
checklist never has to invent a string, key or log line.
"""
import json
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", "bin", "obj", "__pycache__", ".godot", ".import",
             "Library", "Temp", "Binaries", "Intermediate", "build", "dist", ".venv",
             "venv", ".gradle", "target", ".idea", ".vs", "fixtures"}
SOURCE_EXT = {".cs", ".gd", ".cpp", ".h", ".java", ".kt", ".py", ".js", ".ts", ".lua",
              ".rs", ".go", ".psc", ".sp", ".c"}
DOC_EXT = {".md", ".txt", ".rst"}
MAX_FILE_BYTES = 1_000_000
MAX_FILES = 3000
CAP = {"log_calls": 80, "strings": 60, "config_keys": 60, "debug_commands": 40, "features": 60}

LOG_CALL = re.compile(
    r"(?:\b(?:Logger|logger|LOGGER|Log|MelonLogger|Monitor|Debug|logging|console)\.\w+"
    r"|\b(?:print|printerr|print_debug|push_error|push_warning|UE_LOG|LogInfo|LogWarning|LogError))"
    r"\s*\(")
LITERAL = re.compile(r'"((?:[^"\\\n]|\\.)*)"')
TWO_WORDS = re.compile(r"[A-Za-z]{2,}\s+[A-Za-z]{2,}")
LOAD_HINT = re.compile(r"load|init|ready|enabl|start|version|patch", re.I)
CONFIG_PATTERNS = (
    re.compile(r'Config\.Bind(?:<[^>]+>)?\(\s*"([^"]*)"\s*,\s*"([^"]*)"\s*,\s*([^,)]+)'),
    re.compile(r'\.(?:define|defineInRange|comment)\w*\(\s*"([^"]+)"'),
    re.compile(r'get_setting\(\s*"([^"]+)"'),
)
DEBUG_PATTERNS = (
    ("debug button", re.compile(r'AddDebugFunction\w*\(\s*"([^"]+)"')),
    ("command attribute", re.compile(r'\[(?:ConsoleCommand|Command|RegisterCommand)\w*\(\s*"([^"]+)"')),
    ("command registration", re.compile(r'(?:register|Register|add_command|AddCommand)\w*\(\s*"([^"]+)"')),
    ("SMAPI command", re.compile(r'ConsoleCommands\.Add\(\s*"([^"]+)"')),
    ("brigadier command", re.compile(r'\bliteral\(\s*"([^"]+)"')),
    ("input action", re.compile(r'is_action\w*\(\s*"((?:debug|cheat)\w*)"')),
)
FEATURE_HEADS = re.compile(
    r"feature|what it does|highlights|changes|added|usage|how to play|gameplay|"
    r"roadmap|todo|controls|commands|changelog", re.I)
LOC_DIRS = {"loc", "lang", "i18n", "translations", "locale", "localization", "localisation", "languages"}
BEPINEX = re.compile(r'\[BepInPlugin\(\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*"([^"]+)"')
BEPINEX_DEP = re.compile(r'\[BepInDependency\(\s*"([^"]+)"')
MELON = re.compile(r'MelonInfo\(\s*typeof\(\w+\)\s*,\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*"([^"]+)"')

MOD_LOADERS = {"bepinex", "melonloader", "forge", "neoforge", "fabric", "smapi", "rimworld", "skse"}
KNOWN_LOGS = {
    "bepinex": ["BepInEx/LogOutput.log (game folder)", "Player.log (Unity)"],
    "melonloader": ["MelonLoader/Latest.log (game folder)"],
    "forge": ["logs/latest.log", "logs/debug.log"],
    "neoforge": ["logs/latest.log", "logs/debug.log"],
    "fabric": ["logs/latest.log"],
    "smapi": ["%APPDATA%/StardewValley/ErrorLogs/SMAPI-latest.txt"],
    "rimworld": ["Player.log under the game's LocalLow folder"],
    "skse": ["SKSE plugin logs and Papyrus logs under Documents/My Games"],
    "godot": ["user://logs/godot.log (if file logging is enabled)"],
    "unreal": ["<Project>/Saved/Logs/<Project>.log"],
    "unity": ["Player.log under the game's LocalLow folder"],
}


def read(path):
    return path.read_text(encoding="utf-8", errors="replace")


def _inside(path, root):
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def walk(root):
    files = []
    root_real = Path(root).resolve()
    for cur, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS
                         and not (Path(cur) / d).is_symlink())
        for name in sorted(names):
            p = Path(cur) / name
            try:
                # Never follow links out of the project (symlinks, junctions).
                if p.is_symlink() or not _inside(p.resolve(), root_real):
                    continue
                if p.stat().st_size <= MAX_FILE_BYTES:
                    files.append(p)
            except OSError:
                continue
            if len(files) >= MAX_FILES:
                return files
    return files


def rel(path, root):
    return path.relative_to(root).as_posix()


# --------------------------------------------------------------- manifests

def _json_manifest(path, text):
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    if "UniqueID" in data:
        return "smapi", {k: data.get(k) for k in ("Name", "UniqueID", "Version", "Author", "Dependencies")}
    if path.name == "fabric.mod.json":
        return "fabric", {k: data.get(k) for k in ("id", "name", "version", "depends", "entrypoints")}
    if "version_number" in data:
        return "thunderstore", {k: data.get(k) for k in ("name", "version_number", "dependencies")}
    if path.name == "package.json":
        return "package.json", {k: data.get(k) for k in ("name", "version", "scripts")}
    return None


def _about_xml(text):
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        return None  # refuse entity tricks in untrusted project files
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return None
    data = {tag: (root.findtext(tag) or "").strip() for tag in ("name", "packageId", "author")}
    data["supportedVersions"] = [li.text for li in root.findall("./supportedVersions/li")]
    return "rimworld", data


def _toml_mod(text):
    data = {}
    for key in ("modId", "version", "displayName"):
        m = re.search(rf'^\s*{key}\s*=\s*"([^"]*)"', text, re.M)
        if m:
            data[key] = m.group(1)
    return data


def _godot_project(text):
    data = {}
    for key, rx in (("name", r'config/name="([^"]*)"'), ("main_scene", r'run/main_scene="([^"]*)"')):
        m = re.search(rx, text)
        if m:
            data[key] = m.group(1)
    data["input_actions"] = re.findall(r"^((?:debug|cheat)\w*)=\{", text, re.M)
    return "godot", data


def _toml_name_version(path, text):
    data = {}
    for key in ("name", "version"):
        m = re.search(rf'^\s*{key}\s*=\s*"([^"]*)"', text, re.M)
        if m:
            data[key] = m.group(1)
    return path.name, data


def detect_manifests(root, files):
    found = []
    for p in files:
        name, text = p.name, None
        try:
            if name in ("manifest.json", "fabric.mod.json", "package.json"):
                text = read(p)
                res = _json_manifest(p, text)
            elif name == "About.xml" and p.parent.name == "About":
                res = _about_xml(read(p))
            elif name in ("mods.toml", "neoforge.mods.toml"):
                res = ("neoforge" if name.startswith("neoforge") else "forge"), _toml_mod(read(p))
            elif name == "project.godot":
                res = _godot_project(read(p))
            elif name in ("pyproject.toml", "Cargo.toml"):
                res = _toml_name_version(p, read(p))
            elif p.suffix in (".uproject", ".uplugin"):
                data = json.loads(read(p))
                res = "unreal", {k: data.get(k) for k in ("EngineAssociation", "FriendlyName", "VersionName")}
            elif p.suffix == ".cs":
                res = _cs_attributes(read(p))
            else:
                continue
        except (ValueError, OSError):
            continue
        if res:
            found.append({"file": rel(p, root), "kind": res[0], "data": res[1]})
    return found


def _cs_attributes(text):
    m = BEPINEX.search(text)
    if m:
        return "bepinex", {"guid": m.group(1), "name": m.group(2), "version": m.group(3),
                           "dependencies": BEPINEX_DEP.findall(text)}
    m = MELON.search(text)
    if m:
        return "melonloader", {"name": m.group(1), "version": m.group(2), "author": m.group(3)}
    return None


def classify(root, files, manifests):
    kinds = {m["kind"] for m in manifests}
    exts = {p.suffix.lower() for p in files}
    for loader in ("bepinex", "melonloader", "smapi", "rimworld", "fabric", "neoforge", "forge"):
        if loader in kinds:
            return "mod", loader
    if exts & {".esp", ".esm", ".esl"} or (exts & {".psc"}):
        return "mod", "skse"
    if "godot" in kinds:
        return "game", "godot"
    if "unreal" in kinds:
        return "game", "unreal"
    if (root / "ProjectSettings" / "ProjectVersion.txt").exists():
        return "game", "unity"
    return "app", "none"


# ------------------------------------------------------- source and docs

def _is_comment(line):
    s = line.strip()
    return s.startswith(("//", "#", "*", "/*", "--"))


def scan_source(root, files):
    out = {k: [] for k in ("log_calls", "strings", "config_keys", "debug_commands")}
    for p in files:
        if p.suffix.lower() not in SOURCE_EXT:
            continue
        for n, line in enumerate(read(p).splitlines(), 1):
            where = {"file": rel(p, root), "line": n}
            _scan_line(line, where, out)
    return out


def _scan_line(line, where, out):
    if _is_comment(line):
        return
    log = LOG_CALL.search(line)
    lit = LITERAL.search(line[log.end():]) if log else None
    if lit:
        out["log_calls"].append({**where, "text": lit.group(1)})
    elif not log:
        for m in LITERAL.finditer(line):
            s = m.group(1)
            if 8 <= len(s) <= 120 and TWO_WORDS.search(s) and not s.startswith(("/", "http")):
                out["strings"].append({**where, "text": s})
    for rx in CONFIG_PATTERNS:
        m = rx.search(line)
        if m:
            out["config_keys"].append({**where, "key": "/".join(m.groups()[:2]) if rx is CONFIG_PATTERNS[0] else m.group(1),
                                       "default": m.group(3).strip() if rx is CONFIG_PATTERNS[0] else None})
    for via, rx in DEBUG_PATTERNS:
        m = rx.search(line)
        if m:
            out["debug_commands"].append({**where, "command": m.group(1), "via": via})


def scan_config_files(root, files):
    keys = []
    for p in files:
        if p.suffix.lower() in (".cfg", ".ini"):
            section = ""
            for n, line in enumerate(read(p).splitlines(), 1):
                s = line.strip()
                sm = re.match(r"^\[(.+)\]$", s)
                if sm:
                    section = sm.group(1)
                elif "=" in s and not s.startswith(("#", ";")):
                    k, v = s.split("=", 1)
                    keys.append({"file": rel(p, root), "line": n,
                                 "key": f"{section}/{k.strip()}" if section else k.strip(),
                                 "default": v.strip()})
        elif p.suffix.lower() == ".json" and re.match(r"(config|settings)", p.name, re.I):
            try:
                data = json.loads(read(p))
            except ValueError:
                continue
            if isinstance(data, dict):
                keys += [{"file": rel(p, root), "line": 0, "key": k, "default": json.dumps(v)}
                         for k, v in data.items()]
    return keys


def scan_localization(root, files):
    strings = []
    for p in files:
        in_loc = LOC_DIRS & {part.lower() for part in p.relative_to(root).parts[:-1]}
        if not (in_loc or re.match(r"en([_-][a-z]+)?\.", p.name, re.I)):
            continue
        if p.suffix == ".json":
            try:
                data = json.loads(read(p))
            except ValueError:
                continue
            pairs = [(k, v) for k, v in data.items() if isinstance(v, str)] if isinstance(data, dict) else []
        elif p.suffix in (".csv", ".lang", ".properties"):
            pairs = []
            for line in read(p).splitlines():
                parts = re.split(r"[,=]", line, maxsplit=1)
                if len(parts) == 2:
                    pairs.append((parts[0].strip(), parts[1].strip().strip('"')))
        else:
            continue
        strings += [{"file": rel(p, root), "line": 0, "key": k, "text": v} for k, v in pairs]
    return strings


def scan_docs(root, files):
    docs = [p for p in files if p.suffix.lower() in DOC_EXT
            and not p.name.upper().startswith(("PLAYTEST", "LICENSE"))]
    docs.sort(key=lambda p: (not p.name.lower().startswith("readme"), rel(p, root)))
    featured, fallback = [], []
    for p in docs:
        section = ""
        for n, line in enumerate(read(p).splitlines(), 1):
            h = re.match(r"^#{1,6}\s+(.*)", line)
            if h:
                section = h.group(1).strip()
                continue
            b = re.match(r"^\s*(?:[-*+]|\d+\.)\s+(?:\[( |x)\]\s+)?(.+)$", line)
            if b:
                item = {"file": rel(p, root), "line": n, "section": section, "text": b.group(2).strip()}
                fallback.append(item)
                if FEATURE_HEADS.search(section):
                    featured.append(item)
    return featured or fallback[:CAP["features"]]


def recent_commits(root, limit):
    if not (root / ".git").exists():
        return []
    try:
        res = subprocess.run(
            ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "log.showSignature=false",
             "-c", "gpg.program=false", "-c", "core.pager=cat",
             "-C", str(root), "log", "--no-show-signature", f"-n{limit}", "--pretty=format:%h\t%ad\t%s", "--date=short"],
            capture_output=True, text=True, timeout=10, check=True)
    except (OSError, subprocess.SubprocessError):
        return []
    rows = [ln.split("\t", 2) for ln in res.stdout.splitlines()]
    return [{"hash": r[0], "date": r[1], "subject": r[2]} for r in rows if len(r) == 3]


# -------------------------------------------------------------- top level

def scaffold(folder, max_commits=15):
    root = Path(folder).resolve()
    if not root.is_dir():
        raise ValueError(f"not a folder: {folder}")
    files = walk(root)
    manifests = detect_manifests(root, files)
    kind, loader = classify(root, files, manifests)
    src = scan_source(root, files)
    config = src["config_keys"] + scan_config_files(root, files)
    strings = scan_localization(root, files) + src["strings"]
    facts = {
        "project": root.name,
        "kind": kind,
        "loader": loader,
        "template": f"PLAYTEST-{kind}.md",
        "existing_playtest": (root / "PLAYTEST.md").exists(),
        "manifests": manifests,
        "debug_commands": src["debug_commands"],
        "config_keys": config,
        "user_visible_strings": strings,
        "log_calls": src["log_calls"],
        "load_line_candidates": [c for c in src["log_calls"] if LOAD_HINT.search(c["text"])],
        "features_from_docs": scan_docs(root, files),
        "recent_commits": recent_commits(root, max_commits),
        "known_log_locations": KNOWN_LOGS.get(loader, []),
    }
    for key, cap in CAP.items():
        name = {"strings": "user_visible_strings", "features": "features_from_docs"}.get(key, key)
        facts[name] = facts[name][:cap]
    return facts


def render_markdown(facts):
    lines = [f"# Facts for {facts['project']}", "",
             f"- Kind: {facts['kind']} (loader: {facts['loader']}); template: assets/{facts['template']}",
             f"- Existing PLAYTEST.md: {'yes, read it first' if facts['existing_playtest'] else 'no'}"]
    sections = (
        ("Manifests", "manifests", lambda m: f"{m['file']} [{m['kind']}] {json.dumps(m['data'])}"),
        ("Debug commands", "debug_commands", lambda d: f"`{d['command']}` ({d['via']}) {d['file']}:{d['line']}"),
        ("Config keys", "config_keys", lambda c: f"`{c['key']}` default {c['default']} ({c['file']}:{c['line']})"),
        ("Load line candidates (from source)", "load_line_candidates", lambda c: f"`{c['text']}` {c['file']}:{c['line']}"),
        ("Log calls (from source)", "log_calls", lambda c: f"`{c['text']}` {c['file']}:{c['line']}"),
        ("User-visible strings", "user_visible_strings", lambda s: f"\"{s['text']}\" {s['file']}:{s['line']}"),
        ("Features from docs", "features_from_docs", lambda f: f"{f['text']} ({f['file']}:{f['line']})"),
        ("Recent commits", "recent_commits", lambda c: f"{c['hash']} {c['date']} {c['subject']}"),
        ("Known log locations (verify on the machine)", "known_log_locations", str),
    )
    for title, key, fmt in sections:
        if facts[key]:
            lines += ["", f"## {title}"] + [f"- {fmt(x)}" for x in facts[key]]
    return "\n".join(lines) + "\n"
