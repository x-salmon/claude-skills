"""Attribute an error to a mod or plugin.

Evidence, strongest first (a profile may already have named a mod from a loader tag or crash report):
1. the stack trace: the first frame, from the top, whose namespace / package / assembly belongs to a known mod;
2. a file path inside the log text that sits in a mods/plugins/addons folder;
3. the mod's name appearing verbatim in the message.
Only mods the logs actually show (loaded-mod lines) or the user named (--mod) can be matched, so a game's own
code is never blamed on a mod. Attribution is evidence, not proof: the reason is always recorded.
"""
import re
from typing import Dict, Iterable, List, Optional, Tuple

# Names that belong to the game, a runtime or a loader, never to a mod. Compared after norm().
INFRA = frozenset("""
system microsoft mscorlib mono unityengine unity unityeditor bepinex harmony harmonyx monomod melonloader il2cpp
il2cppinterop il2cppassemblygenerator il2cppsystem assemblycsharp assemblycsharpfirstpass java javax jdk sun com org
net io minecraft mojang forge minecraftforge fabric fabricmc neoforged neoforge spongepowered mixin lwjgl netty
google apache stardewvalley stardew smapi xna monogame godot unreal engine lua gmod addons autorun core game
""".split())

PATH_RE = re.compile(
    r"(?i)(?:^|[\\/])(?:mods?|plugins?|addons?|workshop[\\/]content[\\/]\d+)[\\/]+([^\\/\s:\"'()<>|]+)")
FRAME_AT_RE = re.compile(r"\bat ([A-Za-z_][\w$`<>+]*(?:\.[\w$`<>+]+)+)")
FRAME_UNITY_RE = re.compile(r"^\s*([A-Za-z_][\w$`<>+]*(?:\.[\w$`<>+]+)*):[\w$`<>+.]+ ?\(")
FRAME_MONO_RE = re.compile(r"^\s*([A-Za-z_][\w$`<>+]*(?:\.[\w$`<>+]+)+) ?\(")
DLL_RE = re.compile(r"([\w.\-]+)\.dll", re.IGNORECASE)
MIN_KEY = 4


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


class ModIndex:
    """The mods known for one log: name, optional id and version."""

    def __init__(self, extra_names: Iterable = ()):
        self.keys = {}  # type: Dict[str, str]
        self.versions = {}  # type: Dict[str, str]
        for name in extra_names:
            self.add(name)

    def add(self, name: str, mod_id: str = "", version: str = "") -> None:
        name = (name or "").strip()
        if not name:
            return
        if version:
            self.versions[name] = version
        for raw in (name, mod_id, mod_id.split(".")[-1] if mod_id else ""):
            key = norm(raw)
            if len(key) >= MIN_KEY and key not in INFRA:
                self.keys.setdefault(key, name)

    def names(self) -> List[str]:
        return sorted(set(self.keys.values()), key=str.lower)

    def lookup(self, candidate: str) -> Optional[str]:
        cand = norm(candidate)
        if len(cand) < MIN_KEY or cand in INFRA:
            return None
        if cand in self.keys:
            return self.keys[cand]
        for key, name in self.keys.items():
            if (len(key) >= MIN_KEY + 1 and cand.startswith(key)) or (len(cand) >= MIN_KEY + 1 and key.startswith(cand)):
                return name
        return None


def _frame_candidates(line: str) -> List[Tuple[str, str]]:
    """(candidate, what it was) pairs a stack-trace line offers."""
    out = []
    dotted = None
    m = FRAME_AT_RE.search(line) or FRAME_UNITY_RE.match(line) or FRAME_MONO_RE.match(line)
    if m:
        dotted = m.group(1)
        parts = dotted.split(".")
        for seg in (parts[:-2] if len(parts) >= 3 else parts[:-1]):
            out.append((seg, "namespace/package '%s'" % ".".join(parts[:-2] if len(parts) >= 3 else parts[:-1])))
    for dm in DLL_RE.finditer(line):
        out.append((dm.group(1), "assembly %s.dll" % dm.group(1)))
    return out


def _path_candidates(line: str) -> List[Tuple[str, str]]:
    out = []
    for pm in PATH_RE.finditer(line):
        folder = re.sub(r"\.\w{1,5}$", "", pm.group(1))
        out.append((folder, "file path in the %s folder" % pm.group(1)))
    return out


def attribute(message: str, trace: List[str], index: ModIndex, extra_infra: Iterable = (),
              tags: Iterable = ()) -> Tuple[str, str]:
    """(mod name, reason) or ("", ""). tags: logger names the profile saw on the line."""
    infra = {norm(x) for x in extra_infra}
    for tag in tags:
        for seg in [tag] + re.split(r"[./\s]+", tag):
            if norm(seg) not in infra:
                found = index.lookup(seg)
                if found:
                    return found, "logger name '%s'" % tag
    for line in [message] + list(trace):
        for cand, what in _frame_candidates(line) + _path_candidates(line):
            if norm(cand) in infra:
                continue
            found = index.lookup(cand)
            if found:
                source = "stack trace" if line is not message else "message"
                return found, "%s: %s" % (source, what)
    haystack = norm(message)
    for key, name in index.keys.items():
        if len(key) >= 5 and key in haystack:
            return name, "named in the message"
    return "", ""
