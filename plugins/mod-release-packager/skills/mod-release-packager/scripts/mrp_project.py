"""Detect mod type and manifests; locate every place a version number lives."""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

import mrp_files

SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?$")
STRICT_RE = re.compile(r"^\d+\.\d+\.\d+$")
MAX_MANIFEST_DEPTH = 3
MAX_MC_DEPTH = 5
MAX_SOURCE = 1_000_000

KINDS = ["thunderstore", "smapi", "fabric", "forge", "neoforge", "workshop",
         "bepinex", "melonloader", "imod", "nexus", "generic"]


@dataclass
class Target:
    kind: str
    base: Path
    manifest: Path = None
    data: dict = field(default_factory=dict)
    parse_error: str = ""

    @property
    def name(self):
        d = self.data
        return str(d.get("name") or d.get("Name") or d.get("displayName") or d.get("title")
                   or d.get("id") or self.base.name)

    @property
    def version(self):
        d = self.data
        v = d.get("version_number") or d.get("Version") or d.get("version")
        return str(v) if v is not None else ""


@dataclass
class VersionLoc:
    path: Path
    label: str
    version: str
    regex: object
    first_only: bool = False


@dataclass
class Project:
    root: Path
    targets: list
    files: list
    junk_dirs: list
    csprojs: list = field(default_factory=list)
    extra_manifests: list = field(default_factory=list)

    def target(self, kind):
        return next((t for t in self.targets if t.kind == kind), None)

    @property
    def primary(self):
        for k in ("thunderstore", "smapi", "fabric", "neoforge", "forge", "workshop",
                  "bepinex", "melonloader", "imod"):
            t = self.target(k)
            if t:
                return t
        return self.targets[-1]


def load_json_lenient(text):
    """Return (data, note). SMAPI accepts comments and trailing commas; strict JSON does not."""
    text = text.lstrip("\ufeff")
    try:
        return json.loads(text), ""
    except json.JSONDecodeError as strict_err:
        cleaned = _strip_json_extras(text)
        try:
            return json.loads(cleaned), "uses comments or trailing commas"
        except json.JSONDecodeError:
            raise ValueError(f"invalid JSON: {strict_err}") from None


def _strip_json_extras(text):
    out, i, n, in_str = [], 0, len(text), False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 1
            elif c == '"':
                in_str = False
        elif c == '"':
            in_str = True
            out.append(c)
        elif text.startswith("//", i):
            while i < n and text[i] != "\n":
                i += 1
            continue
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j == -1 else j + 2
            continue
        else:
            out.append(c)
        i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def parse_toml_min(text):
    """Tiny TOML reader: {section: {key: str}}; [[mods]] sections keep the first table."""
    result, section = {"": {}}, ""
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r"^\[\[?([^\]]+)\]\]?$", line)
        if m:
            section = m.group(1).strip()
            result.setdefault(section, {})
            continue
        kv = re.match(r'^([A-Za-z0-9_.-]+)\s*=\s*(.*)$', line)
        if not kv:
            continue
        val = kv.group(2).strip()
        q = re.match(r'^"((?:[^"\\]|\\.)*)"|^\'([^\']*)\'', val)
        if q:
            val = q.group(1) if q.group(1) is not None else q.group(2)
        else:
            val = re.sub(r"\s+#.*$", "", val).strip()
        result[section].setdefault(kv.group(1), val)
    return result


def parse_vdf_min(text):
    return {m.group(1): m.group(2) for m in re.finditer(r'"(\w+)"\s+"((?:[^"\\]|\\.)*)"', text)}


def _depth(rel):
    return rel.count("/")


def _classify_manifest_json(text):
    if '"version_number"' in text:
        return "thunderstore"
    if any(f'"{k}"' in text for k in ("UniqueID", "EntryDll", "MinimumApiVersion", "ContentPackFor", "UpdateKeys")):
        return "smapi"
    return "imod"


