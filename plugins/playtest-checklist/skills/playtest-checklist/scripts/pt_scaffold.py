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
             "venv", ".gradle", "target", ".idea", ".vs", "fixtures",
             "worktrees", "TestResults", "packages"}
SOURCE_EXT = {".cs", ".gd", ".cpp", ".h", ".java", ".kt", ".py", ".js", ".ts", ".lua",
              ".rs", ".go", ".psc", ".sp", ".c"}
DOC_EXT = {".md", ".txt", ".rst"}
BUILD_FILES = {"build.ps1", "build.cmd", "build.bat", "build.sh", "makefile", "install.ps1"}
MAX_FILE_BYTES = 1_000_000
MAX_FILES = 3000
CAP = {"log_calls": 80, "strings": 150, "config_keys": 60, "debug_commands": 40, "features": 60,
       "data_locations": 30}
PER_FILE_STRINGS = 12  # one big catalogue must not use up the whole string budget

LOG_CALL = re.compile(
    r"(?:\b(?:Logger|logger|LOGGER|Log|MelonLogger|Monitor|Debug|logging|console|Trace)\.\w+"
    r"|\b(?:print|printerr|print_debug|push_error|push_warning|UE_LOG|LogInfo|LogWarning|LogError))"
    r"\s*\(")
LITERAL = re.compile(r'"((?:[^"\\\n]|\\.)*)"')
TWO_WORDS = re.compile(r"[A-Za-z]{2,}\s+[A-Za-z]{2,}")
LOAD_HINT = re.compile(r"load|init|ready|enabl|start|version|patch", re.I)
CONFIG_PATTERNS = (
    re.compile(r'Config\.Bind(?:<[^>]+>)?\(\s*"([^"]*)"\s*,\s*"([^"]*)"\s*,\s*([^,)]+)'),
    re.compile(r'\.(?:define|defineInRange|comment)\w*\(\s*"([^"]+)"'),
    re.compile(r'get_setting\(\s*"([^"]+)"'),
    # Loaders with a config object: config.Define("key", default, section, () => L("label_key"))
    re.compile(r'\.Define\w*(?:<[^>]+>)?\(\s*"([^"]+)"\s*,\s*([^,()]+)'),
    # Settings classes saved as JSON or XML: [DataMember(Name = "key")], [JsonProperty("key")]
    re.compile(r'\[(?:DataMember\(\s*Name\s*=|JsonProperty\(|JsonPropertyName\(|XmlElement\()\s*"([^"]+)"'),
)
LABEL_KEY = re.compile(r'\bL\(\s*"([^"]+)"')
DEBUG_CALL = re.compile(r'\bAddDebugFunction\w*\s*\(')
DEBUG_PATTERNS = (
    ("command attribute", re.compile(r'\[(?:ConsoleCommand|Command|RegisterCommand)\w*\(\s*"([^"]+)"')),
    ("command registration", re.compile(r'(?:register|Register|add_command|AddCommand)\w*\(\s*"([^"]+)"')),
    ("SMAPI command", re.compile(r'ConsoleCommands\.Add\(\s*"([^"]+)"')),
    ("brigadier command", re.compile(r'\bliteral\(\s*"([^"]+)"')),
    ("input action", re.compile(r'is_action\w*\(\s*"((?:debug|cheat)\w*)"')),
)
# Text a person reads in WPF/WinForms/Unity code: menu headers, message boxes, tray tips.
UI_CALL = re.compile(
    r'(?:\b(?:Header|Title|Content|Text|ToolTip|ToolTipText|Caption|Label|Description)\s*=\s*'
    r'|\b(?:MenuItem|ToolStripMenuItem|ToolStripButton|Button|Label|TextBlock|MessageBox\.Show|'
    r'ShowTip|ShowProblem|ShowBalloonTip|AddChoice|AddNightLog|Notify|Toast|ShowMessage)\s*\(\s*)'
    r'"((?:[^"\\\n]|\\.)*)"')
XAML_ATTR = re.compile(
    r'\b(Title|Content|Text|Header|ToolTip|Label|Watermark|PlaceholderText|Description|Caption|'
    r'AutomationProperties\.Name)\s*=\s*"([^"{][^"]*)"')
