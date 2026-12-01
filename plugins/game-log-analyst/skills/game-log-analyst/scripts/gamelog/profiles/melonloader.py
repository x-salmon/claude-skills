"""MelonLoader Latest.log (Unity mod loader). Lines look like '[12:00:00.123] [ERROR] [Cool Mod] text'.
Failure wording is matched loosely; see references/melonloader.md."""
import re
from typing import List, Optional

from gamelog.model import (
    CLOCK_TIME_OF_DAY, KIND_CRASH, KIND_ERROR, KIND_EXCEPTION, KIND_MOD_FAILED, KIND_MOD_LOADED,
    KIND_MOD_MISSING_DEP, KIND_MOD_VERSION, KIND_SESSION, KIND_WARNING, LinePrefix, Match, SourceSpec,
)
from gamelog.profiles.base import GameProfile, clean, is_infra_tag, pack, tod_ms, unpack

LINE_RE = re.compile(r"^\[(\d\d):(\d\d):(\d\d)(?:\.(\d{1,3}))?\] ?(.*)$")
LEVEL_RE = re.compile(r"^\[(ERROR|WARNING|DEBUG|MSG|INFO)\] ?(.*)$")
TAG_RE = re.compile(r"^\[([^\]]{1,64})\] ?(.*)$")
BANNER_RE = re.compile(r"^MelonLoader v(\d[\w.\-+]*)")
BLOCK_RE = re.compile(r"^(?:Loaded )?(?:Mods|Melons|Plugins) ?\((\d+)\):?$")
ENTRY_RE = re.compile(r"^(.+?) v(\d[\w.\-+]*)$")
FAIL_RE = re.compile(r"(?i)failed to (?:load|initialize|register|initiali[sz]e) (?:melon |mod |plugin )?['\"]?([^'\":]+?)['\"]?(?:\s*[:.]|\s+-\s|$)")
MISSING_RE = re.compile(r"(?i)missing (?:dependency|dependencies|reference)\b:? ?['\"]?([\w.\-]*)")
VERSION_RE = re.compile(r"(?i)incompatible|requires (?:melonloader|game) version|unsupported (?:game )?version")
CRASH_RE = re.compile(r"(?i)unhandled exception|fatal error|game crashed")
EXC_RE = re.compile(r"\b(?:[A-Za-z_][\w]*\.)*[A-Z]\w*Exception\b")
INFRA_TAGS = ("MelonLoader", "Il2CppAssemblyGenerator", "Harmony", "Il2CppInterop", "UnityDependencies", "Core",
              "Game", "Preferences", "ERROR", "WARNING")


class MelonLoaderProfile(GameProfile):
    name = "melonloader"
    title = "MelonLoader Latest.log (Unity mod loader)"
    infra_names = INFRA_TAGS

    def __init__(self):
        self._block = False

    def sources(self) -> list:
        return [SourceSpec("loader", ("Latest.log", "[0-9][0-9]-[0-9][0-9]-[0-9][0-9]_*.log"),
                           ("game:{game_dir}/MelonLoader", "game:{game_dir}/MelonLoader/Logs",
                            "game:{game_dir}/Logs"), CLOCK_TIME_OF_DAY,
                           description="MelonLoader output; older runs are timestamp-named files under Logs")]

    def sniff(self, filename: str, head_lines: List[str]) -> int:
        head = head_lines[:30]
        if any("MelonLoader" in ln for ln in head) and any(LINE_RE.match(ln) for ln in head):
            return 100
        return 0

    def start_file(self) -> None:
        self._block = False

    def split_line(self, spec, line: str) -> Optional[LinePrefix]:
        m = LINE_RE.match(clean(line))
        if not m:
            return None
        h, mi, s, ms, rest = m.groups()
        level, tag = "", ""
        lv = LEVEL_RE.match(rest)
        if lv:
            level = {"ERROR": "error", "WARNING": "warning"}.get(lv.group(1), "")
            rest = lv.group(2)
        tg = TAG_RE.match(rest)
        if tg:
            tag, rest = tg.groups()
        return LinePrefix(level, pack(tag, rest), tod_ms(h, mi, s, ms or "0"))

    def match(self, spec, level: str, message: str) -> Optional[Match]:
        tag, msg = unpack(message)
        in_block, self._block = self._block, False
        banner = BANNER_RE.match(msg)
        if banner:
            return Match(KIND_SESSION, "MelonLoader " + banner.group(1), detail={"loader_version": banner.group(1)})
        if BLOCK_RE.match(msg):
            self._block = True
            return None
        if in_block:
            entry = ENTRY_RE.match(msg)
            if entry:
                self._block = True
                return Match(KIND_MOD_LOADED, "", mod=entry.group(1), detail={"version": entry.group(2)})
            if msg.startswith(("by ", "---")):
                self._block = True
                return None
        fail = FAIL_RE.search(msg)
        if fail:
            gone = MISSING_RE.search(msg)
            return Match(KIND_MOD_MISSING_DEP if gone else KIND_MOD_FAILED, msg[:400], "error",
                         mod=fail.group(1).strip(), mod_reason="loader message names it",
                         detail={"dependency": gone.group(1)} if gone else {})
        mod = "" if is_infra_tag(tag, INFRA_TAGS) else tag
        missing = MISSING_RE.search(msg)
        if missing and (mod or fail):
            return Match(KIND_MOD_MISSING_DEP, msg[:400], "error", mod=mod, mod_reason="loader tag",
                         detail={"dependency": missing.group(1)})
        if VERSION_RE.search(msg) and level:
            return Match(KIND_MOD_VERSION, msg[:400], level, mod=mod, mod_reason="loader tag" if mod else "")
        if level == "error" and CRASH_RE.search(msg):
            return Match(KIND_CRASH, msg[:400], "error", mod=mod, mod_reason="loader tag" if mod else "")
        reason = "loader tag [%s]" % tag if mod else ""
        if level == "error":
            return Match(KIND_EXCEPTION if EXC_RE.search(msg) else KIND_ERROR, msg[:500], "error", mod=mod,
                         mod_reason=reason)
        if level == "warning":
            return Match(KIND_WARNING, msg[:500], "warning", mod=mod, mod_reason=reason)
        return None