def detect(root):
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError(f"not a folder: {root}")
    files, junk = mrp_files.scan(root)
    found, extras = {}, []
    for rel in sorted(files, key=lambda r: (_depth(r), r)):
        name = rel.rsplit("/", 1)[-1]
        low = name.lower()
        limit = MAX_MC_DEPTH if low.endswith((".mod.json", "mods.toml")) else MAX_MANIFEST_DEPTH
        if _depth(rel) > limit:
            continue
        path = root / rel
        kind = None
        if name == "manifest.json":
            kind = _classify_manifest_json(mrp_files.read_text(path))
        elif low == "fabric.mod.json":
            kind = "fabric"
        elif low == "neoforge.mods.toml":
            kind = "neoforge"
        elif low == "mods.toml":
            kind = "forge"
        elif low in ("workshop.json", "workshop_item.vdf", "workshop.vdf", "metadata.vdf"):
            kind = "workshop"
        if not kind:
            continue
        if kind in found:
            extras.append(rel)
            continue
        base = path.parent
        if kind in ("forge", "neoforge") and base.name.lower() == "meta-inf":
            base = base.parent
        t = Target(kind, base, path)
        _load_manifest(t)
        found[kind] = t
    if "workshop" not in found:
        for rel in sorted(files, key=lambda r: (_depth(r), r)):
            if re.fullmatch(r"preview\.(png|jpe?g|gif)", rel.rsplit("/", 1)[-1], re.I) and _depth(rel) <= 2:
                found["workshop"] = Target("workshop", (root / rel).parent)
                break
    csprojs = [root / r for r in files if r.lower().endswith(".csproj")]
    _detect_loaders(root, files, csprojs, found)
    targets = list(found.values())
    targets.append(Target("nexus", root))
    if len(targets) == 1:
        targets.append(Target("generic", root))
    return Project(root, targets, files, junk, csprojs, extras)


def _load_manifest(t):
    text = mrp_files.read_text(t.manifest)
    try:
        if t.kind in ("forge", "neoforge"):
            toml = parse_toml_min(text)
            mods = toml.get("mods", {})
            t.data = {**toml.get("", {}), **{"_mods": mods}, "name": mods.get("displayName", ""),
                      "version": mods.get("version", "")}
        elif t.manifest.suffix.lower() == ".vdf":
            t.data = parse_vdf_min(text)
        else:
            data, note = load_json_lenient(text)
            if not isinstance(data, dict):
                raise ValueError("top level must be an object")
            t.data = data
            t.data["_lenient"] = note
    except ValueError as e:
        t.parse_error = str(e)


def _detect_loaders(root, files, csprojs, found):
    texts = []
    for r in files:
        if r.lower().endswith((".cs", ".csproj")) and (root / r).stat().st_size <= MAX_SOURCE:
            texts.append((r, mrp_files.read_text(root / r)))
    blob = "\n".join(t for _, t in texts)
    if re.search(r"\[BepInPlugin\(|BepInEx", blob):
        src = next((r for r, t in texts if "BepInPlugin(" in t), None)
        found["bepinex"] = Target("bepinex", root, root / src if src else None)
    if re.search(r"MelonInfo\(|MelonLoader|MelonMod\b", blob):
        src = next((r for r, t in texts if "MelonInfo(" in t), None)
        found["melonloader"] = Target("melonloader", root, root / src if src else None)


def assembly_name(project):
    for cs in project.csprojs:
        m = re.search(r"<AssemblyName>\s*([^<\s]+)\s*</AssemblyName>", mrp_files.read_text(cs))
        return m.group(1) if m else cs.stem
    return None


# ---------------------------------------------------------------- versions