# Files and registry values an app reads or writes: the data a persistence check must inspect.
DATA_LOCATION = re.compile(
    r'"([^"\n]*(?:%[A-Za-z]+%|AppData|ProgramData|\\SOFTWARE\\|\bSOFTWARE/)[^"\n]*)"'
    r'|"([\w\-. ]+\.(?:json|ini|cfg|db|sqlite|log|xml|dat|sav|save|es3))"')
FEATURE_HEADS = re.compile(
    r"feature|what it does|highlights|changes|added|usage|how to play|gameplay|"
    r"roadmap|todo|controls|commands|changelog", re.I)
LOC_DIRS = {"loc", "lang", "i18n", "translations", "locale", "localization", "localisation", "languages"}
BEPINEX = re.compile(r'\[BepInPlugin\(\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*"([^"]+)"')
BEPINEX_DEP = re.compile(r'\[BepInDependency\(\s*"([^"]+)"')
MELON = re.compile(r'MelonInfo\(\s*typeof\(\w+\)\s*,\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*"([^"]+)"')
# Mod loaders that need no attribute: the entry class implements an interface.
CS_ENTRY_MARKERS = (
    ("imod", re.compile(r'\bclass\s+(\w+)\s*:[^{;]*\bIMod\b')),
    ("iusermod", re.compile(r'\bclass\s+(\w+)\s*:[^{;]*\bIUserMod\b')),
    ("modapi", re.compile(r'\bclass\s+(\w+)\s*:[^{;]*\bIModApi\b')),
    ("ksp", re.compile(r'\[KSPAddon\(')),
    ("bepinex", re.compile(r'\bclass\s+(\w+)\s*:[^{;]*\bBaseUnityPlugin\b')),
    ("melonloader", re.compile(r'\bclass\s+(\w+)\s*:[^{;]*\bMelonMod\b')),
)

MOD_LOADERS = ("bepinex", "melonloader", "imod", "iusermod", "modapi", "ksp", "smapi", "rimworld",
               "fabric", "neoforge", "forge")
