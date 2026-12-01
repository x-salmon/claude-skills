"""Bethesda Papyrus logs (Papyrus.0.log ...): Skyrim, Fallout 4, Starfield and friends.
Lines look like '[11/30/2026 - 12:00:00AM] error: text'; stack lines under 'stack:' are indented and unstamped."""
import re
from datetime import datetime
from typing import List, Optional

from gamelog.model import (
    CLOCK_DATETIME, KIND_ERROR, KIND_SESSION, KIND_TRACE, KIND_WARNING, LinePrefix, Match, SourceSpec,
)
from gamelog.profiles.base import GameProfile, clean, tod_ms

STAMP_RE = re.compile(r"^\[(\d\d)/(\d\d)/(\d{4}) - (\d\d?):(\d\d):(\d\d)(AM|PM)\] ?(.*)$")
TIME_ONLY_RE = re.compile(r"^\[(\d\d?):(\d\d):(\d\d)\] ?(.*)$")  # Starfield: no date, 24-hour clock
STORE_RE = re.compile(r'^Cannot open store for class "?([A-Za-z_][\w:]*)"?')
# A mod's own Debug.Trace lines: "[ModTag,!ERROR!,T=12.5]: text". Only the tag's own severity word is trusted.
MODTAG_RE = re.compile(r"^\[([^\],:\s][^\],:]*)((?:,[^\]]*)?)\]: ")
MODTAG_SEVERITY_RE = re.compile(r"(?i)(?<![A-Za-z])(ERROR|WARN(?:ING)?)(?![A-Za-z])")
LEVEL_RE = re.compile(r"^(error|warning): (.*)$", re.IGNORECASE)
SCRIPT_RE = re.compile(r"""(?:"|\b)([A-Za-z_]\w*)\.psc|\b(?:script|class|type) "?([A-Za-z_][\w:]*)"?""")
STALE_PROPERTY_RE = re.compile(r"Property .* on script .* attached to .* cannot be initialized because the "
                               r"script no longer contains that property")


class BethesdaProfile(GameProfile):
    name = "bethesda"
    title = "Bethesda Papyrus log (Skyrim, Fallout 4, Starfield)"
    infra_names = ("papyrus",)

    def sources(self) -> list:
        return [SourceSpec("papyrus", ("Papyrus.*.log", "Papyrus.log"),
                           ("win:{documents}/My Games/{game}/Logs/Script", "win:{documents}/My Games/{game}/Logs"),
                           CLOCK_DATETIME, description="needs bEnableLogging=1 in the game's ini; Papyrus.0.log is newest")]

    def sniff(self, filename: str, head_lines: List[str]) -> int:
        if any("Papyrus log opened" in ln for ln in head_lines[:10]):
            return 100
        if any(re.match(r"^\[\d\d?:\d\d:\d\d\] (?:Papyrus log opened|error:|warning:|Cannot open store)", ln,
                        re.IGNORECASE) for ln in head_lines[:10]):
            return 90
        if sum(1 for ln in head_lines[:20] if STAMP_RE.match(clean(ln))) >= 3:
            return 85  # a pasted excerpt: the game's own "[MM/DD/YYYY - HH:MM:SSAM]" stamp, no header
        return 80 if re.search(r"papyrus.*\.log$", filename.lower()) else 0

    def split_line(self, spec, line: str) -> Optional[LinePrefix]:
        line = clean(line)
        m = STAMP_RE.match(line)
        if not m:
            return self._time_only(line)
        mo, d, y, h, mi, s, ampm, rest = m.groups()
        hour = int(h) % 12 + (12 if ampm == "PM" else 0)
        try:
            dt = datetime(int(y), int(mo), int(d), hour, int(mi), int(s))
        except ValueError:
            return None
        return self._prefix(rest, dt=dt)

    @staticmethod
    def _prefix(rest: str, **when) -> LinePrefix:
        lv = LEVEL_RE.match(rest)
        if lv:
            return LinePrefix(lv.group(1).lower(), lv.group(2), **when)
        return LinePrefix("", rest, **when)

    def _time_only(self, line: str) -> Optional[LinePrefix]:
        m = TIME_ONLY_RE.match(line)
        if not m or int(m.group(1)) > 23:
            return None
        h, mi, s, rest = m.groups()
        return self._prefix(rest, tod_ms=tod_ms(h, mi, s))

    def match(self, spec, level: str, message: str) -> Optional[Match]:
        if message.startswith("Papyrus log opened"):
            return Match(KIND_SESSION, message[:80])
        if message.strip().lower() in ("stack:", "dumping stack"):
            return Match(KIND_TRACE, message)
        store = STORE_RE.match(message) if not level else None
        if store:  # no level word, but the game is telling you a script it needs is not on disk
            return Match(KIND_WARNING, message[:500], "warning", detail={"scripts": [store.group(1)]})
        tagged = MODTAG_RE.match(message) if not level else None
        if tagged:
            sev = MODTAG_SEVERITY_RE.search(tagged.group(2))
            if sev:
                level = "error" if sev.group(1).upper() == "ERROR" else "warning"
                return Match(KIND_ERROR if level == "error" else KIND_WARNING, message[:500], level,
                             mod=tagged.group(1).strip(), mod_reason="the script's own log tag [%s]" % tagged.group(1))
        if level not in ("error", "warning"):
            return None
        scripts = sorted({a or b for a, b in SCRIPT_RE.findall(message)})
        detail = {"scripts": scripts} if scripts else {}
        if level == "warning" and STALE_PROPERTY_RE.search(message):
            detail["note"] = ("a saved game still holds a property that a removed or updated mod script no longer "
                              "has; harmless unless that mod is still installed")
            return Match(KIND_WARNING, message[:500], "warning", benign=True, detail=detail)
        kind = KIND_ERROR if level == "error" else KIND_WARNING
        return Match(kind, message[:500], level, detail=detail)
