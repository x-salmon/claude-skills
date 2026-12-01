"""SMAPI (Stardew Valley mod loader) SMAPI-latest.txt / SMAPI-crash.txt.
Lines look like '[12:00:00 ERROR Cool Mod] text'; the mod list and skipped-mods section follow SMAPI wording."""
import re
from datetime import datetime, timezone
from typing import List, Optional

from gamelog.model import (
    CLOCK_TIME_OF_DAY, KIND_CRASH, KIND_ERROR, KIND_EXCEPTION, KIND_MOD_FAILED, KIND_MOD_LOADED,
    KIND_MOD_MISSING_DEP, KIND_MOD_VERSION, KIND_SESSION, KIND_WARNING, HeaderAnchor, LinePrefix, Match, SourceSpec,
)
from gamelog.profiles.base import GameProfile, clean, is_infra_tag, pack, tod_ms, unpack

LINE_RE = re.compile(r"^\[(\d\d):(\d\d):(\d\d) (TRACE|DEBUG|INFO|ALERT|WARN|ERROR)\s+([^\]]+)\] ?(.*)$")
STARTED_RE = re.compile(r"^Log started at (\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d+)? UTC")
HEADER_SCAN_LINES = 40
BANNER_RE = re.compile(r"^SMAPI (\d[\w.\-+]*) with Stardew Valley (\S+) on (.+)$")
LOADED_HDR_RE = re.compile(r"^Loaded (\d+) mods?:$")
MOD_LINE_RE = re.compile(r"^\s+(.+?) (\d[\w.\-+]*) by .+$")
SKIPPED_RE = re.compile(r"^\s*- (.+?)(?: \d[\w.\-+]*)? because (.+)$")
NEEDS_RE = re.compile(r"(?i)(?:needs|requires) (?:the )?(.+?)(?: \d[\w.\-+]*\+?)? (?:to be )?installed|"
                      r"missing dependenc\w+:? ?(.+)")
NEEDS_MOD_RE = re.compile(r"(?i)needs the '([^']+)' mod, which couldn't be loaded")   # a dependency that failed
NEEDS_LIST_RE = re.compile(r"(?i)requires mods which aren't installed \((.+)\)")    # "Name: url; Name: url"
VERSION_RE = re.compile(r"(?i)version|older|newer|update|not compatible|no longer compatible|incompatible")
CRASH_RE = re.compile(r"(?i)the game (?:crashed|failed)|game has crashed|unhandled exception")
PREVIOUS_CRASH_RE = re.compile(r"(?i)crashed last time you played|make sure to share your SMAPI log")  # a notice about the run before this log
BULLET_RE = re.compile(r"^\s+- (.+?)(?: \d[\w.\-+]*)?$")
DASHES_RE = re.compile(r"^\s*-{10,}$")
EXC_RE = re.compile(r"\b(?:[A-Za-z_][\w]*\.)*[A-Z]\w*Exception\b")
BOILERPLATE_RE = re.compile(r"^(?:Skipped mods|-{10,}|These mods could not be added to your game\.?)$")
SECTION_NOTE = ("SMAPI lists mods under this heading only because the player enabled its paranoid warnings; "
                "it says the usage may be legitimate and innocent")
INFRA_TAGS = ("SMAPI", "game", "Stardew Valley", "SMAPI Console")
LEVELS = {"ERROR": "error", "WARN": "warning"}