KNOWN_LOGS = {
    "bepinex": ["BepInEx/LogOutput.log (game folder)", "Player.log (Unity)"],
    "melonloader": ["MelonLoader/Latest.log (game folder)"],
    "imod": ["Player.log under the game's LocalLow folder (the loader prints its own load lines "
             "there; copy them from a real log)"],
    "iusermod": ["output_log.txt or Player.log under the game's folder"],
    "modapi": ["output_log_*.txt under the game's _Data folder"],
    "ksp": ["KSP.log in the game folder"],
    "forge": ["logs/latest.log", "logs/debug.log"],
    "neoforge": ["logs/latest.log", "logs/debug.log"],
    "fabric": ["logs/latest.log"],
    "smapi": ["%APPDATA%/StardewValley/ErrorLogs/SMAPI-latest.txt"],
    "rimworld": ["Player.log under the game's LocalLow folder"],
    "skse": ["SKSE plugin logs and Papyrus logs under Documents/My Games"],
    "godot": ["user://logs/godot.log (if file logging is enabled)"],
    "unreal": ["<Project>/Saved/Logs/<Project>.log"],
    "unity": ["Player.log under the game's LocalLow folder"],
    "wpf": ["Often no log file: check the data_locations below, and Windows Event Viewer > "
            "Windows Logs > Application for crashes"],
    "winforms": ["Often no log file: check the data_locations below, and Windows Event Viewer > "
                 "Windows Logs > Application for crashes"],
    "dotnet": ["Console output or a file the app writes (see data_locations); crashes show in "
               "Windows Event Viewer > Application"],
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
        # Dot folders hold tool state and, under .claude/worktrees, whole duplicate checkouts.
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")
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


def _safe_xml(text):
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        return None  # refuse entity tricks in untrusted project files
    try:
        return ET.fromstring(text.lstrip("﻿"))
    except ET.ParseError:
        return None


def _about_xml(text):
    root = _safe_xml(text)
    if root is None:
        return None
    data = {tag: (root.findtext(tag) or "").strip() for tag in ("name", "packageId", "author")}
    data["supportedVersions"] = [li.text for li in root.findall("./supportedVersions/li")]
    return "rimworld", data


def _mod_manifest_xml(text):
    """A <Manifest> with ID and ModVersion: the package manifest of a game's own mod loader."""
    root = _safe_xml(text)
    if root is None or root.tag != "Manifest" or root.find("ModVersion") is None:
        return None
    one = lambda tag: (root.findtext(tag) or "").strip()  # noqa: E731
    return "imod", {
        "id": one("ID"), "name": one("Name"), "author": one("Author"), "version": one("ModVersion"),
        "gameVersions": [v.text for v in root.findall("./GameVersions/Version")],
        "prerequisites": [(e.text or "").strip() for e in root.findall("./Prerequisites/*")],
        "assemblies": [(e.text or "").strip() for e in root.findall("./Assemblies/Assembly")],
        "capabilities": [(e.text or "").strip() for e in root.findall("./Capabilities/*")],
    }


def _csproj(text):
    root = _safe_xml(text)
    if root is None:
        return None
    props = {}
    for group in root.iter("PropertyGroup"):
        for child in group:
            if child.text and child.tag not in props:
                props[child.tag] = child.text.strip()
    flag = lambda k: props.get(k, "").lower() == "true"  # noqa: E731
    return "dotnet", {
        "assembly": props.get("AssemblyName"), "version": props.get("Version") or props.get("ModVersion"),
        "product": props.get("Product"), "target": props.get("TargetFramework") or props.get("TargetFrameworks"),
        "output": props.get("OutputType"), "wpf": flag("UseWPF"), "winforms": flag("UseWindowsForms"),
        "startup": props.get("StartupObject"),
    }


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


def _file_manifest(p):
    """Return (kind, data) for one file, or None."""
    name = p.name
    if name in ("manifest.json", "fabric.mod.json", "package.json"):
        return _json_manifest(p, read(p))
    if name == "About.xml" and p.parent.name == "About":
        return _about_xml(read(p))
    if name.lower() == "manifest.xml":
        return _mod_manifest_xml(read(p))
    if name in ("mods.toml", "neoforge.mods.toml"):
        return ("neoforge" if name.startswith("neoforge") else "forge"), _toml_mod(read(p))
    if name == "project.godot":
        return _godot_project(read(p))
    if name in ("pyproject.toml", "Cargo.toml"):
        return _toml_name_version(p, read(p))
    if p.suffix == ".csproj":
        return _csproj(read(p))
    if p.suffix in (".uproject", ".uplugin"):
        data = json.loads(read(p))
        return "unreal", {k: data.get(k) for k in ("EngineAssociation", "FriendlyName", "VersionName")}
    if p.suffix == ".cs":
        return _cs_attributes(read(p))
    return None


def detect_manifests(root, files):
    found, seen = [], {}
    for p in files:
        try:
            res = _file_manifest(p)
        except (ValueError, OSError):
            continue
        if not res:
            continue
        key = (res[0], json.dumps(res[1], sort_keys=True, default=str))
        if key in seen:  # the same manifest copied into a package folder
            seen[key].setdefault("also_in", []).append(rel(p, root))
            continue
        entry = {"file": rel(p, root), "kind": res[0], "data": res[1]}
        seen[key] = entry
        found.append(entry)
    return found


def _cs_attributes(text):
    m = BEPINEX.search(text)
    if m:
        return "bepinex", {"guid": m.group(1), "name": m.group(2), "version": m.group(3),
                           "dependencies": BEPINEX_DEP.findall(text)}
    m = MELON.search(text)
    if m:
        return "melonloader", {"name": m.group(1), "version": m.group(2), "author": m.group(3)}
    for kind, rx in CS_ENTRY_MARKERS:
        m = rx.search(text)
        if m:
            return kind, {"entry_class": m.group(1) if m.groups() else None}
    return None


def classify(root, files, manifests):
    kinds = {m["kind"] for m in manifests}
    exts = {p.suffix.lower() for p in files}
    for loader in MOD_LOADERS:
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
    projects = [m["data"] for m in manifests if m["kind"] == "dotnet"]
    if any(d.get("wpf") for d in projects) or ".xaml" in exts:
        return "app", "wpf"
    if any(d.get("winforms") for d in projects):
        return "app", "winforms"
    if projects:
        return "app", "dotnet"
    return "app", "none"


# ------------------------------------------------------- source and docs

def _is_comment(line):
    s = line.strip()
    return s.startswith(("//", "#", "*", "/*", "--"))


def _split_args(text):
    """Split call arguments at top-level commas; stops at the closing parenthesis."""
    parts, depth, cur, quote, i = [], 0, [], False, 0
    while i < len(text):
        ch = text[i]
        if quote:
            cur.append(ch)
            if ch == "\\" and i + 1 < len(text):
                cur.append(text[i + 1])
                i += 1
            elif ch == '"':
                quote = False
        elif ch == '"':
            quote = True
            cur.append(ch)
        elif ch in "([{":
            depth += 1
            cur.append(ch)
        elif ch in ")]}":
            if depth == 0:
                break
            depth -= 1
            cur.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
        i += 1
    parts.append("".join(cur))
    return parts


def joined_text(rest):
    """Text of the first string in `rest`, following + concatenation. Other parts become {…}."""
    m = LITERAL.search(rest)
    if not m:
        return None
    out, pos = [m.group(1)], m.end()
    while True:
        tail = rest[pos:]
        plus = re.match(r"\s*\+\s*", tail)
        if not plus:
            break
        pos += plus.end()
        lit = LITERAL.match(rest, pos)
        if lit:
            out.append(lit.group(1))
            pos = lit.end()
            continue
        # An expression: skip to the next top-level + , or ) and show it as a placeholder.
        depth, i = 0, pos
        while i < len(rest):
            ch = rest[i]
            if ch in "([{":
                depth += 1
            elif ch in ")]}":
                if depth == 0:
                    break
                depth -= 1
            elif ch in "+," and depth == 0:
                break
            i += 1
        if i == pos:
            break
        out.append("{…}")
        pos = i
    return "".join(out)


def scan_source(root, files):
    out = {k: [] for k in ("log_calls", "strings", "ui_strings", "config_keys", "debug_commands",
                           "data_locations")}
    has_cs = any(p.suffix.lower() == ".cs" for p in files)
    for p in files:
        if p.suffix.lower() not in SOURCE_EXT:
            continue
        if has_cs and p.suffix.lower() == ".py":
            continue  # build and art tooling next to a C# project, not part of what runs
        for n, line in enumerate(read(p).splitlines(), 1):
            where = {"file": rel(p, root), "line": n}
            _scan_line(line, where, out)
    return out


def _scan_line(line, where, out):
    if _is_comment(line):
        return
    log = LOG_CALL.search(line)
    text = joined_text(line[log.end():]) if log else None
    if text is not None:
        out["log_calls"].append({**where, "text": text})
    elif not log:
        _scan_strings(line, where, out)
    for rx in CONFIG_PATTERNS:
        m = rx.search(line)
        if m:
            out["config_keys"].append(_config_entry(rx, m, line, where))
    _scan_debug(line, where, out)


NON_SHIPPED_DIRS = {"tests", "test", "tools", "balance", "art", "mockups"}


def _scan_strings(line, where, out):
    parts = set(where["file"].lower().split("/")[:-1])
    if parts & NON_SHIPPED_DIRS or "Guard(" in line:
        return  # test data, tooling and internal guard labels are not what a player reads
    ui = UI_CALL.search(line)
    if ui and ui.group(1).strip():
        out["ui_strings"].append({**where, "text": ui.group(1)})
    else:
        for m in LITERAL.finditer(line):
            s = m.group(1)
            if 8 <= len(s) <= 120 and TWO_WORDS.search(s) and not s.startswith(("/", "http")):
                out["strings"].append({**where, "text": s})
    for m in DATA_LOCATION.finditer(line):
        out["data_locations"].append({**where, "text": m.group(1) or m.group(2)})


def _config_entry(rx, m, line, where):
    first = rx is CONFIG_PATTERNS[0]
    entry = {**where, "key": "/".join(m.groups()[:2]) if first else m.group(1),
             "default": m.group(3).strip() if first else None}
    if rx is CONFIG_PATTERNS[3]:
        entry["default"] = m.group(2).strip()
        label = LABEL_KEY.search(line)
        entry["label_key"] = label.group(1) if label else None
    return entry


def _scan_debug(line, where, out):
    call = DEBUG_CALL.search(line)
    if call:
        # AddDebugFunction(id, category, "label", action): the label is the last literal before the action.
        args = _split_args(line[call.end():])
        labels = [m.group(1) for a in args for m in [re.fullmatch(r'\s*"((?:[^"\\]|\\.)*)"\s*', a)] if m]
        if labels:
            out["debug_commands"].append({**where, "command": labels[-1], "via": "debug button"})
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


def _is_other_language(name, siblings):
    """A de.csv or fr_FR.json beside an en file adds nothing to an English test plan."""
    if re.match(r"en([_-][A-Za-z]+)?\.", name, re.I):
        return False
    return bool(re.match(r"[a-z]{2}([_-][A-Za-z]+)?\.", name, re.I)) and any(
        re.match(r"en([_-][A-Za-z]+)?\.", s, re.I) for s in siblings)


def _json_line(lines, key):
    needle = f'"{key}"'
    return next((n for n, ln in enumerate(lines, 1) if needle in ln), 0)


def scan_localization(root, files):
    strings = []
    names_by_dir = {}
    for p in files:
        names_by_dir.setdefault(p.parent, []).append(p.name)
    for p in files:
        in_loc = LOC_DIRS & {part.lower() for part in p.relative_to(root).parts[:-1]}
        if not (in_loc or re.match(r"en([_-][a-z]+)?\.", p.name, re.I)):
            continue
        if _is_other_language(p.name, names_by_dir[p.parent]):
            continue
        strings += _loc_pairs(root, p)
    return strings


def _loc_pairs(root, p):
    text, name = read(p), rel(p, root)
    lines = text.splitlines()
    if p.suffix == ".json":
        try:
            data = json.loads(text)
        except ValueError:
            return []
        items = data.items() if isinstance(data, dict) else []
        return [{"file": name, "line": _json_line(lines, k), "key": k, "text": v}
                for k, v in items if isinstance(v, str)]
    if p.suffix == ".resx":
        root_el = _safe_xml(text)
        if root_el is None:
            return []
        return [{"file": name, "line": 0, "key": d.get("name"), "text": (d.findtext("value") or "").strip()}
                for d in root_el.findall("data") if d.findtext("value")]
    if p.suffix in (".csv", ".lang", ".properties"):
        pairs = []
        for n, line in enumerate(lines, 1):
            if line.lstrip().startswith(("#", ";", "//")):
                continue
            parts = re.split(r"[,=]", line, maxsplit=1)
            if len(parts) == 2:
                pairs.append({"file": name, "line": n, "key": parts[0].strip(),
                              "text": parts[1].strip().strip('"')})
        return pairs
    return []


def scan_markup(root, files):
    """Strings and screens from XAML. Returns (strings, screens)."""
    strings, screens = [], []
    for p in files:
        if p.suffix.lower() != ".xaml":
            continue
        name = rel(p, root)
        text = read(p)
        for n, line in enumerate(text.splitlines(), 1):
            for m in XAML_ATTR.finditer(line):
                strings.append({"file": name, "line": n, "key": m.group(1), "text": m.group(2)})
        cls = re.search(r'x:Class="([^"]+)"', text)
        if cls and re.search(r"<(?:Window|Page|UserControl|NavigationWindow)\b", text):
            title = re.search(r'<Window\b[^>]*?\bTitle="([^"]*)"', text, re.S)
            screens.append({"file": name, "class": cls.group(1), "title": title.group(1) if title else None})
    return strings, screens


def _dedupe(items, keys):
    seen, out = set(), []
    for item in items:
        sig = tuple(item.get(k) for k in keys)
        if sig not in seen:
            seen.add(sig)
            out.append(item)
    return out


def _spread(items, per_file, cap):
    """Take items in order, at most per_file from each file, up to cap. Returns (kept, total)."""
    counts, kept = {}, []
    for item in items:
        n = counts.get(item["file"], 0)
        if n < per_file and len(kept) < cap:
            kept.append(item)
            counts[item["file"]] = n + 1
    return kept, len(items)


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
    return _dedupe(featured or fallback, ("text",))[:CAP["features"]]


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

def _resolve_labels(config, loc_strings):
    """Attach the on-screen option name when a config entry names its localization key."""
    by_key = {s["key"]: s["text"] for s in loc_strings if s.get("key")}
    for c in config:
        key = c.pop("label_key", None)
        if key and key in by_key:
            c["label"] = by_key[key]


def scaffold(folder, max_commits=15):
    root = Path(folder).resolve()
    if not root.is_dir():
        raise ValueError(f"not a folder: {folder}")
    files = walk(root)
    manifests = detect_manifests(root, files)
    kind, loader = classify(root, files, manifests)
    src = scan_source(root, files)
    loc = _dedupe(scan_localization(root, files), ("key", "text"))
    xaml_strings, screens = scan_markup(root, files)
    config = _dedupe(src["config_keys"] + scan_config_files(root, files), ("file", "key", "default"))
    _resolve_labels(config, loc)
    strings = _dedupe(src["ui_strings"] + xaml_strings + loc + src["strings"], ("text",))
    strings, strings_total = _spread(strings, PER_FILE_STRINGS * 4 if loc else PER_FILE_STRINGS,
                                     CAP["strings"])
    facts = {
        "project": root.name,
        "kind": kind,
        "loader": loader,
        "template": f"PLAYTEST-{kind}.md",
        "existing_playtest": (root / "PLAYTEST.md").exists(),
        "manifests": manifests,
        "screens": screens,
        "debug_commands": _dedupe(src["debug_commands"], ("command",)),
        "config_keys": config,
        "user_visible_strings": strings,
        "log_calls": _dedupe(src["log_calls"], ("text",)),
        "load_line_candidates": [c for c in src["log_calls"] if LOAD_HINT.search(c["text"])],
        "data_locations": _dedupe(src["data_locations"], ("text",)),
        "build_files": [rel(p, root) for p in files if p.name.lower() in BUILD_FILES],
        "features_from_docs": scan_docs(root, files),
        "recent_commits": recent_commits(root, max_commits),
        "known_log_locations": KNOWN_LOGS.get(loader, []),
        "truncated": {},
    }
    if strings_total > len(strings):
        facts["truncated"]["user_visible_strings"] = strings_total
    for key, cap in CAP.items():
        name = {"strings": "user_visible_strings", "features": "features_from_docs"}.get(key, key)
        if len(facts[name]) > cap:
            facts["truncated"][name] = len(facts[name])
        facts[name] = facts[name][:cap]
    return facts


def render_markdown(facts):
    lines = [f"# Facts for {facts['project']}", "",
             f"- Kind: {facts['kind']} (loader: {facts['loader']}); template: assets/{facts['template']}",
             f"- Existing PLAYTEST.md: {'yes, read it first' if facts['existing_playtest'] else 'no'}"]

    def config_line(c):
        label = f" shown as \"{c['label']}\"" if c.get("label") else ""
        default = f" default {c['default']}" if c.get("default") is not None else ""
        return f"`{c['key']}`{default}{label} ({c['file']}:{c['line']})"

    sections = (
        ("Manifests", "manifests", lambda m: f"{m['file']} [{m['kind']}] {json.dumps(m['data'])}"
         + (f" (also in {', '.join(m['also_in'])})" if m.get("also_in") else "")),
        ("Screens and windows", "screens", lambda s: f"{s['class']} title {s['title']!r} ({s['file']})"),
        ("Debug commands", "debug_commands", lambda d: f"`{d['command']}` ({d['via']}) {d['file']}:{d['line']}"),
        ("Config keys", "config_keys", config_line),
        ("Load line candidates (from source)", "load_line_candidates", lambda c: f"`{c['text']}` {c['file']}:{c['line']}"),
        ("Log calls (from source; {…} marks a joined variable)", "log_calls", lambda c: f"`{c['text']}` {c['file']}:{c['line']}"),
        ("Files and registry values the app touches", "data_locations", lambda d: f"`{d['text']}` {d['file']}:{d['line']}"),
        ("User-visible strings", "user_visible_strings",
         lambda s: (f"[{s['key']}] " if s.get("key") else "") + f"\"{s['text']}\" {s['file']}:{s['line']}"),
        ("Features from docs", "features_from_docs", lambda f: f"{f['text']} ({f['file']}:{f['line']})"),
        ("Build and install scripts", "build_files", str),
        ("Recent commits", "recent_commits", lambda c: f"{c['hash']} {c['date']} {c['subject']}"),
        ("Known log locations (verify on the machine)", "known_log_locations", str),
    )
    for title, key, fmt in sections:
        if facts[key]:
            lines += ["", f"## {title}"] + [f"- {fmt(x)}" for x in facts[key]]
    for name, total in facts.get("truncated", {}).items():
        lines.append(f"- NOTE: {name} shows {len(facts[name])} of {total}; grep the project for the rest")
    return "\n".join(lines) + "\n"
