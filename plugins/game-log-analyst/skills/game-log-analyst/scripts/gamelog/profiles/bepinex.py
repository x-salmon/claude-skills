"""BepInEx LogOutput.log (Unity mod loader). Lines look like '[Warning:Cool Plugin] text' and carry no times; the
first line states the build and a date. Plugin load problems follow BepInEx 5 wording; see references/bepinex.md."""
import re
from datetime import datetime
from typing import List, Optional

from gamelog.model import (
    CLOCK_NONE, KIND_CRASH, KIND_ERROR, KIND_EXCEPTION, KIND_MOD_FAILED, KIND_MOD_LOADED, KIND_MOD_MISSING_DEP,
    KIND_MOD_VERSION, KIND_SESSION, KIND_WARNING, LinePrefix, Match, SourceSpec,
)
from gamelog.profiles.base import GameProfile, clean, is_infra_tag, pack, unpack

LINE_RE = re.compile(r"^\[(Fatal|Error|Warning|Message|Info|Debug)\s*:\s*(.*?)\s*\] ?(.*)$")
BANNER_RE = re.compile(r"^BepInEx (\d[\w.\-+]*) -(?: (.+?))?(?: \((.*)\))?$")
LOADING_RE = re.compile(r"^Loading \[(.+?) (\d[\w.\-+]*)\]$")
BRACKET_RE = re.compile(r"\[(.+?)(?: \d[\w.\-+]*)?\]")
MISSING_RE = re.compile(r"(?i)missing dependenc(?:y|ies):? ?(.*)$")
VERSION_RE = re.compile(r"(?i)targets a wrong (?:major )?version of BepInEx|incompatible with|requires .* version")
FAIL_RE = re.compile(r"(?i)(?:error loading|could not load|failed to load|error while loading) \[(.+?)(?: \d[\w.\-+]*)?\]")
EXC_RE = re.compile(r"\b(?:[A-Za-z_][\w]*\.)*[A-Z]\w*Exception\b")
INFRA_TAGS = ("BepInEx", "Unity Log", "Preloader", "HarmonyX", "Harmony", "MonoMod", "Unity", "Chainloader",
              "Doorstop", "Console", "Detour", "Il2CppInterop", "Unhollower", "BepInExPluginProvider", "BepInEx.GUI",
              "AssemblyPatcher", "HookGenPatcher", "FixPluginTypesSerialization")
LOADER_TAGS = ("BepInEx", "Preloader", "Unhollower", "Il2CppInterop", "Chainloader")  # tags only the loader writes
BANNER_DATE_FORMATS = ("%m/%d/%Y %I:%M:%S %p", "%m/%d/%Y %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M:%S",
                       "%d/%m/%Y %I:%M:%S %p", "%d/%m/%Y %H:%M:%S")
LEVELS = {"fatal": "fatal", "error": "error", "warning": "warning"}


class BepInExProfile(GameProfile):
    name = "bepinex"
    title = "BepInEx LogOutput.log (Unity mod loader)"
    infra_names = INFRA_TAGS + ("unity log",)

    def sources(self) -> list:
        return [SourceSpec("loader", ("LogOutput.log",), ("game:{game_dir}/BepInEx",), CLOCK_NONE,
                           description="BepInEx output; Unity's own Debug.Log appears under the 'Unity Log' tag")]

    def sniff(self, filename: str, head_lines: List[str]) -> int:
        if any(re.match(r"^\[(?:Info|Message)\s*:\s*BepInEx\]", ln) for ln in head_lines[:10]):
            return 100
        if any(BANNER_RE.match(m.group(3)) for m in map(LINE_RE.match, head_lines[:10]) if m):
            return 100  # BepInEx 6 writes its banner under the Preloader tag
        loader = 0
        for ln in head_lines[:20]:
            m = LINE_RE.match(ln)
            if m and re.sub(r"\s+", "", m.group(2)) in LOADER_TAGS:
                loader += 1
        if loader:  # a log may open on a Fatal or Error line from the loader instead of the banner
            return 95
        return 80 if filename.lower() == "logoutput.log" else 0

    def file_start(self, spec, head_lines: List[str]) -> Optional[datetime]:
        for line in head_lines[:5]:
            m = BANNER_RE.match(LINE_RE.match(line).group(3)) if LINE_RE.match(line) else None
            if m and m.group(3):
                for fmt in BANNER_DATE_FORMATS:
                    try:
                        return datetime.strptime(m.group(3), fmt)
                    except ValueError:
                        continue
        return None

    def split_line(self, spec, line: str) -> Optional[LinePrefix]:
        m = LINE_RE.match(clean(line))
        if not m:
            return None  # exception text and stack frames follow their tagged line
        level, tag, msg = m.groups()
        return LinePrefix(LEVELS.get(level.lower(), level.lower()), pack(tag.strip(), msg))

    def match(self, spec, level: str, message: str) -> Optional[Match]:
        tag, msg = unpack(message)
        banner = BANNER_RE.match(msg) if tag in ("BepInEx", "Preloader") else None
        if banner:
            return Match(KIND_SESSION, "BepInEx %s for %s" % (banner.group(1), banner.group(2) or "the game"),
                         detail={"loader_version": banner.group(1), "game": banner.group(2)})
        loading = LOADING_RE.match(msg)
        if loading and tag == "BepInEx":
            return Match(KIND_MOD_LOADED, "", mod=loading.group(1), detail={"version": loading.group(2)})
        names = BRACKET_RE.search(msg)
        plugin = names.group(1) if names else ""
        missing = MISSING_RE.search(msg)
        if missing and plugin:
            return Match(KIND_MOD_MISSING_DEP, msg[:400], "error", mod=plugin, mod_reason="loader message names it",
                         detail={"dependency": missing.group(1).strip()})
        fail = FAIL_RE.search(msg)
        if fail:
            return Match(KIND_MOD_FAILED, msg[:400], "error", mod=fail.group(1), mod_reason="loader message names it")
        if VERSION_RE.search(msg) and plugin:
            return Match(KIND_MOD_VERSION, msg[:400], "warning", mod=plugin, mod_reason="loader message names it")
        if level == "fatal":
            return Match(KIND_CRASH, msg[:500], "error", detail={"note": "BepInEx logged a fatal failure; the game "
                         "process may have kept running without mods"})
        if level not in ("error", "warning"):
            return None
        mod = "" if is_infra_tag(tag, INFRA_TAGS) else tag
        reason = "loader tag [%s]" % tag if mod else ""
        if level == "error":
            if tag and not mod and EXC_RE.search(msg):
                kind = KIND_EXCEPTION
            else:
                kind = KIND_EXCEPTION if EXC_RE.search(msg) else KIND_ERROR
            return Match(kind, msg[:500], "error", mod=mod, mod_reason=reason)
        return Match(KIND_WARNING, msg[:500], "warning", mod=mod, mod_reason=reason)