class SmapiProfile(GameProfile):
    name = "smapi"
    title = "SMAPI (Stardew Valley mod loader) SMAPI-latest.txt"
    infra_names = INFRA_TAGS

    def __init__(self):
        self._mods = False
        self._head = ""      # the last indented line, which is a section heading when dashes follow it
        self._section = ""   # the warning section ("Accesses filesystem directly") whose bullets are being read
        self._paranoid = False

    def sources(self) -> list:
        return [SourceSpec("loader", ("SMAPI-latest.txt", "SMAPI-crash.txt", "SMAPI-*.txt"),
                           ("win:{appdata}/StardewValley/ErrorLogs", "linux:{xdg_config}/StardewValley/ErrorLogs",
                            "mac:{home}/.config/StardewValley/ErrorLogs", "game:{game_dir}/ErrorLogs"),
                           CLOCK_TIME_OF_DAY, description="SMAPI log; SMAPI-crash.txt is kept from the last crash")]

    def sniff(self, filename: str, head_lines: List[str]) -> int:
        if any(re.match(r"^\[\d\d:\d\d:\d\d (?:TRACE|DEBUG|INFO|ALERT|WARN|ERROR)\s+SMAPI\]", ln)
               for ln in head_lines[:20]):
            return 100
        return 70 if filename.lower().startswith("smapi-") else 0

    def header_anchor(self, spec, head_lines: List[str]) -> Optional[HeaderAnchor]:
        """'[21:43:27 TRACE SMAPI] Log started at 2024-04-22T01:43:27 UTC': that line's time of day is local, the
        date is UTC, so together they pin the log to a real moment whatever the file's last-write time says."""
        for i, raw in enumerate(head_lines[:HEADER_SCAN_LINES]):
            m = LINE_RE.match(clean(raw))
            started = STARTED_RE.match(m.group(6)) if m and m.group(5).strip() == "SMAPI" else None
            if started:
                when = datetime.strptime(started.group(1), "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
                return HeaderAnchor(i + 1, when)
        return None

    def start_file(self) -> None:
        self._mods = False
        self._head, self._section, self._paranoid = "", "", False

    def split_line(self, spec, line: str) -> Optional[LinePrefix]:
        m = LINE_RE.match(clean(line))
        if not m:
            return None  # the mod list and exception text are written without a prefix
        h, mi, s, level, tag, msg = m.groups()
        return LinePrefix(LEVELS.get(level, ""), pack(tag.strip(), msg), tod_ms(h, mi, s))

    def continuation(self, spec, line: str) -> Optional[Match]:
        line = clean(line)
        skipped = self._skipped(line)
        if skipped:
            return skipped
        if self._mods:
            m = MOD_LINE_RE.match(line)
            if m:
                return Match(KIND_MOD_LOADED, "", mod=m.group(1), detail={"version": m.group(2)})
        return None

    def _skipped(self, text: str) -> Optional[Match]:
        m = SKIPPED_RE.match(text)
        if not m:
            return None
        mod, why = m.group(1), m.group(2)
        needs = NEEDS_RE.search(why)
        dep_failed = NEEDS_MOD_RE.search(why)
        listed = NEEDS_LIST_RE.search(why)
        if dep_failed or listed:
            deps = [dep_failed.group(1)] if dep_failed else [d.split(":")[0].strip() for d in listed.group(1).split(";")]
            return Match(KIND_MOD_MISSING_DEP, text.strip()[:400], "error", mod=mod,
                         mod_reason="SMAPI skipped-mods list", detail={"dependency": ", ".join(deps), "why": why})
        if needs:
            dep = (needs.group(1) or needs.group(2) or "").strip()
            return Match(KIND_MOD_MISSING_DEP, text.strip()[:400], "error", mod=mod,
                         mod_reason="SMAPI skipped-mods list", detail={"dependency": dep, "why": why})
        kind = KIND_MOD_VERSION if VERSION_RE.search(why) else KIND_MOD_FAILED
        return Match(kind, text.strip()[:400], "error", mod=mod, mod_reason="SMAPI skipped-mods list",
                     detail={"why": why})

    def _section_line(self, level: str, msg: str) -> Optional[Match]:
        """An indented line of SMAPI's 'Found N mods with warnings' block: headings and prose are skipped, the mods
        listed under a heading are reported (SMAPI's 'paranoid' sections are marked as harmless by SMAPI itself)."""
        if DASHES_RE.match(msg):
            self._section, self._paranoid = self._head, False
            return None
        bullet = BULLET_RE.match(msg)
        if bullet and self._section:
            note = {"note": SECTION_NOTE} if self._paranoid else {}
            return Match(KIND_WARNING, "%s: %s" % (self._section, bullet.group(1))[:300], "warning",
                         mod=bullet.group(1), mod_reason="SMAPI warning section '%s'" % self._section,
                         benign=self._paranoid, detail=note)
        if "paranoid warnings" in msg:
            self._paranoid = True
        elif not bullet:
            self._head = msg.strip()
        return None

    def match(self, spec, level: str, message: str) -> Optional[Match]:
        tag, msg = unpack(message)
        in_mods, self._mods = self._mods, False
        if in_mods:
            entry = MOD_LINE_RE.match(msg)
            if entry:
                self._mods = True
                return Match(KIND_MOD_LOADED, "", mod=entry.group(1), detail={"version": entry.group(2)})
        banner = BANNER_RE.match(msg) if tag == "SMAPI" else None
        if banner:
            return Match(KIND_SESSION, "SMAPI %s with Stardew Valley %s" % (banner.group(1), banner.group(2)),
                         detail={"loader_version": banner.group(1), "game_version": banner.group(2)})
        if LOADED_HDR_RE.match(msg):
            self._mods = True
            return None
        skipped = self._skipped(msg)
        if skipped:
            return skipped
        if tag == "SMAPI" and msg.startswith("   "):
            return self._section_line(level, msg)
        self._section = ""
        if tag == "SMAPI" and BOILERPLATE_RE.match(msg.strip()):
            return None
        if PREVIOUS_CRASH_RE.search(msg):
            return Match(KIND_ERROR, msg[:400], "error", benign=True,
                         detail={"note": "SMAPI reports that the game crashed during the previous run, before this "
                                         "log began; it says nothing about this session"})
        if level == "error" and CRASH_RE.search(msg):
            return Match(KIND_CRASH, msg[:400], "error")
        if level not in ("error", "warning"):
            return None
        mod = "" if is_infra_tag(tag, INFRA_TAGS) else tag
        reason = "loader tag [%s]" % tag if mod else ""
        if level == "error":
            return Match(KIND_EXCEPTION if EXC_RE.search(msg) else KIND_ERROR, msg[:500], "error", mod=mod,
                         mod_reason=reason)
        return Match(KIND_WARNING, msg[:500], "warning", mod=mod, mod_reason=reason)