_J = r'(?P<pre>"(?:version_number|Version|version)"\s*:\s*")(?P<ver>[^"]+)(?P<post>")'
PATTERNS = {
    "json": (re.compile(_J), True),
    "toml": (re.compile(r'(?P<pre>^\s*version\s*=\s*")(?P<ver>\d[^"]*)(?P<post>")', re.M), True),
    "gradle": (re.compile(r"(?P<pre>^\s*(?:mod_version|modVersion|version)\s*=\s*)(?P<ver>\d\S*)(?P<post>[ \t]*$)", re.M), False),
    "csproj": (re.compile(r"(?P<pre><(?P<tag>Version|AssemblyVersion|FileVersion|PackageVersion)>\s*)(?P<ver>[^<\s]+)(?P<post>\s*</(?P=tag)>)"), False),
    "assembly": (re.compile(r'(?P<pre>\[assembly:\s*Assembly(?:File)?Version\(\s*")(?P<ver>[^"]+)(?P<post>")'), False),
    "bepinplugin": (re.compile(r'(?P<pre>BepInPlugin\(\s*[^,()]+,\s*[^,()]+,\s*")(?P<ver>[^"]+)(?P<post>")'), False),
    "melon": (re.compile(r'(?P<pre>MelonInfo\(\s*typeof\([^)]*\)\s*,\s*"[^"]*"\s*,\s*")(?P<ver>[^"]+)(?P<post>")'), False),
    "const": (re.compile(r'(?P<pre>\b(?:const|readonly)\s+string\s+(?:PluginVersion|ModVersion|PLUGIN_VERSION|MOD_VERSION|VERSION|Version)\s*=\s*")(?P<ver>[^"]+)(?P<post>")'), False),
}


def find_version_locations(project):
    locs = []

    def add(path, label, kind):
        rx, first = PATTERNS[kind]
        text = mrp_files.read_text(path)
        matches = list(rx.finditer(text))
        if first:
            matches = matches[:1]
        for m in matches:
            locs.append(VersionLoc(path, label, m.group("ver"), rx, first))

    for t in project.targets:
        if not t.manifest or t.kind in ("workshop",) or t.manifest.suffix in (".cs", ".vdf"):
            continue
        if t.parse_error:
            continue
        kind = "toml" if t.manifest.suffix == ".toml" else "json"
        add(t.manifest, f"{t.kind} manifest", kind)
    for rel in project.files:
        low = rel.lower()
        path = project.root / rel
        if path.stat().st_size > MAX_SOURCE:
            continue
        if low.endswith((".csproj", ".props")):
            add(path, "csproj version", "csproj")
        elif low.endswith("gradle.properties"):
            add(path, "gradle.properties", "gradle")
        elif low.endswith(".cs"):
            for kind, label in (("assembly", "AssemblyVersion"), ("bepinplugin", "BepInPlugin"),
                                ("melon", "MelonInfo"), ("const", "version constant")):
                add(path, label, kind)
    return locs


def norm_version(v):
    v = v.strip().lstrip("vV").split("+", 1)[0]
    if re.fullmatch(r"\d+\.\d+\.\d+\.0", v):
        v = v[:-2]
    return v


def is_placeholder(v):
    return v.startswith(("${", "%")) or "$(" in v


CHANGELOG_NAMES = ["CHANGELOG.md", "changelog.md", "CHANGES.md", "HISTORY.md"]
CL_HEAD_RE = re.compile(r"^##\s*\[?v?(\d+\.\d+\.\d+[0-9A-Za-z.+-]*)\]?", re.M)


def find_changelog(project):
    for rel in project.files:
        if "/" not in rel and rel in CHANGELOG_NAMES:
            return project.root / rel
    for t in project.targets:
        for n in CHANGELOG_NAMES:
            if (t.base / n).is_file():
                return t.base / n
    return None


def changelog_version(path):
    m = CL_HEAD_RE.search(mrp_files.read_text(path))
    return m.group(1) if m else None


def find_readme(project):
    for t in [project.primary] + project.targets:
        for n in ("README.md", "readme.md", "README.txt"):
            if (t.base / n).is_file():
                return t.base / n
    return None


README_VER_RE = re.compile(r"(?P<pre>(?i:\bversion\b)\s*:?\s*\**\s*v?|\bv)(?P<ver>\d+\.\d+\.\d+)(?P<post>\b)")


def readme_versions(path):
    return [m.group("ver") for m in README_VER_RE.finditer(mrp_files.read_text(path))]
